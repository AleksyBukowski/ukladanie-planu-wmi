"""Eksport planu do CSV i XLSX (FR-17, A-06).

- Eksport jest zablokowany, dopóki plan ma co najmniej jedną kolizję twardą. Kolizje liczymy
  przy każdym eksporcie od nowa – także dla zapisanych wersji, bo dane wejściowe mogły się
  zmienić po ich zapisaniu.
- Jeden wiersz to jedna jednostka zajęć z terminem i salą. Nazwy kolumn i wartości są takie jak
  w specyfikacji importu D-03 (`docs/format-importu.md`).
- Zajęcia bez terminu nie są kolizją: nie blokują eksportu, ale planista dostaje ostrzeżenie,
  a w XLSX trafiają do osobnego arkusza.
"""

import csv
import io
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import time

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, PlanEntry, PlanStatus, PlanVersion, Room, TimeSlot
from app.schemas.plan_editing import Conflict
from app.schemas.plan_export import ExportCheck
from app.schemas.time_slots import DAY_NAMES
from app.services.plan_editing import find_plan_conflicts
from app.services.plan_generation import PlanNotFoundError
from app.services.plan_versions import PlanNotReadyError
from app.services.tabular import TabularFormat

CLASS_COLUMNS = (
    "course_code",
    "course_name",
    "class_type",
    "group_code",
    "teacher_external_id",
    "teacher_title",
    "teacher_first_name",
    "teacher_last_name",
)
PLAN_COLUMNS = (
    "day_of_week",
    "start_time",
    "end_time",
    "week_type",
    "room_code",
    *CLASS_COLUMNS,
)
UNSCHEDULED_COLUMNS = (*CLASS_COLUMNS, "reason")

MEDIA_TYPES = {
    TabularFormat.CSV: "text/csv; charset=utf-8",
    TabularFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

type Cell = str | time
type Row = tuple[Cell, ...]


class PlanHasConflictsError(RuntimeError):
    """Plan ma kolizje twarde – eksport zablokowany (FR-17)."""

    def __init__(self, conflicts: list[Conflict]) -> None:
        super().__init__(
            f"Eksport jest zablokowany – liczba kolizji twardych w planie: {len(conflicts)}."
        )
        self.conflicts = conflicts


@dataclass(frozen=True)
class ExportFile:
    filename: str
    media_type: str
    content: bytes


def check_export(db: Session, plan_id: int) -> ExportCheck:
    """Sprawdza, czy plan można wyeksportować, bez tworzenia pliku."""
    plan = _get_completed_plan(db, plan_id)
    conflicts = find_plan_conflicts(db, plan_id)
    scheduled, unscheduled = _load_rows(db, plan_id)
    warnings = []
    if unscheduled:
        warnings.append(f"Zajęcia bez terminu, których nie będzie w planie: {len(unscheduled)}.")
    # Usunięcie bloku, sali lub zajęć z danych wejściowych kasuje przydziały (ON DELETE CASCADE).
    missing = plan.scheduled_count + plan.unscheduled_count - len(scheduled) - len(unscheduled)
    if missing > 0:
        warnings.append(
            f"Po zmianie danych wejściowych z planu zniknęły zajęcia (liczba: {missing}). "
            "Wygeneruj plan ponownie, aby był kompletny."
        )
    return ExportCheck(
        ok=not conflicts,
        conflicts=conflicts,
        warnings=warnings,
        scheduled_count=len(scheduled),
    )


def export_plan(db: Session, plan_id: int, file_format: TabularFormat) -> ExportFile:
    """Tworzy plik z planem; przy kolizjach twardych `PlanHasConflictsError`."""
    plan = _get_completed_plan(db, plan_id)
    conflicts = find_plan_conflicts(db, plan_id)
    if conflicts:
        raise PlanHasConflictsError(conflicts)
    scheduled, unscheduled = _load_rows(db, plan_id)
    content = (
        _to_csv(scheduled) if file_format is TabularFormat.CSV else _to_xlsx(scheduled, unscheduled)
    )
    return ExportFile(
        filename=f"{_slug(plan.name)}.{file_format.value}",
        media_type=MEDIA_TYPES[file_format],
        content=content,
    )


# --- Dane ----------------------------------------------------------------------------------------


def _get_completed_plan(db: Session, plan_id: int) -> PlanVersion:
    plan = db.get(PlanVersion, plan_id)
    if plan is None:
        raise PlanNotFoundError(f"Wersja planu o id {plan_id} nie istnieje.")
    if plan.status is not PlanStatus.COMPLETED:
        raise PlanNotReadyError("Plan nie ma jeszcze wyniku – nie można go wyeksportować.")
    return plan


def _load_rows(db: Session, plan_id: int) -> tuple[list[Row], list[Row]]:
    """Wiersze zajęć przydzielonych (wg terminu i sali) i nieprzydzielonych (wg przedmiotu)."""
    entries = db.execute(
        select(PlanEntry, Assignment, TimeSlot, Room)
        .join(Assignment, PlanEntry.assignment_id == Assignment.id)
        .outerjoin(TimeSlot, PlanEntry.time_slot_id == TimeSlot.id)
        .outerjoin(Room, PlanEntry.room_id == Room.id)
        .where(PlanEntry.plan_id == plan_id)
        .options(
            selectinload(Assignment.groups),
            selectinload(Assignment.course),
            selectinload(Assignment.teacher),
        )
        .order_by(TimeSlot.day_of_week, TimeSlot.start_time, Room.code, PlanEntry.id)
    ).tuples()
    scheduled: list[Row] = []
    unscheduled: list[Row] = []
    for entry, assignment, slot, room in entries:
        if slot is None or room is None:
            unscheduled.append((*_class_cells(assignment), entry.reason))
            continue
        scheduled.append(
            (
                DAY_NAMES[slot.day_of_week],
                slot.start_time,
                slot.end_time,
                slot.week_type.value,
                room.code,
                *_class_cells(assignment),
            )
        )
    return scheduled, sorted(unscheduled)


def _class_cells(assignment: Assignment) -> tuple[str, ...]:
    teacher = assignment.teacher
    return (
        assignment.course.code,
        assignment.course.name,
        assignment.class_type.value,
        "|".join(sorted(group.code for group in assignment.groups)),
        teacher.external_id or "",
        teacher.title,
        teacher.first_name,
        teacher.last_name,
    )


# --- Pliki ---------------------------------------------------------------------------------------


def _to_csv(rows: Sequence[Row]) -> bytes:
    """UTF-8 z BOM i średnik – polski Excel otwiera taki plik poprawnie bez kreatora importu."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(PLAN_COLUMNS)
    writer.writerows([_csv_cell(value) for value in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def _csv_cell(value: Cell) -> str:
    if isinstance(value, time):
        return f"{value:%H:%M}"
    # Apostrof chroni przed wykonaniem tekstu jako formuły po otwarciu CSV w arkuszu.
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _to_xlsx(scheduled: Sequence[Row], unscheduled: Sequence[Row]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Plan"
    _fill_sheet(sheet, PLAN_COLUMNS, scheduled)
    if unscheduled:
        _fill_sheet(
            workbook.create_sheet("Nieprzydzielone"),
            UNSCHEDULED_COLUMNS,
            unscheduled,
        )
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _fill_sheet(sheet: Worksheet, columns: Sequence[str], rows: Sequence[Row]) -> None:
    sheet.append(columns)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row_number, row in enumerate(rows, start=2):
        for column_number, value in enumerate(row, start=1):
            cell = sheet.cell(row=row_number, column=column_number)
            if isinstance(value, time):
                cell.value = value
                cell.number_format = "hh:mm"
            elif value:
                cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                cell.data_type = "s"  # tekst zaczynający się od „=” to nie formuła
    for number, name in enumerate(columns, start=1):
        longest = max([len(name), *(len(str(row[number - 1])) for row in rows)])
        sheet.column_dimensions[get_column_letter(number)].width = min(longest + 3, 50)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def _slug(name: str) -> str:
    """Nazwa planu jako bezpieczna nazwa pliku ASCII, np. „Zima – v2” → „plan-zima-v2”."""
    ascii_name = (
        unicodedata.normalize("NFKD", name.lower().replace("ł", "l"))
        .encode("ascii", "ignore")
        .decode()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:80].rstrip("-")
    return slug if slug.startswith("plan") else f"plan-{slug}".rstrip("-")

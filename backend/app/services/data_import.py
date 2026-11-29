"""Walidacja i transakcyjny import paczki danych wejściowych (FR-04, FR-05, NFR-05)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Assignment, ClassType, Course, Room, RoomType, StudentGroup, Teacher
from app.schemas.imports import ImportIssue
from app.services.tabular import TabularFileError, parse_table

FileUpload = tuple[bytes, str | None]


@dataclass(frozen=True)
class _FileSpec:
    columns: tuple[str, ...]
    parsers: Mapping[str, Callable[[Any], Any]]


class DataImportValidationError(ValueError):
    """Paczka zawiera błędne dane; `issues` opisuje wszystkie znalezione problemy."""

    def __init__(self, issues: list[ImportIssue]) -> None:
        super().__init__("Paczka danych wejściowych zawiera błędy.")
        self.message = "Paczka danych wejściowych zawiera błędy."
        self.issues = issues


class DataImportConflictError(RuntimeError):
    """Baza odrzuciła zapis z powodu równoczesnej zmiany danych."""


def import_data_bundle(db: Session, files: Mapping[str, FileUpload]) -> dict[str, int]:
    """Dopisuje nową paczkę danych w jednej transakcji; nie nadpisuje istniejących rekordów."""
    records, issues = _parse_files(files)
    if issues:
        raise DataImportValidationError(issues)

    try:
        with db.begin():
            rooms = list(db.scalars(select(Room)))
            groups = list(db.scalars(select(StudentGroup)))
            teachers = list(db.scalars(select(Teacher)))
            courses = list(db.scalars(select(Course)))

            issues = _validate_database_state(records, rooms, groups, teachers, courses)
            if issues:
                raise DataImportValidationError(issues)

            new_rooms = [Room(**values) for _, values in records["rooms"]]
            new_groups = [StudentGroup(**values) for _, values in records["groups"]]
            new_teachers = [Teacher(**values) for _, values in records["teachers"]]
            new_courses = [Course(**values) for _, values in records["courses"]]
            db.add_all([*new_rooms, *new_groups, *new_teachers, *new_courses])
            db.flush()

            group_by_code = {group.code: group for group in [*groups, *new_groups]}
            teacher_by_external_id = {
                teacher.external_id: teacher for teacher in [*teachers, *new_teachers]
            }
            course_by_code = {course.code: course for course in [*courses, *new_courses]}

            db.add_all(
                [
                    Assignment(
                        course_id=course_by_code[values["course_code"]].id,
                        teacher_id=teacher_by_external_id[values["teacher_external_id"]].id,
                        group_id=group_by_code[values["group_code"]].id,
                        class_type=values["class_type"],
                        required_room_type=values["required_room_type"],
                        units_per_week=values["units_per_week"],
                    )
                    for _, values in records["assignments"]
                ]
            )
            db.flush()
    except IntegrityError as exc:
        raise DataImportConflictError(
            "Baza odrzuciła zapis paczki; dane mogły zostać równocześnie zmienione. "
            "Ponów import po odświeżeniu danych."
        ) from exc

    return {name: len(rows) for name, rows in records.items()}


def _parse_files(
    files: Mapping[str, FileUpload],
) -> tuple[dict[str, list[tuple[int, dict[str, Any]]]], list[ImportIssue]]:
    records: dict[str, list[tuple[int, dict[str, Any]]]] = {name: [] for name in _FILE_SPECS}
    issues: list[ImportIssue] = []

    for name, spec in _FILE_SPECS.items():
        file_upload = files.get(name)
        if file_upload is None:
            issues.append(ImportIssue(message=f"Brak wymaganego pliku „{name}.csv”."))
            continue

        content, filename = file_upload
        display_name = filename or f"{name}.csv"
        try:
            table = parse_table(content, filename, required_columns=spec.columns)
        except TabularFileError as exc:
            issues.append(ImportIssue(message=f"{display_name}: {exc}"))
            continue

        for row in table.rows:
            row_values: dict[str, Any] = {}
            row_has_errors = False
            for column, parser in spec.parsers.items():
                value = row.values[column]
                try:
                    row_values[column] = parser(value)
                except ValueError as exc:
                    issues.append(
                        ImportIssue(
                            row=row.row_number,
                            column=column,
                            message=f"{display_name}: {exc}",
                        )
                    )
                    row_has_errors = True
            if not row_has_errors:
                records[name].append((row.row_number, row_values))

        key_column = {
            "rooms": "code",
            "groups": "code",
            "courses": "code",
            "teachers": "external_id",
        }.get(name)
        if key_column:
            seen: set[str] = set()
            for row_number, values in records[name]:
                value = values[key_column]
                if value in seen:
                    issues.append(
                        ImportIssue(
                            row=row_number,
                            column=key_column,
                            message=f"{display_name}: powtórzona wartość „{value}”.",
                        )
                    )
                seen.add(value)

    return records, issues


def _validate_database_state(
    records: dict[str, list[tuple[int, dict[str, Any]]]],
    rooms: list[Room],
    groups: list[StudentGroup],
    teachers: list[Teacher],
    courses: list[Course],
) -> list[ImportIssue]:
    issues: list[ImportIssue] = []
    existing_keys = {
        "rooms": {room.code for room in rooms},
        "groups": {group.code for group in groups},
        "courses": {course.code for course in courses},
        "teachers": {teacher.external_id for teacher in teachers if teacher.external_id},
    }
    key_columns = {
        "rooms": "code",
        "groups": "code",
        "courses": "code",
        "teachers": "external_id",
    }
    for file_name, column in key_columns.items():
        for row_number, values in records[file_name]:
            value = values[column]
            if value in existing_keys[file_name]:
                issues.append(
                    ImportIssue(
                        row=row_number,
                        column=column,
                        message=f"{file_name}.csv: wartość „{value}” już istnieje w bazie.",
                    )
                )

    imported_groups = {values["code"]: values for _, values in records["groups"]}
    group_sizes = {group.code: group.size for group in groups}
    group_sizes.update({code: values["size"] for code, values in imported_groups.items()})
    course_codes = {course.code for course in courses}
    course_codes.update(values["code"] for _, values in records["courses"])
    teacher_ids = {teacher.external_id for teacher in teachers if teacher.external_id}
    teacher_ids.update(values["external_id"] for _, values in records["teachers"])

    rooms_by_type: dict[RoomType, list[int]] = {}
    for room in rooms:
        rooms_by_type.setdefault(room.room_type, []).append(room.capacity)
    for _, values in records["rooms"]:
        rooms_by_type.setdefault(values["room_type"], []).append(values["capacity"])

    for row_number, values in records["assignments"]:
        for column, valid_values, label in (
            ("course_code", course_codes, "przedmiotu"),
            ("teacher_external_id", teacher_ids, "prowadzącego"),
            ("group_code", group_sizes, "grupy"),
        ):
            value = values[column]
            if value not in valid_values:
                issues.append(
                    ImportIssue(
                        row=row_number,
                        column=column,
                        message=f"assignments.csv: nie znaleziono {label} „{value}”.",
                    )
                )

        group_size = group_sizes.get(values["group_code"])
        if group_size is None:
            continue
        capacities = rooms_by_type.get(values["required_room_type"], [])
        if not any(capacity >= group_size for capacity in capacities):
            issues.append(
                ImportIssue(
                    row=row_number,
                    column="required_room_type",
                    message=(
                        "assignments.csv: brak sali typu "
                        f"„{values['required_room_type'].value}” o pojemności co najmniej "
                        f"{group_size} dla grupy „{values['group_code']}”."
                    ),
                )
            )
    return issues


def _text(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError("Wartość jest wymagana i musi być tekstem.")


def _optional_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    raise ValueError("Wartość musi być tekstem.")


def _positive_integer(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("Wartość musi być dodatnią liczbą całkowitą.")
    if isinstance(value, int):
        number = value
    elif (isinstance(value, float) and value.is_integer()) or (
        isinstance(value, str) and value.isdecimal()
    ):
        number = int(value)
    else:
        raise ValueError("Wartość musi być dodatnią liczbą całkowitą.")
    if number <= 0:
        raise ValueError("Wartość musi być dodatnią liczbą całkowitą.")
    return number


def _enum(enum_type: type[RoomType] | type[ClassType]) -> Callable[[Any], Any]:
    def parse(value: Any) -> Any:
        if isinstance(value, str):
            try:
                return enum_type(value.strip().lower())
            except ValueError:
                pass
        allowed = ", ".join(member.value for member in enum_type)
        raise ValueError(f"Nieznana wartość „{value}”; dozwolone: {allowed}.")

    return parse


_FILE_SPECS: dict[str, _FileSpec] = {
    "rooms": _FileSpec(
        ("code", "capacity", "room_type"),
        {"code": _text, "capacity": _positive_integer, "room_type": _enum(RoomType)},
    ),
    "groups": _FileSpec(
        ("code", "name", "size"),
        {"code": _text, "name": _text, "size": _positive_integer},
    ),
    "courses": _FileSpec(("code", "name"), {"code": _text, "name": _text}),
    "teachers": _FileSpec(
        ("external_id", "title", "first_name", "last_name"),
        {
            "external_id": _text,
            "title": _optional_text,
            "first_name": _text,
            "last_name": _text,
        },
    ),
    "assignments": _FileSpec(
        (
            "course_code",
            "teacher_external_id",
            "group_code",
            "class_type",
            "required_room_type",
            "units_per_week",
        ),
        {
            "course_code": _text,
            "teacher_external_id": _text,
            "group_code": _text,
            "class_type": _enum(ClassType),
            "required_room_type": _enum(RoomType),
            "units_per_week": _positive_integer,
        },
    ),
}

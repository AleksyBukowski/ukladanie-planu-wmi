"""Walidacja i transakcyjny import paczki danych wejściowych (FR-04, FR-05, FR-07, NFR-05).

Reguły i komunikaty opisuje specyfikacja D-03 (`docs/format-importu.md`, sekcje 4–6).
Walidacja przebiega etapami: plik → wiersz → spójność referencji między plikami →
pojemność sal. Dopiero gdy cała paczka jest poprawna, dotychczasowe dane wejściowe są
zastępowane nowymi w jednej transakcji – błąd zapisu wycofuje całość.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    AssignmentGroup,
    ClassType,
    Course,
    Room,
    RoomType,
    StudentGroup,
    Teacher,
)
from app.schemas.imports import ImportIssue
from app.services.tabular import TabularFileError, parse_table

FileUpload = tuple[bytes, str | None]
Parser = Callable[[Any], Any]

MAX_REPORTED_ISSUES = 1000
GROUP_SEPARATOR = "|"


@dataclass(frozen=True)
class _FileSpec:
    required: tuple[str, ...]
    parsers: Mapping[str, Parser]
    key_column: str | None = None
    optional: tuple[str, ...] = ()


@dataclass
class _ParsedFile:
    """Wynik parsowania jednego pliku paczki."""

    ok: bool = False  # plik wczytany (format, nagłówek, kolumny) – wiersze mogą mieć błędy
    has_errors: bool = False  # jakikolwiek błąd w pliku lub w jego wierszach
    records: list[tuple[int, dict[str, Any]]] = field(default_factory=list)  # wiersze bez błędów
    # Wszystkie wiersze z poprawnie odczytanymi kolumnami – do sprawdzania referencji także
    # w wierszach, w których inna kolumna ma błąd (pełny raport, D-03 sekcja 6).
    partial_rows: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    keys: set[str] = field(default_factory=set)  # poprawne klucze, także z wierszy z błędami


class DataImportValidationError(ValueError):
    """Paczka zawiera błędne dane; `issues` opisuje znalezione problemy."""

    def __init__(self, issues: list[ImportIssue]) -> None:
        message = "Paczka danych wejściowych zawiera błędy – nic nie zostało zapisane."
        if len(issues) > MAX_REPORTED_ISSUES:
            message += f" Pokazano pierwsze {MAX_REPORTED_ISSUES} z {len(issues)} błędów."
            issues = issues[:MAX_REPORTED_ISSUES]
        super().__init__(message)
        self.message = message
        self.issues = issues


class DataImportConflictError(RuntimeError):
    """Baza odrzuciła zapis z powodu równoczesnej zmiany danych."""


def import_data_bundle(db: Session, files: Mapping[str, FileUpload]) -> dict[str, int]:
    """Waliduje komplet pięciu plików i zastępuje nimi dane wejściowe (w całości albo wcale)."""
    parsed, issues = _parse_files(files)
    issues += _validate_references(parsed)
    issues += _validate_room_capacity(parsed)
    if issues:
        file_order = list(_FILE_SPECS)
        issues.sort(key=lambda issue: (file_order.index(issue.file), issue.row or 0))
        raise DataImportValidationError(issues)

    try:
        with db.begin():
            _replace_input_data(db, parsed)
    except IntegrityError as exc:
        raise DataImportConflictError(
            "Baza odrzuciła zapis paczki; dane mogły zostać równocześnie zmienione. "
            "Ponów import po odświeżeniu danych."
        ) from exc

    return {name: len(parsed[name].records) for name in _FILE_SPECS}


# --- Etap 1–2: pliki i wiersze ------------------------------------------------------------


def _parse_files(
    files: Mapping[str, FileUpload],
) -> tuple[dict[str, _ParsedFile], list[ImportIssue]]:
    parsed: dict[str, _ParsedFile] = {}
    issues: list[ImportIssue] = []

    for name, spec in _FILE_SPECS.items():
        result = parsed[name] = _ParsedFile()
        file_upload = files.get(name)
        if file_upload is None:
            result.has_errors = True
            issues.append(ImportIssue(file=name, message=f"Brak wymaganego pliku „{name}”."))
            continue

        content, filename = file_upload
        try:
            table = parse_table(
                content, filename, required_columns=spec.required, optional_columns=spec.optional
            )
        except TabularFileError as exc:
            result.has_errors = True
            issues.append(ImportIssue(file=name, message=str(exc)))
            continue
        result.ok = True

        first_row_by_key: dict[str, int] = {}
        for row in table.rows:
            values: dict[str, Any] = {}
            row_ok = True
            for column, parser in spec.parsers.items():
                try:
                    values[column] = parser(row.values.get(column))
                except ValueError as exc:
                    row_ok = False
                    issues.append(
                        ImportIssue(file=name, row=row.row_number, column=column, message=str(exc))
                    )

            if spec.key_column and spec.key_column in values:
                key = values[spec.key_column]
                if key in first_row_by_key:
                    row_ok = False
                    issues.append(
                        ImportIssue(
                            file=name,
                            row=row.row_number,
                            column=spec.key_column,
                            message=(
                                f"Wartość „{key}” powtarza się – występuje już w wierszu "
                                f"{first_row_by_key[key]}."
                            ),
                        )
                    )
                else:
                    first_row_by_key[key] = row.row_number
                    result.keys.add(key)

            result.partial_rows.append((row.row_number, values))
            if row_ok:
                result.records.append((row.row_number, values))
            else:
                result.has_errors = True

    return parsed, issues


# --- Etap 3: spójność referencji ----------------------------------------------------------


_REFERENCES = (
    ("course_code", "courses", "przedmiotów"),
    ("teacher_external_id", "teachers", "prowadzących"),
)


def _validate_references(parsed: dict[str, _ParsedFile]) -> list[ImportIssue]:
    issues: list[ImportIssue] = []
    groups_file = parsed["groups"]
    for row_number, values in parsed["assignments"].partial_rows:
        for column, file_name, label in _REFERENCES:
            target = parsed[file_name]
            # Gdy plik docelowy się nie wczytał, każde odwołanie byłoby „błędne” – pomijamy.
            if target.ok and column in values and values[column] not in target.keys:
                issues.append(
                    ImportIssue(
                        file="assignments",
                        row=row_number,
                        column=column,
                        message=f"„{values[column]}” nie występuje w pliku {label}.",
                    )
                )
        if groups_file.ok and "group_code" in values:
            missing = [code for code in values["group_code"] if code not in groups_file.keys]
            if missing:
                issues.append(
                    ImportIssue(
                        file="assignments",
                        row=row_number,
                        column="group_code",
                        message=(
                            f"{_quote(missing)} nie występuje w pliku grup."
                            if len(missing) == 1
                            else f"{_quote(missing)} nie występują w pliku grup."
                        ),
                    )
                )
    return issues


# --- Etap 4: pojemność sal (FR-07) --------------------------------------------------------


def _validate_room_capacity(parsed: dict[str, _ParsedFile]) -> list[ImportIssue]:
    # Przy błędach w salach lub grupach wynik byłby mylący (D-03, sekcja 6, pkt 4).
    if parsed["rooms"].has_errors or parsed["groups"].has_errors:
        return []

    max_capacity: dict[RoomType, int] = {}
    for _, room in parsed["rooms"].records:
        max_capacity[room["room_type"]] = max(
            max_capacity.get(room["room_type"], 0), room["capacity"]
        )
    group_sizes = {group["code"]: group["size"] for _, group in parsed["groups"].records}

    issues: list[ImportIssue] = []
    for row_number, values in parsed["assignments"].records:
        if any(code not in group_sizes for code in values["group_code"]):
            continue  # już zgłoszone jako błąd referencji
        needed = sum(group_sizes[code] for code in values["group_code"])
        room_type = values["required_room_type"]
        if max_capacity.get(room_type, 0) < needed:
            suffix = " (suma grup zajęć łączonych)" if len(values["group_code"]) > 1 else ""
            issues.append(
                ImportIssue(
                    file="assignments",
                    row=row_number,
                    column="group_code",
                    message=(
                        f"Żadna sala typu {room_type.value} nie pomieści {needed} osób{suffix}."
                    ),
                )
            )
    return issues


# --- Zapis --------------------------------------------------------------------------------


def _replace_input_data(db: Session, parsed: dict[str, _ParsedFile]) -> None:
    """Usuwa dotychczasowe dane wejściowe i zapisuje nowe (wywoływane w transakcji)."""
    for model in (AssignmentGroup, Assignment, Teacher, Course, StudentGroup, Room):
        db.execute(delete(model))

    def build(model: type, file_name: str) -> list[Any]:
        return [model(**values) for _, values in parsed[file_name].records]

    groups = build(StudentGroup, "groups")
    teachers = build(Teacher, "teachers")
    courses = build(Course, "courses")
    db.add_all([*build(Room, "rooms"), *groups, *teachers, *courses])
    db.flush()

    group_by_code = {group.code: group for group in groups}
    teacher_by_id = {teacher.external_id: teacher for teacher in teachers}
    course_by_code = {course.code: course for course in courses}
    db.add_all(
        Assignment(
            course=course_by_code[values["course_code"]],
            teacher=teacher_by_id[values["teacher_external_id"]],
            groups=[group_by_code[code] for code in values["group_code"]],
            class_type=values["class_type"],
            required_room_type=values["required_room_type"],
            units_per_week=values["units_per_week"],
        )
        for _, values in parsed["assignments"].records
    )
    db.flush()


# --- Parsery wartości ---------------------------------------------------------------------


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"„{value}” nie jest tekstem.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # np. kod „101” zapisany w XLSX jako liczba
    if isinstance(value, str | int | float):
        return str(value).strip() or None
    raise ValueError(f"„{value}” nie jest tekstem.")


def _text(max_length: int, *, required: bool = True) -> Parser:
    def parse(value: Any) -> str:
        text = _as_text(value)
        if text is None:
            if required:
                raise ValueError("Brak wartości.")
            return ""
        if len(text) > max_length:
            raise ValueError(f"Tekst jest dłuższy niż {max_length} znaków.")
        return text

    return parse


def _integer(minimum: int, maximum: int) -> Parser:
    def parse(value: Any) -> int:
        if value is None:
            raise ValueError("Brak wartości.")
        if isinstance(value, bool):
            raise ValueError(f"„{value}” nie jest liczbą całkowitą.")
        if isinstance(value, int):
            number = value
        elif (isinstance(value, float) and value.is_integer()) or (
            isinstance(value, str) and value.lstrip("-").isdecimal()
        ):
            number = int(value)
        else:
            raise ValueError(f"„{value}” nie jest liczbą całkowitą.")
        if not minimum <= number <= maximum:
            raise ValueError(f"Wartość {number} jest spoza zakresu {minimum}–{maximum}.")
        return number

    return parse


def _enum(enum_type: type[RoomType] | type[ClassType]) -> Parser:
    allowed = ", ".join(member.value for member in enum_type)

    def parse(value: Any) -> Any:
        if value is None:
            raise ValueError(f"Brak wartości; dozwolone: {allowed}.")
        if isinstance(value, str):
            try:
                return enum_type(value.strip().lower())
            except ValueError:
                pass
        raise ValueError(f"Nieznana wartość „{value}”; dozwolone: {allowed}.")

    return parse


def _group_codes(value: Any) -> tuple[str, ...]:
    """Kod grupy albo kilka kodów zajęć łączonych rozdzielonych `|`."""
    text = _as_text(value)
    if text is None:
        raise ValueError("Brak wartości.")
    codes = tuple(code.strip() for code in text.split(GROUP_SEPARATOR))
    if any(not code for code in codes):
        raise ValueError(
            f"Pusty kod grupy w „{text}” – kody zajęć łączonych rozdziel znakiem "
            f"„{GROUP_SEPARATOR}”, np. INF-2A{GROUP_SEPARATOR}INF-2B."
        )
    duplicates = sorted({code for code in codes if codes.count(code) > 1})
    if duplicates:
        raise ValueError(f"Grupa {_quote(duplicates)} jest podana więcej niż raz.")
    return codes


def _quote(values: list[str]) -> str:
    return ", ".join(f"„{value}”" for value in values)


_FILE_SPECS: dict[str, _FileSpec] = {
    "rooms": _FileSpec(
        required=("code", "capacity", "room_type"),
        parsers={
            "code": _text(32),
            "capacity": _integer(1, 10_000),
            "room_type": _enum(RoomType),
        },
        key_column="code",
    ),
    "groups": _FileSpec(
        required=("code", "name", "size"),
        parsers={"code": _text(32), "name": _text(200), "size": _integer(1, 10_000)},
        key_column="code",
    ),
    "teachers": _FileSpec(
        required=("external_id", "first_name", "last_name"),
        optional=("title",),
        parsers={
            "external_id": _text(64),
            "title": _text(64, required=False),
            "first_name": _text(100),
            "last_name": _text(100),
        },
        key_column="external_id",
    ),
    "courses": _FileSpec(
        required=("code", "name"),
        parsers={"code": _text(64), "name": _text(200)},
        key_column="code",
    ),
    "assignments": _FileSpec(
        required=(
            "course_code",
            "teacher_external_id",
            "group_code",
            "class_type",
            "required_room_type",
            "units_per_week",
        ),
        parsers={
            "course_code": _text(64),
            "teacher_external_id": _text(64),
            "group_code": _group_codes,
            "class_type": _enum(ClassType),
            "required_room_type": _enum(RoomType),
            "units_per_week": _integer(1, 50),
        },
    ),
}

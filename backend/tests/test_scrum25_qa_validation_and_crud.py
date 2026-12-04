"""Zestaw testów jakościowych (QA), transakcyjności walidacji oraz operacji CRUD dla SCRUM-25.

Realizuje wymagania:
- P-06: Testy automatyczne w pytest (jednostkowe i integracyjne)
- FR-03, FR-04: Konfiguracja siatki godzin oraz import danych wejściowych
- FR-05, NFR-05: Transakcyjna walidacja importu („wszystko albo nic” – rollback przy błędzie)
  wraz ze szczegółowym raportem błędów zawierającym numer wiersza i nazwę kolumny
- FR-06: Ręczne zarządzanie rekordami (operacje CRUD i ograniczenia integralności)
- FR-07: Twarde reguły planowania (sprawdzanie pojemności sal dla grup i wykładów łączonych)
- NFR-04: Anonimizacja i brak danych osobowych studentów
- D-10: Weryfikacja pełnego syntetycznego zbioru referencyjnego z data/usos-export/
"""

import io
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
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
    TimeSlot,
)
from app.schemas.time_slots import TimeSlotCreate
from app.services import time_grid

URL_IMPORTS = "/api/imports"
URL_TIME_SLOTS = "/api/time-slots"
REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_DIR = REPO_ROOT / "data" / "usos-export"

ASSIGNMENTS_HEADER = (
    "course_code,teacher_external_id,group_code,class_type,required_room_type,units_per_week\n"
)

_VALID_BASE_BUNDLE = {
    "rooms": "code,capacity,room_type\nS1.01,40,classroom\nS1.02,60,lecture_hall\nL1.01,25,lab\n",
    "groups": "code,name,size\nINF-1,Informatyka R1,30\nINF-2,Informatyka R2,25\n",
    "courses": "code,name\nPROG1,Wstęp do programowania\nALG1,Algorytmy 1\n",
    "teachers": (
        "external_id,title,first_name,last_name\n" "T01,dr,Jan,Kowalski\n" "T02,prof.,Adam,Nowak\n"
    ),
    "assignments": (
        ASSIGNMENTS_HEADER + "PROG1,T01,INF-1,lecture,lecture_hall,2\nALG1,T02,INF-2,lab,lab,2\n"
    ),
}


def _create_bundle(overrides: dict[str, str] | None = None) -> dict[str, tuple[str, bytes, str]]:
    data = {**_VALID_BASE_BUNDLE, **(overrides or {})}
    return {
        name: (f"{name}.csv", content.encode("utf-8"), "text/csv") for name, content in data.items()
    }


def _counts(db: Session) -> dict[str, int]:
    return {
        "rooms": db.scalar(select(func.count()).select_from(Room)) or 0,
        "groups": db.scalar(select(func.count()).select_from(StudentGroup)) or 0,
        "courses": db.scalar(select(func.count()).select_from(Course)) or 0,
        "teachers": db.scalar(select(func.count()).select_from(Teacher)) or 0,
        "assignments": db.scalar(select(func.count()).select_from(Assignment)) or 0,
        "assignment_groups": db.scalar(select(func.count()).select_from(AssignmentGroup)) or 0,
    }


def _create_xlsx_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ==============================================================================
# 1. Zbiór referencyjny USOS D-10 – pełna weryfikacja integralności
# ==============================================================================


def test_qa_synthetic_reference_dataset_full_import(client: TestClient, db: Session) -> None:
    """Weryfikuje poprawność wczytania pełnego syntetycznego zbioru referencyjnego D-10.

    Sprawdza liczbę obiektów oraz integralność relacji w bazie danych.
    """
    file_names = ("rooms", "groups", "courses", "teachers", "assignments")
    files = {
        name: (f"{name}.csv", (SYNTHETIC_DIR / f"{name}.csv").read_bytes(), "text/csv")
        for name in file_names
    }

    response = client.post(URL_IMPORTS, files=files)
    assert (
        response.status_code == 200
    ), f"Import zbioru referencyjnego zakończony błędem: {response.text}"

    counts = response.json()
    assert counts["rooms"] == 30
    assert counts["groups"] == 48
    assert counts["courses"] == 40
    assert counts["teachers"] == 100
    assert counts["assignments"] == 600

    db_counts = _counts(db)
    assert db_counts["rooms"] == 30
    assert db_counts["groups"] == 48
    assert db_counts["courses"] == 40
    assert db_counts["teachers"] == 100
    assert db_counts["assignments"] == 600

    # Sprawdzenie relacji: każde przypisanie ma przypisane grupy, prowadzącego i kurs
    assignments = list(db.scalars(select(Assignment)))
    assert len(assignments) == 600
    for a in assignments:
        assert a.course is not None
        assert a.teacher is not None
        assert len(a.groups) >= 1
        assert a.units_per_week >= 1

    # Weryfikacja braku danych osobowych studentów (NFR-04):
    # Tabele StudentGroup zawierają tylko kod i liczebność, brak tabeli Student
    groups = list(db.scalars(select(StudentGroup)))
    for g in groups:
        assert g.size > 0
        assert not hasattr(g, "students")


# ==============================================================================
# 2. Transakcyjność walidacji (NFR-05, FR-05) – Rollback i raport błędów
# ==============================================================================


@pytest.mark.parametrize(
    ("corrupted_file", "bad_content", "expected_col", "expected_row", "error_subtext"),
    [
        # Błędy w pliku rooms
        (
            "rooms",
            "code,capacity,room_type\nS1.01,-10,classroom\n",
            "capacity",
            2,
            "spoza zakresu",
        ),
        (
            "rooms",
            "code,capacity,room_type\nS1.01,zero,classroom\n",
            "capacity",
            2,
            "nie jest liczbą całkowitą",
        ),
        (
            "rooms",
            "code,capacity,room_type\nS1.01,30,unknown_room_type\n",
            "room_type",
            2,
            "dozwolone",
        ),
        (
            "rooms",
            "code,capacity,room_type\n,30,classroom\n",
            "code",
            2,
            "brak wartości",
        ),
        # Błędy w pliku groups
        (
            "groups",
            "code,name,size\nINF-1,Informatyka,-5\n",
            "size",
            2,
            "spoza zakresu",
        ),
        (
            "groups",
            "code,name,size\n,Informatyka,25\n",
            "code",
            2,
            "brak wartości",
        ),
        # Błędy w pliku teachers
        (
            "teachers",
            "external_id,title,first_name,last_name\n,dr,Jan,Kowalski\n",
            "external_id",
            2,
            "brak wartości",
        ),
        (
            "teachers",
            "external_id,title,first_name,last_name\nT01,dr,,Kowalski\n",
            "first_name",
            2,
            "brak wartości",
        ),
        (
            "teachers",
            "external_id,title,first_name,last_name\nT01,dr,Jan,\n",
            "last_name",
            2,
            "brak wartości",
        ),
        # Błędy w pliku courses
        (
            "courses",
            "code,name\n,Algorytmy\n",
            "code",
            2,
            "brak wartości",
        ),
        (
            "courses",
            "code,name\nALG1,\n",
            "name",
            2,
            "brak wartości",
        ),
        # Błędy w pliku assignments
        (
            "assignments",
            ASSIGNMENTS_HEADER + "NON_EXISTENT_COURSE,T01,INF-1,lecture,lecture_hall,2\n",
            "course_code",
            2,
            "nie występuje w pliku przedmiotów",
        ),
        (
            "assignments",
            ASSIGNMENTS_HEADER + "PROG1,NON_EXISTENT_TEACHER,INF-1,lecture,lecture_hall,2\n",
            "teacher_external_id",
            2,
            "nie występuje w pliku prowadzących",
        ),
        (
            "assignments",
            ASSIGNMENTS_HEADER + "PROG1,T01,NON_EXISTENT_GROUP,lecture,lecture_hall,2\n",
            "group_code",
            2,
            "nie występuje w pliku grup",
        ),
        (
            "assignments",
            ASSIGNMENTS_HEADER + "PROG1,T01,INF-1,invalid_type,lecture_hall,2\n",
            "class_type",
            2,
            "dozwolone",
        ),
        (
            "assignments",
            ASSIGNMENTS_HEADER + "PROG1,T01,INF-1,lecture,invalid_room,2\n",
            "required_room_type",
            2,
            "dozwolone",
        ),
        (
            "assignments",
            ASSIGNMENTS_HEADER + "PROG1,T01,INF-1,lecture,lecture_hall,0\n",
            "units_per_week",
            2,
            "spoza zakresu",
        ),
    ],
)
def test_qa_atomic_rollback_on_single_validation_error(
    client: TestClient,
    db: Session,
    corrupted_file: str,
    bad_content: str,
    expected_col: str,
    expected_row: int,
    error_subtext: str,
) -> None:
    """NFR-05: Weryfikuje, że pojedynczy błąd w dowolnym pliku odrzuca cały import,

    zwraca numer wiersza i nazwę kolumny, a stan bazy danych pozostaje nienaruszony.
    """
    # 1. Zasilenie bazy poprawnymi danymi początkowymi
    assert client.post(URL_IMPORTS, files=_create_bundle()).status_code == 200
    baseline_counts = _counts(db)
    assert baseline_counts["rooms"] == 3

    # 2. Próba zaimportowania paczki z jednym uszkodzonym plikiem
    bad_bundle = _create_bundle({corrupted_file: bad_content})
    response = client.post(URL_IMPORTS, files=bad_bundle)

    assert response.status_code == 422
    body = response.json()
    assert "errors" in body

    # 3. Weryfikacja raportu błędów: plik, wiersz, kolumna
    matching_errors = [
        e
        for e in body["errors"]
        if e.get("file") == corrupted_file
        and e.get("row") == expected_row
        and e.get("column") == expected_col
    ]
    assert len(matching_errors) >= 1, (
        f"Nie znaleziono błędu dla {corrupted_file}:{expected_row}:{expected_col} "
        f"w {body['errors']}"
    )
    assert error_subtext.lower() in matching_errors[0]["message"].lower()

    # 4. Sprawdzenie stanu bazy – stan musi być w 100% identyczny jak przed próbą (rollback)
    db.expire_all()
    assert _counts(db) == baseline_counts


def test_qa_duplicate_key_detection_reports_exact_row(client: TestClient, db: Session) -> None:
    """Weryfikuje wykrywanie duplikatów kluczy i wskazywanie wiersza powtórzenia."""
    # Duplikat kodu sali w wierszu 4
    corrupted_rooms = (
        "code,capacity,room_type\n"
        "S1.01,30,classroom\n"
        "S1.02,30,classroom\n"
        "S1.01,30,classroom\n"
    )
    response = client.post(URL_IMPORTS, files=_create_bundle({"rooms": corrupted_rooms}))

    assert response.status_code == 422
    errors = response.json()["errors"]
    dup_error = next(e for e in errors if e["file"] == "rooms" and e["row"] == 4)
    assert dup_error["column"] == "code"
    assert "powtarza się" in dup_error["message"]
    assert "wierszu 2" in dup_error["message"]


def test_qa_room_capacity_violation_triggers_rollback(client: TestClient, db: Session) -> None:
    """FR-07: Walidacja reguły pojemności sali – odrzuca import, gdy grupa

    przekracza pojemność wszystkich sal danego typu.
    """
    # Grupa INF-GIANT ma 200 osób, a największa sala lecture_hall ma 60 miejsc
    bad_groups = "code,name,size\nINF-GIANT,Informatyka Gigantyczna,200\n"
    bad_assignments = ASSIGNMENTS_HEADER + "PROG1,T01,INF-GIANT,lecture,lecture_hall,2\n"

    response = client.post(
        URL_IMPORTS,
        files=_create_bundle({"groups": bad_groups, "assignments": bad_assignments}),
    )

    assert response.status_code == 422
    errors = response.json()["errors"]
    cap_error = next(e for e in errors if e["file"] == "assignments")
    assert "nie pomieści 200 osób" in cap_error["message"]
    assert cap_error["row"] == 2


# ==============================================================================
# 3. Zgodność formatów: XLSX vs CSV oraz obsługa kodowania i białych znaków
# ==============================================================================


def test_qa_xlsx_import_parity(client: TestClient, db: Session) -> None:
    """Weryfikuje pełną równorzędność importu plików XLSX względem CSV."""
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    xlsx_rooms = _create_xlsx_bytes(
        ["code", "capacity", "room_type"],
        [["XLS-1", 50, "classroom"], ["XLS-2", 100, "lecture_hall"]],
    )
    xlsx_groups = _create_xlsx_bytes(
        ["code", "name", "size"],
        [["G-XLS", "Grupa Excelowa", 30]],
    )
    xlsx_courses = _create_xlsx_bytes(
        ["code", "name"],
        [["C-XLS", "Kurs Excel"]],
    )
    xlsx_teachers = _create_xlsx_bytes(
        ["external_id", "title", "first_name", "last_name"],
        [["T-XLS", "mgr", "Ewa", "Zielinska"]],
    )
    xlsx_assignments = _create_xlsx_bytes(
        [
            "course_code",
            "teacher_external_id",
            "group_code",
            "class_type",
            "required_room_type",
            "units_per_week",
        ],
        [["C-XLS", "T-XLS", "G-XLS", "lecture", "lecture_hall", 2]],
    )

    files = {
        "rooms": ("rooms.xlsx", xlsx_rooms, xlsx_mime),
        "groups": ("groups.xlsx", xlsx_groups, xlsx_mime),
        "courses": ("courses.xlsx", xlsx_courses, xlsx_mime),
        "teachers": ("teachers.xlsx", xlsx_teachers, xlsx_mime),
        "assignments": ("assignments.xlsx", xlsx_assignments, xlsx_mime),
    }

    response = client.post(URL_IMPORTS, files=files)
    assert response.status_code == 200, response.text
    assert response.json()["rooms"] == 2
    assert response.json()["assignments"] == 1

    stored_room = db.scalar(select(Room).where(Room.code == "XLS-1"))
    assert stored_room is not None
    assert stored_room.capacity == 50


def test_qa_csv_utf8_bom_and_whitespace_trimming(client: TestClient, db: Session) -> None:
    """Weryfikuje odporność parsera na BOM UTF-8 (częsty w Excelu) oraz białe znaki w komórkach."""
    bom_rooms = (
        "\ufeffcode , capacity , room_type \n"
        "  BOM.1  ,  45  ,  classroom  \n"
        "  BOM.2  ,  70  ,  lecture_hall  \n"
        "  BOM.3  ,  35  ,  lab  \n"
    )
    response = client.post(URL_IMPORTS, files=_create_bundle({"rooms": bom_rooms}))

    assert response.status_code == 200
    room = db.scalar(select(Room).where(Room.code == "BOM.1"))
    assert room is not None
    assert room.capacity == 45
    assert room.room_type == RoomType.CLASSROOM


# ==============================================================================
# 4. Operacje CRUD i spójność modeli domenowych (FR-06)
# ==============================================================================


def test_qa_room_crud_and_uniqueness_constraint(db: Session) -> None:
    """FR-06: Ręczne tworzenie, odczyt, modyfikacja i usuwanie sali oraz unikalność kodu."""
    # Create
    room = Room(code="CRUD-101", capacity=30, room_type=RoomType.CLASSROOM)
    db.add(room)
    db.commit()

    # Read
    saved = db.scalar(select(Room).where(Room.code == "CRUD-101"))
    assert saved is not None
    assert saved.capacity == 30

    # Update
    saved.capacity = 35
    db.commit()
    db.refresh(saved)
    assert saved.capacity == 35

    # Uniqueness constraint (IntegrityError rollback)
    duplicate_room = Room(code="CRUD-101", capacity=50, room_type=RoomType.LAB)
    db.add(duplicate_room)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # Delete
    db.delete(saved)
    db.commit()
    assert db.scalar(select(Room).where(Room.code == "CRUD-101")) is None


def test_qa_assignment_groups_cascade_on_delete(db: Session) -> None:
    """Weryfikuje poprawność czyszczenia powiązań M:N w tabeli łączącej AssignmentGroup."""
    course = Course(code="TEST-C", name="Test Course")
    teacher = Teacher(external_id="TEST-T", title="dr", first_name="A", last_name="B")
    g1 = StudentGroup(code="G1", name="Group 1", size=15)
    g2 = StudentGroup(code="G2", name="Group 2", size=15)
    assignment = Assignment(
        course=course,
        teacher=teacher,
        groups=[g1, g2],
        class_type=ClassType.LECTURE,
        required_room_type=RoomType.LECTURE_HALL,
        units_per_week=2,
    )
    db.add_all([course, teacher, g1, g2, assignment])
    db.commit()

    assign_id = assignment.id
    junction_count = db.scalar(
        select(func.count())
        .select_from(AssignmentGroup)
        .where(AssignmentGroup.assignment_id == assign_id)
    )
    assert junction_count == 2

    # Usunięcie przypisania powinno kaskadowo usunąć wpisy w tabeli łączącej
    db.delete(assignment)
    db.commit()

    remaining_junctions = db.scalar(
        select(func.count())
        .select_from(AssignmentGroup)
        .where(AssignmentGroup.assignment_id == assign_id)
    )
    assert remaining_junctions == 0


# ==============================================================================
# 5. Siatka godzin (FR-03) – CRUD, wykrywanie konfliktów i transakcyjny import
# ==============================================================================


def test_qa_time_slot_crud_and_conflict_prevention(client: TestClient, db: Session) -> None:
    """FR-03: Testy tworzenia, edycji i blokowania nakładających się pasm godzinowych."""
    # Utworzenie poprawnego pasma
    resp = client.post(
        URL_TIME_SLOTS,
        json={"day_of_week": 0, "start_time": "08:00", "end_time": "09:30"},
    )
    assert resp.status_code == 201
    slot_id = resp.json()["id"]

    # Próba utworzenia pasma nakładającego się na istniejący (09:00 - 10:30 tego samego dnia)
    resp_overlap = client.post(
        URL_TIME_SLOTS,
        json={"day_of_week": 0, "start_time": "09:00", "end_time": "10:30"},
    )
    assert resp_overlap.status_code == 409
    assert "nachodzi na" in resp_overlap.json()["detail"]

    # Edycja pasma na bezkolizyjne
    resp_update = client.put(
        f"{URL_TIME_SLOTS}/{slot_id}",
        json={"day_of_week": 0, "start_time": "08:15", "end_time": "09:45"},
    )
    assert resp_update.status_code == 200
    assert resp_update.json()["start_time"] == "08:15:00"

    # Usunięcie pasma
    resp_del = client.delete(f"{URL_TIME_SLOTS}/{slot_id}")
    assert resp_del.status_code == 204

    # Weryfikacja, że slot nie istnieje
    resp_get = client.get(f"{URL_TIME_SLOTS}/{slot_id}")
    assert resp_get.status_code == 404


def test_qa_time_grid_file_import_transactional_rollback(client: TestClient, db: Session) -> None:
    """FR-05, NFR-05: Weryfikacja transakcyjnego importu siatki godzin z pliku CSV."""
    # Początkowy stan siatki
    time_grid.create_time_slot(
        db, TimeSlotCreate(day_of_week=0, start_time="08:00", end_time="09:30")
    )
    initial_count = db.scalar(select(func.count()).select_from(TimeSlot))
    assert initial_count == 1

    # Plik z nakładającymi się pasmami (wiersz 2: 08:00-09:30, wiersz 3: 09:00-10:30)
    overlapping_csv = "day_of_week,start_time,end_time\n0,08:00,09:30\n0,09:00,10:30\n"
    response = client.post(
        f"{URL_TIME_SLOTS}/import",
        files={"file": ("time_grid.csv", overlapping_csv.encode("utf-8"), "text/csv")},
    )

    assert response.status_code == 422
    errors = response.json()["errors"]
    assert any("nachodzi na blok" in e["message"] for e in errors)

    # Rollback: stan siatki nie uległ zmianie
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(TimeSlot)) == initial_count

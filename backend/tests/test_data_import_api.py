from collections.abc import Mapping
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Assignment, AssignmentGroup, Course, Room, StudentGroup, Teacher
from app.services import data_import

URL = "/api/imports"
FILE_NAMES = ("rooms", "groups", "courses", "teachers", "assignments")
REPO_ROOT = Path(__file__).resolve().parents[2]
ASSIGNMENTS_HEADER = (
    "course_code,teacher_external_id,group_code,class_type,required_room_type,units_per_week\n"
)

_DEFAULT_FILES = {
    "rooms": "code,capacity,room_type\nA1.12,32,classroom\n",
    "groups": "code,name,size\nINF-2A,Informatyka 2A,28\n",
    "courses": "code,name\nASD,Algorytmy i struktury danych\n",
    "teachers": "external_id,title,first_name,last_name\nT001,dr,Anna,Nowak\n",
    "assignments": ASSIGNMENTS_HEADER + "ASD,T001,INF-2A,lab,classroom,1\n",
}


def _upload_files(
    overrides: Mapping[str, str] | None = None,
) -> dict[str, tuple[str, bytes, str]]:
    contents = {**_DEFAULT_FILES, **(overrides or {})}
    return {
        name: (f"{name}.csv", content.encode(), "text/csv") for name, content in contents.items()
    }


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def _counts(db: Session) -> dict[str, int]:
    models = (Room, StudentGroup, Course, Teacher, Assignment, AssignmentGroup)
    return {model.__name__: _count(db, model) for model in models}


def _errors(response) -> set[tuple[str | None, int | None, str | None]]:
    return {(e["file"], e["row"], e["column"]) for e in response.json()["errors"]}


def test_imports_all_files_as_one_bundle(client: TestClient, db: Session) -> None:
    response = client.post(URL, files=_upload_files())

    assert response.status_code == 200
    assert response.json() == {
        "rooms": 1,
        "groups": 1,
        "courses": 1,
        "teachers": 1,
        "assignments": 1,
    }
    assignment = db.scalar(select(Assignment))
    assert assignment is not None
    assert [group.code for group in assignment.groups] == ["INF-2A"]


def test_import_replaces_previous_input_data(client: TestClient, db: Session) -> None:
    assert client.post(URL, files=_upload_files()).status_code == 200

    response = client.post(
        URL,
        files=_upload_files(
            {
                "rooms": "code,capacity,room_type\nB2.01,40,lab\nB2.02,40,lab\n",
                "assignments": ASSIGNMENTS_HEADER + "ASD,T001,INF-2A,lab,lab,2\n",
            }
        ),
    )

    assert response.status_code == 200
    assert sorted(db.scalars(select(Room.code))) == ["B2.01", "B2.02"]
    assert _counts(db) == {
        "Room": 2,
        "StudentGroup": 1,
        "Course": 1,
        "Teacher": 1,
        "Assignment": 1,
        "AssignmentGroup": 1,
    }
    assert db.scalar(select(Assignment.units_per_week)) == 2


def test_failed_import_keeps_previous_data(client: TestClient, db: Session) -> None:
    assert client.post(URL, files=_upload_files()).status_code == 200
    before = _counts(db)

    response = client.post(
        URL, files=_upload_files({"rooms": "code,capacity,room_type\nZ9,dużo,lab\n"})
    )

    assert response.status_code == 422
    assert _counts(db) == before
    assert list(db.scalars(select(Room.code))) == ["A1.12"]


def test_combined_classes_link_all_groups_and_sum_sizes(client: TestClient, db: Session) -> None:
    files = {
        "rooms": "code,capacity,room_type\nAULA,60,lecture_hall\n",
        "groups": "code,name,size\nINF-2A,Inf 2A,28\nINF-2B,Inf 2B,30\n",
        "assignments": ASSIGNMENTS_HEADER + "ASD,T001, INF-2A | INF-2B ,lecture,lecture_hall,1\n",
    }
    response = client.post(URL, files=_upload_files(files))

    assert response.status_code == 200
    assignment = db.scalar(select(Assignment))
    assert sorted(group.code for group in assignment.groups) == ["INF-2A", "INF-2B"]

    files["rooms"] = "code,capacity,room_type\nAULA,57,lecture_hall\n"
    response = client.post(URL, files=_upload_files(files))

    assert response.status_code == 422
    [error] = response.json()["errors"]
    assert (error["file"], error["row"], error["column"]) == ("assignments", 2, "group_code")
    assert "58" in error["message"]


def test_import_reports_reference_and_room_capacity_errors_without_saving(
    client: TestClient, db: Session
) -> None:
    response = client.post(
        URL,
        files=_upload_files(
            {
                "rooms": "code,capacity,room_type\nA1.12,20,classroom\n",
                "courses": "code,name\n",
                "assignments": ASSIGNMENTS_HEADER
                + "ASD,T001,INF-2A,lab,classroom,1\n"
                + "ASD,T999,INF-2A|INF-9Z,lab,classroom,1\n",
            }
        ),
    )

    assert response.status_code == 422
    assert _errors(response) == {
        ("assignments", 2, "course_code"),
        ("assignments", 2, "group_code"),  # pojemność: 28 osób, sala ma 20
        ("assignments", 3, "course_code"),
        ("assignments", 3, "teacher_external_id"),
        ("assignments", 3, "group_code"),  # INF-9Z nie istnieje
    }
    messages = [e["message"] for e in response.json()["errors"]]
    assert "„T999” nie występuje w pliku prowadzących." in messages
    assert "Żadna sala typu classroom nie pomieści 28 osób." in messages
    assert all(value == 0 for value in _counts(db).values())


def test_import_reports_row_and_reference_errors_together(client: TestClient) -> None:
    """Pełny raport: błąd typu w jednym pliku nie ukrywa błędów referencji w innym."""
    response = client.post(
        URL,
        files=_upload_files(
            {
                "groups": "code,name,size\nINF-2A,Informatyka 2A,dwadzieścia\n",
                "assignments": ASSIGNMENTS_HEADER + "XYZ,T001,INF-2A,lab,classroom,0\n",
            }
        ),
    )

    assert response.status_code == 422
    assert _errors(response) == {
        ("groups", 2, "size"),
        ("assignments", 2, "units_per_week"),
        ("assignments", 2, "course_code"),
    }
    by_column = {e["column"]: e["message"] for e in response.json()["errors"]}
    assert by_column["size"] == "„dwadzieścia” nie jest liczbą całkowitą."


def test_capacity_is_not_checked_when_rooms_file_has_errors(client: TestClient) -> None:
    response = client.post(
        URL,
        files=_upload_files(
            {"rooms": "code,capacity,room_type\nA1.12,20,classroom\nA1.13,10,kuchnia\n"}
        ),
    )

    assert response.status_code == 422
    assert _errors(response) == {("rooms", 3, "room_type")}


def test_import_reports_missing_columns_and_invalid_types(client: TestClient) -> None:
    response = client.post(
        URL,
        files=_upload_files(
            {
                "rooms": "code,room_type\nA1.12,classroom\n",
                "groups": "code,name,size\nINF-2A,Informatyka 2A,dużo\n",
            }
        ),
    )

    assert response.status_code == 422
    errors = response.json()["errors"]
    assert any(
        e["file"] == "rooms" and e["row"] is None and "capacity" in e["message"] for e in errors
    )
    assert ("groups", 2, "size") in _errors(response)


def _assignment(groups: str = "INF-2A", class_type: str = "lab", units: int = 1) -> str:
    return ASSIGNMENTS_HEADER + f"ASD,T001,{groups},{class_type},classroom,{units}\n"


@pytest.mark.parametrize(
    ("file_name", "content", "column", "message"),
    [
        ("rooms", "code,capacity,room_type\nA1,0,lab\n", "capacity", "spoza zakresu 1–10000"),
        ("groups", "code,name,size\nINF-2A,G,10001\n", "size", "spoza zakresu 1–10000"),
        ("rooms", "code,capacity,room_type\n" + "A" * 33 + ",10,lab\n", "code", "32 znaków"),
        (
            "teachers",
            "external_id,title,first_name,last_name\nT001,dr,,Nowak\n",
            "first_name",
            "Brak wartości.",
        ),
        ("assignments", _assignment(units=51), "units_per_week", "1–50"),
        ("assignments", _assignment(groups="INF-2A|"), "group_code", "Pusty kod"),
        ("assignments", _assignment(groups="INF-2A|INF-2A"), "group_code", "niż raz"),
        ("assignments", _assignment(class_type="wyklad"), "class_type", "dozwolone"),
    ],
)
def test_import_validates_value_rules(
    client: TestClient, file_name: str, content: str, column: str, message: str
) -> None:
    response = client.post(URL, files=_upload_files({file_name: content}))

    assert response.status_code == 422
    [error] = response.json()["errors"]
    assert (error["file"], error["row"], error["column"]) == (file_name, 2, column)
    assert message in error["message"]


def test_duplicate_key_points_to_first_occurrence(client: TestClient) -> None:
    response = client.post(
        URL,
        files=_upload_files(
            {"rooms": "code,capacity,room_type\nA1.12,32,classroom\nA1.12,40,lab\n"}
        ),
    )

    assert response.status_code == 422
    [error] = response.json()["errors"]
    assert (error["file"], error["row"], error["column"]) == ("rooms", 3, "code")
    assert error["message"] == "Wartość „A1.12” powtarza się – występuje już w wierszu 2."


def test_teacher_title_column_is_optional(client: TestClient, db: Session) -> None:
    response = client.post(
        URL,
        files=_upload_files({"teachers": "external_id,first_name,last_name\nT001,Anna,Nowak\n"}),
    )

    assert response.status_code == 200
    assert db.scalar(select(Teacher.title)) == ""


def test_import_reports_missing_file_in_standard_error_response(client: TestClient) -> None:
    files = _upload_files()
    files.pop("courses")

    response = client.post(URL, files=files)

    assert response.status_code == 422
    [issue] = response.json()["errors"]
    assert (issue["file"], issue["row"], issue["column"]) == ("courses", None, None)
    assert "Brak wymaganego pliku" in issue["message"]


def test_error_report_is_limited(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(data_import, "MAX_REPORTED_ISSUES", 3)
    rows = "".join(f"G{i},Grupa,abc\n" for i in range(5))

    response = client.post(URL, files=_upload_files({"groups": "code,name,size\n" + rows}))

    assert response.status_code == 422
    body = response.json()
    assert len(body["errors"]) == 3
    assert "pierwsze 3 z" in body["detail"]


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
def test_repository_templates_import_cleanly(
    client: TestClient, db: Session, extension: str
) -> None:
    templates = REPO_ROOT / "data" / "templates"
    files = {
        name: (f"{name}.{extension}", (templates / f"{name}.{extension}").read_bytes())
        for name in FILE_NAMES
    }

    response = client.post(URL, files=files)

    assert response.status_code == 200, response.json()
    combined = [a for a in db.scalars(select(Assignment)) if len(a.groups) > 1]
    assert len(combined) == 1


def test_synthetic_usos_export_imports_cleanly(client: TestClient) -> None:
    export = REPO_ROOT / "data" / "usos-export"
    files = {name: (f"{name}.csv", (export / f"{name}.csv").read_bytes()) for name in FILE_NAMES}

    response = client.post(URL, files=files)

    assert response.status_code == 200, response.json()
    assert response.json()["assignments"] > 0


def test_database_failure_rolls_back_every_change(
    client: TestClient, db: Session, monkeypatch
) -> None:
    assert client.post(URL, files=_upload_files()).status_code == 200
    before = _counts(db)

    original_flush = Session.flush
    flush_count = 0

    def fail_second_flush(self, *args, **kwargs) -> None:
        nonlocal flush_count
        flush_count += 1
        if flush_count == 2:
            raise IntegrityError("test failure", {}, Exception())
        original_flush(self, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", fail_second_flush)
    response = client.post(
        URL, files=_upload_files({"rooms": "code,capacity,room_type\nNEW,99,classroom\n"})
    )
    monkeypatch.undo()

    assert response.status_code == 409
    db.expire_all()
    assert _counts(db) == before
    assert list(db.scalars(select(Room.code))) == ["A1.12"]

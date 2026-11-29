from collections.abc import Mapping

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Assignment, AssignmentGroup, Course, Room, StudentGroup, Teacher

URL = "/api/imports"

_DEFAULT_FILES = {
    "rooms": "code,capacity,room_type\nA1.12,32,classroom\n",
    "groups": "code,name,size\nINF-2A,Informatyka 2A,28\n",
    "courses": "code,name\nASD,Algorytmy i struktury danych\n",
    "teachers": "external_id,title,first_name,last_name\nT001,dr,Anna,Nowak\n",
    "assignments": (
        "course_code,teacher_external_id,group_code,class_type,required_room_type,units_per_week\n"
        "ASD,T001,INF-2A,lab,classroom,1\n"
    ),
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


def test_import_reports_reference_and_room_capacity_errors_without_saving(
    client: TestClient, db: Session
) -> None:
    response = client.post(
        URL,
        files=_upload_files(
            {
                "rooms": "code,capacity,room_type\nA1.12,20,classroom\n",
                "groups": "code,name,size\nINF-2A,Informatyka 2A,28\n",
                "courses": "code,name\n",
                "assignments": (
                    "course_code,teacher_external_id,group_code,class_type,"
                    "required_room_type,units_per_week\n"
                    "ASD,T001,INF-2A,lab,classroom,1\n"
                ),
            }
        ),
    )

    assert response.status_code == 422
    errors = response.json()["errors"]
    assert {(error["row"], error["column"]) for error in errors} == {
        (2, "course_code"),
        (2, "required_room_type"),
    }
    assert all("assignments.csv" in error["message"] for error in errors)
    assert _count(db, Room) == 0
    assert _count(db, StudentGroup) == 0
    assert _count(db, Course) == 0
    assert _count(db, Teacher) == 0
    assert _count(db, Assignment) == 0
    assert _count(db, AssignmentGroup) == 0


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
    assert any(error["row"] is None and "rooms.csv" in error["message"] for error in errors)
    assert any(
        error["row"] == 2 and error["column"] == "size" and "groups.csv" in error["message"]
        for error in errors
    )


def test_import_reports_missing_file_in_standard_error_response(client: TestClient) -> None:
    files = _upload_files()
    files.pop("courses")

    response = client.post(URL, files=files)

    assert response.status_code == 422
    [issue] = response.json()["errors"]
    assert issue["row"] is None
    assert issue["column"] is None
    assert "Brak wymaganego pliku" in issue["message"]


def test_database_failure_rolls_back_every_inserted_entity(
    client: TestClient, db: Session, monkeypatch
) -> None:
    original_flush = Session.flush
    flush_count = 0

    def fail_second_flush(self, *args, **kwargs) -> None:
        nonlocal flush_count
        flush_count += 1
        if flush_count == 2:
            raise IntegrityError("test failure", {}, Exception())
        original_flush(self, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", fail_second_flush)
    response = client.post(URL, files=_upload_files())
    monkeypatch.undo()

    assert response.status_code == 409
    assert _count(db, Room) == 0
    assert _count(db, StudentGroup) == 0
    assert _count(db, Course) == 0
    assert _count(db, Teacher) == 0
    assert _count(db, Assignment) == 0
    assert _count(db, AssignmentGroup) == 0

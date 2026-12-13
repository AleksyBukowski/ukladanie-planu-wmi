"""Ręczna edycja danych wejściowych przez API: sale, grupy, prowadzący, przedmioty, zajęcia."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Assignment, AssignmentGroup, Room, StudentGroup

ROOM = {"code": "A1.12", "capacity": 60, "room_type": "lecture_hall"}
GROUP = {"code": "INF-1A", "name": "Informatyka R1 gr. A", "size": 30}
TEACHER = {"external_id": "T01", "title": "dr", "first_name": "Jan", "last_name": "Kowalski"}
COURSE = {"code": "ALG1", "name": "Algorytmy 1"}


def _create(client: TestClient, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/api/{path}", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _assignment_payload(course_id: int, teacher_id: int, group_ids: list[int]) -> dict[str, Any]:
    return {
        "course_id": course_id,
        "teacher_id": teacher_id,
        "group_ids": group_ids,
        "class_type": "lecture",
        "required_room_type": "lecture_hall",
        "units_per_week": 2,
    }


@pytest.fixture
def setup(client: TestClient) -> dict[str, Any]:
    """Sala 60 miejsc, dwie grupy po 30 osób, prowadzący, przedmiot i zajęcia z pierwszą grupą."""
    room = _create(client, "rooms", ROOM)
    group = _create(client, "groups", GROUP)
    group_b = _create(client, "groups", {**GROUP, "code": "INF-1B", "name": "gr. B"})
    teacher = _create(client, "teachers", TEACHER)
    course = _create(client, "courses", COURSE)
    assignment = _create(
        client, "assignments", _assignment_payload(course["id"], teacher["id"], [group["id"]])
    )
    return {
        "room": room,
        "group": group,
        "group_b": group_b,
        "teacher": teacher,
        "course": course,
        "assignment": assignment,
    }


# --- Wspólny cykl CRUD dla zasobów bez zależności -----------------------------------------


@pytest.mark.parametrize(
    ("path", "payload", "changed"),
    [
        ("rooms", ROOM, {"capacity": 80, "room_type": "classroom"}),
        ("groups", GROUP, {"name": "Nowa nazwa", "size": 25}),
        ("teachers", TEACHER, {"title": "prof.", "last_name": "Nowak"}),
        ("courses", COURSE, {"name": "Algorytmy i struktury danych"}),
    ],
)
def test_crud_cycle(
    client: TestClient, path: str, payload: dict[str, Any], changed: dict[str, Any]
) -> None:
    created = _create(client, path, payload)
    record_id = created.pop("id")
    assert created == payload

    assert client.get(f"/api/{path}").json() == [{"id": record_id, **payload}]
    assert client.get(f"/api/{path}/{record_id}").json() == {"id": record_id, **payload}

    updated = client.put(f"/api/{path}/{record_id}", json={**payload, **changed})
    assert updated.status_code == 200, updated.text
    assert updated.json() == {"id": record_id, **payload, **changed}

    assert client.delete(f"/api/{path}/{record_id}").status_code == 204
    assert client.get(f"/api/{path}/{record_id}").status_code == 404
    assert client.get(f"/api/{path}").json() == []


@pytest.mark.parametrize("path", ["rooms", "groups", "teachers", "courses", "assignments"])
def test_missing_record_returns_404(client: TestClient, path: str) -> None:
    assert client.get(f"/api/{path}/999").status_code == 404
    assert client.delete(f"/api/{path}/999").status_code == 404
    payloads = {
        "rooms": ROOM,
        "groups": GROUP,
        "teachers": TEACHER,
        "courses": COURSE,
        "assignments": _assignment_payload(1, 1, [1]),
    }
    response = client.put(f"/api/{path}/999", json=payloads[path])
    assert response.status_code == 404
    assert "999" in response.json()["detail"]


@pytest.mark.parametrize(
    ("path", "payload", "key"),
    [
        ("rooms", ROOM, "code"),
        ("groups", GROUP, "code"),
        ("teachers", TEACHER, "external_id"),
        ("courses", COURSE, "code"),
    ],
)
def test_duplicate_key_is_rejected(
    client: TestClient, path: str, payload: dict[str, Any], key: str
) -> None:
    first = _create(client, path, payload)
    other = _create(client, path, {**payload, key: "OTHER"})

    response = client.post(f"/api/{path}", json=payload)
    assert response.status_code == 409
    assert "już istnieje" in response.json()["detail"]

    # Zmiana innego rekordu na zajęty klucz też jest odrzucana…
    response = client.put(f"/api/{path}/{other['id']}", json=payload)
    assert response.status_code == 409
    # …ale zapis rekordu z jego własnym kluczem jest poprawny.
    assert client.put(f"/api/{path}/{first['id']}", json=payload).status_code == 200
    assert len(client.get(f"/api/{path}").json()) == 2


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("rooms", {**ROOM, "code": "   "}),
        ("rooms", {**ROOM, "capacity": 0}),
        ("rooms", {**ROOM, "room_type": "gym"}),
        ("rooms", {**ROOM, "code": "X" * 33}),
        ("groups", {**GROUP, "size": -1}),
        ("groups", {**GROUP, "name": ""}),
        ("teachers", {**TEACHER, "last_name": " "}),
        ("courses", {**COURSE, "code": None}),
    ],
)
def test_invalid_payload_is_rejected(
    client: TestClient, db: Session, path: str, payload: dict[str, Any]
) -> None:
    assert client.post(f"/api/{path}", json=payload).status_code == 422
    assert client.get(f"/api/{path}").json() == []


def test_text_fields_are_trimmed(client: TestClient) -> None:
    room = _create(client, "rooms", {**ROOM, "code": "  A1.12  "})
    assert room["code"] == "A1.12"


def test_teacher_without_usos_id(client: TestClient) -> None:
    payload = {"external_id": "  ", "first_name": "Anna", "last_name": "Zielińska"}
    first = _create(client, "teachers", payload)
    second = _create(client, "teachers", {**payload, "external_id": None})
    assert first["external_id"] is None
    assert first["title"] == ""
    assert second["external_id"] is None  # brak identyfikatora nie narusza unikalności


# --- Zajęcia ------------------------------------------------------------------------------


def test_assignment_crud(client: TestClient, setup: dict[str, Any]) -> None:
    assignment = setup["assignment"]
    group_ids = sorted([setup["group"]["id"], setup["group_b"]["id"]])
    assert assignment["group_ids"] == [setup["group"]["id"]]
    assert client.get("/api/assignments").json() == [assignment]

    # Zajęcia łączone: dwie grupy po 30 osób mieszczą się w sali na 60 miejsc.
    payload = {
        **_assignment_payload(setup["course"]["id"], setup["teacher"]["id"], group_ids),
        "class_type": "exercises",
        "units_per_week": 1,
    }
    response = client.put(f"/api/assignments/{assignment['id']}", json=payload)
    assert response.status_code == 200, response.text
    assert response.json() == {"id": assignment["id"], **payload}

    assert client.delete(f"/api/assignments/{assignment['id']}").status_code == 204
    assert client.get("/api/assignments").json() == []


def test_assignment_reports_all_missing_references(
    client: TestClient, setup: dict[str, Any]
) -> None:
    payload = _assignment_payload(901, 902, [setup["group"]["id"], 903, 904])
    response = client.post("/api/assignments", json=payload)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "Przedmiot o id 901 nie istnieje." in detail
    assert "Prowadzący o id 902 nie istnieje." in detail
    assert "Grupy o id 903, 904 nie istnieją." in detail
    assert len(client.get("/api/assignments").json()) == 1


@pytest.mark.parametrize("group_ids", [[], "duplicate"])
def test_assignment_needs_distinct_groups(
    client: TestClient, setup: dict[str, Any], group_ids: Any
) -> None:
    if group_ids == "duplicate":
        group_ids = [setup["group"]["id"], setup["group"]["id"]]
    payload = _assignment_payload(setup["course"]["id"], setup["teacher"]["id"], group_ids)
    assert client.post("/api/assignments", json=payload).status_code == 422


def test_assignment_without_fitting_room_is_rejected(
    client: TestClient, db: Session, setup: dict[str, Any]
) -> None:
    big = _create(client, "groups", {**GROUP, "code": "INF-1C", "size": 31})
    group_ids = [setup["group"]["id"], big["id"]]
    payload = _assignment_payload(setup["course"]["id"], setup["teacher"]["id"], group_ids)

    response = client.post("/api/assignments", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Żadna sala typu lecture_hall nie pomieści 61 osób (suma grup zajęć łączonych)."
    )

    # Brak sali danego typu też jest błędem.
    lab = {**payload, "group_ids": [big["id"]], "required_room_type": "lab"}
    response = client.post("/api/assignments", json=lab)
    assert response.status_code == 422
    assert response.json()["detail"] == "Żadna sala typu lab nie pomieści 31 osób."

    # Nieudana zmiana istniejących zajęć niczego nie zapisuje.
    response = client.put(f"/api/assignments/{setup['assignment']['id']}", json=payload)
    assert response.status_code == 422
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Assignment)) == 1
    assert db.scalar(select(func.count()).select_from(AssignmentGroup)) == 1
    assignment = client.get(f"/api/assignments/{setup['assignment']['id']}").json()
    assert assignment == setup["assignment"]


# --- Reguła pojemności przy zmianach sal i grup (FR-07) -----------------------------------


def test_room_change_that_strands_assignment_is_rejected(
    client: TestClient, db: Session, setup: dict[str, Any]
) -> None:
    room_id = setup["room"]["id"]
    for change in ({"capacity": 29}, {"room_type": "classroom"}):
        response = client.put(f"/api/rooms/{room_id}", json={**ROOM, **change})
        assert response.status_code == 409
        detail = response.json()["detail"]
        assert "żadna sala typu lecture_hall nie pomieści zajęć o id" in detail
        assert "potrzeba do 30 miejsc" in detail

    response = client.delete(f"/api/rooms/{room_id}")
    assert response.status_code == 409

    db.expire_all()
    room = db.get(Room, room_id)
    assert room is not None
    assert (room.capacity, room.room_type) == (60, "lecture_hall")

    # Zmiana, po której zajęcia nadal się mieszczą, jest poprawna.
    assert client.put(f"/api/rooms/{room_id}", json={**ROOM, "capacity": 30}).status_code == 200
    # Gdy jest inna sala tego typu, starą można usunąć.
    _create(client, "rooms", {**ROOM, "code": "B2.01"})
    assert client.delete(f"/api/rooms/{room_id}").status_code == 204


def test_group_size_change_that_strands_assignment_is_rejected(
    client: TestClient, db: Session, setup: dict[str, Any]
) -> None:
    group_id = setup["group"]["id"]
    response = client.put(f"/api/groups/{group_id}", json={**GROUP, "size": 61})
    assert response.status_code == 409

    db.expire_all()
    group = db.get(StudentGroup, group_id)
    assert group is not None
    assert group.size == 30

    # Grupa bez zajęć może mieć dowolną liczebność.
    group_b = setup["group_b"]
    response = client.put(f"/api/groups/{group_b['id']}", json={**group_b, "size": 500})
    assert response.status_code == 200


# --- Usuwanie rekordów używanych w zajęciach ----------------------------------------------


@pytest.mark.parametrize(
    ("path", "key", "message"),
    [
        ("groups", "group", "Nie można usunąć grupy „INF-1A” – jest przypisana do zajęć"),
        ("teachers", "teacher", "Nie można usunąć prowadzącego Jan Kowalski – prowadzi zajęcia"),
        ("courses", "course", "Nie można usunąć przedmiotu „ALG1” – ma przypisane zajęcia"),
    ],
)
def test_record_used_by_assignment_cannot_be_deleted(
    client: TestClient, setup: dict[str, Any], path: str, key: str, message: str
) -> None:
    record_id = setup[key]["id"]
    response = client.delete(f"/api/{path}/{record_id}")
    assert response.status_code == 409
    assert response.json()["detail"].startswith(message)
    assert f"id zajęć: {setup['assignment']['id']}" in response.json()["detail"]
    assert client.get(f"/api/{path}/{record_id}").status_code == 200

    # Po usunięciu zajęć rekord można usunąć.
    assert client.delete(f"/api/assignments/{setup['assignment']['id']}").status_code == 204
    assert client.delete(f"/api/{path}/{record_id}").status_code == 204


def test_deleting_teacher_removes_availability(client: TestClient) -> None:
    teacher = _create(client, "teachers", TEACHER)
    slot = client.post(
        "/api/time-slots", json={"day_of_week": 0, "start_time": "08:00", "end_time": "09:30"}
    ).json()
    availability = [{"time_slot_id": slot["id"], "kind": "unavailable"}]
    url = f"/api/teachers/{teacher['id']}/availability"
    assert client.put(url, json=availability).status_code == 200

    assert client.delete(f"/api/teachers/{teacher['id']}").status_code == 204
    assert client.get(url).status_code == 404

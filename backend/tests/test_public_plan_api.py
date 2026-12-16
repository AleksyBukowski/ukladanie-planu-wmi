"""Testy publikacji planu i widoku publicznego dla studentów (SCRUM-14, FR-18, NFR-04, NFR-05)."""

from datetime import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    ClassType,
    Course,
    PlanEntry,
    PlanKind,
    PlanStatus,
    PlanVersion,
    Room,
    RoomType,
    StudentGroup,
    Teacher,
    TimeSlot,
)
from app.services import plan_versions


def _seed_completed_plan(db: Session) -> PlanVersion:
    slot = TimeSlot(day_of_week=0, start_time=time(8, 0), end_time=time(9, 30))
    room = Room(code="A1.12", capacity=32, room_type=RoomType.LAB)
    group = StudentGroup(code="INF-2A", name="Informatyka 2A", size=24)
    teacher = Teacher(external_id="T01", title="dr", first_name="Anna", last_name="Nowak")
    course = Course(code="ASD", name="Algorytmy i struktury danych")
    assignment = Assignment(
        course=course,
        teacher=teacher,
        groups=[group],
        class_type=ClassType.LAB,
        required_room_type=RoomType.LAB,
        units_per_week=1,
    )
    plan = PlanVersion(
        name="Plan Zima 2026",
        status=PlanStatus.COMPLETED,
        time_limit_seconds=60,
        kind=PlanKind.WORKING,
        scheduled_count=1,
        unscheduled_count=0,
    )
    db.add_all([slot, room, group, teacher, course, assignment, plan])
    db.flush()
    db.add(
        PlanEntry(
            plan_id=plan.id,
            assignment_id=assignment.id,
            time_slot_id=slot.id,
            room_id=room.id,
        )
    )
    db.commit()
    db.refresh(plan)
    return plan


def test_public_endpoints_when_nothing_published(client: TestClient) -> None:
    status_resp = client.get("/api/public/status")
    assert status_resp.status_code == 200
    assert status_resp.json() is None

    plan_resp = client.get("/api/public/plan")
    assert plan_resp.status_code == 404


def test_publish_sealed_snapshot_and_read_public_board(client: TestClient, db: Session) -> None:
    """Publikacja zapieczętowanej wersji nie narusza triggera niemodyfikowalności (NFR-05)."""
    working = _seed_completed_plan(db)
    snapshot = plan_versions.create_snapshot(db, working.id, "Wersja do publikacji")
    assert snapshot.sealed is True

    pub_resp = client.post(f"/api/plans/{snapshot.id}/publish")
    assert pub_resp.status_code == 200, pub_resp.text
    pub_data = pub_resp.json()
    assert pub_data["plan_id"] == snapshot.id
    assert pub_data["version_number"] == 1
    assert pub_data["description"] == "Wersja do publikacji"

    status_resp = client.get("/api/public/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["plan_id"] == snapshot.id

    board_resp = client.get("/api/public/plan")
    assert board_resp.status_code == 200
    board = board_resp.json()
    assert board["version_number"] == 1
    assert len(board["groups"]) == 1
    assert board["groups"][0]["code"] == "INF-2A"
    assert len(board["teachers"]) == 1
    assert board["teachers"][0]["name"] == "dr Anna Nowak"
    assert len(board["rooms"]) == 1
    assert len(board["entries"]) == 1
    # NFR-04: brak jakichkolwiek danych osobowych studentów
    assert "students" not in board["groups"][0]


def test_republish_replaces_previous_published_version(client: TestClient, db: Session) -> None:
    working = _seed_completed_plan(db)
    v1 = plan_versions.create_snapshot(db, working.id, "Wersja 1")
    v2 = plan_versions.create_snapshot(db, working.id, "Wersja 2")

    assert client.post(f"/api/plans/{v1.id}/publish").status_code == 200
    assert client.post(f"/api/plans/{v2.id}/publish").status_code == 200

    status_resp = client.get("/api/public/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["plan_id"] == v2.id
    assert status_resp.json()["version_number"] == 2


def test_unpublish_plan(client: TestClient, db: Session) -> None:
    working = _seed_completed_plan(db)
    assert client.post(f"/api/plans/{working.id}/publish").status_code == 200

    del_resp = client.delete("/api/public/plan")
    assert del_resp.status_code == 204

    assert client.get("/api/public/status").json() is None
    assert client.get("/api/public/plan").status_code == 404


def test_publish_nonexistent_or_pending_plan_fails(client: TestClient, db: Session) -> None:
    assert client.post("/api/plans/99999/publish").status_code == 404

    pending = PlanVersion(
        name="W trakcie",
        status=PlanStatus.PENDING,
        time_limit_seconds=60,
        kind=PlanKind.WORKING,
    )
    db.add(pending)
    db.commit()

    assert client.post(f"/api/plans/{pending.id}/publish").status_code == 409

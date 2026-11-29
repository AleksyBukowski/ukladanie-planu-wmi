"""Testy API generowania planu i dostępności prowadzących (FR-07, FR-08, FR-10, FR-11)."""

from datetime import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    ClassType,
    Course,
    PlanEntry,
    PlanStatus,
    PlanVersion,
    Room,
    RoomType,
    StudentGroup,
    Teacher,
    TimeSlot,
)
from app.services import plan_generation
from app.solver import model as solver_model
from app.solver.runner import SolverProcessError


@pytest.fixture(autouse=True)
def _solve_in_process(monkeypatch) -> None:
    """Domyślnie solver w tym samym procesie (szybciej); osobny proces ma własny test."""
    monkeypatch.setattr(plan_generation, "solve_in_subprocess", solver_model.solve)
    monkeypatch.setattr(plan_generation.get_settings(), "solver_workers", 2)


def _seed(db: Session, slot_count: int = 2) -> dict[str, object]:
    slots = [
        TimeSlot(day_of_week=0, start_time=time(8 + 2 * i), end_time=time(9 + 2 * i, 30))
        for i in range(slot_count)
    ]
    room = Room(code="A1.12", capacity=30, room_type=RoomType.CLASSROOM)
    big_group = StudentGroup(code="INF-2A", name="Inf 2A", size=28)
    other_group = StudentGroup(code="INF-2B", name="Inf 2B", size=25)
    teacher = Teacher(external_id="T001", title="dr", first_name="Anna", last_name="Nowak")
    course = Course(code="ASD", name="Algorytmy")
    fits = Assignment(
        course=course,
        teacher=teacher,
        groups=[big_group],
        class_type=ClassType.EXERCISES,
        required_room_type=RoomType.CLASSROOM,
        units_per_week=1,
    )
    too_big = Assignment(
        course=course,
        teacher=teacher,
        groups=[big_group, other_group],
        class_type=ClassType.LECTURE,
        required_room_type=RoomType.CLASSROOM,
        units_per_week=1,
    )
    db.add_all([*slots, room, fits, too_big])
    db.commit()
    return {"slots": slots, "teacher": teacher, "fits": fits, "too_big": too_big}


def test_generate_plan_returns_schedule_and_unscheduled_list(
    client: TestClient, db: Session
) -> None:
    data = _seed(db)

    response = client.post("/api/plans/generate", json={"name": "Test", "time_limit_seconds": 10})

    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    plan_id = response.json()["id"]

    detail = client.get(f"/api/plans/{plan_id}").json()
    assert detail["status"] == "completed"
    assert detail["solver_status"] == "OPTIMAL"
    assert (detail["scheduled_count"], detail["unscheduled_count"]) == (1, 1)
    [scheduled] = detail["scheduled"]
    assert scheduled["assignment_id"] == data["fits"].id
    assert scheduled["room_code"] == "A1.12"
    assert scheduled["teacher_name"] == "dr Anna Nowak"
    [unscheduled] = detail["unscheduled"]
    assert unscheduled["assignment_id"] == data["too_big"].id
    assert unscheduled["group_codes"] == ["INF-2A", "INF-2B"]
    assert unscheduled["units"] == 1
    assert unscheduled["reason"] == "Brak sali typu classroom mieszczącej 53 osób."
    assert "Nie przydzielono 1" in detail["message"]
    for field in ("created_at", "started_at", "finished_at"):
        assert detail[field].endswith(("+00:00", "Z")), detail[field]


def test_teacher_unavailability_from_api_is_respected(client: TestClient, db: Session) -> None:
    data = _seed(db)
    first_slot, second_slot = data["slots"]
    teacher_id = data["teacher"].id

    response = client.put(
        f"/api/teachers/{teacher_id}/availability",
        json=[{"time_slot_id": first_slot.id, "kind": "unavailable"}],
    )
    assert response.status_code == 200
    assert client.get(f"/api/teachers/{teacher_id}/availability").json() == [
        {"time_slot_id": first_slot.id, "kind": "unavailable"}
    ]

    plan_id = client.post("/api/plans/generate", json={}).json()["id"]

    [scheduled] = client.get(f"/api/plans/{plan_id}").json()["scheduled"]
    assert scheduled["time_slot_id"] == second_slot.id


def test_availability_validation(client: TestClient, db: Session) -> None:
    data = _seed(db)
    teacher_id, slot_id = data["teacher"].id, data["slots"][0].id
    url = f"/api/teachers/{teacher_id}/availability"

    assert client.get("/api/teachers/9999/availability").status_code == 404
    unknown = client.put(url, json=[{"time_slot_id": 9999, "kind": "undesired"}])
    assert unknown.status_code == 422
    assert "9999" in unknown.json()["detail"]
    duplicate = [{"time_slot_id": slot_id, "kind": "undesired"}] * 2
    assert client.put(url, json=duplicate).status_code == 422
    assert client.put(url, json=[{"time_slot_id": slot_id, "kind": "maybe"}]).status_code == 422
    assert client.put(url, json=[]).json() == []


def test_generate_requires_time_grid_and_assignments(client: TestClient) -> None:
    response = client.post("/api/plans/generate")

    assert response.status_code == 422
    assert "siatkę godzin" in response.json()["detail"]
    assert "dane wejściowe" in response.json()["detail"]


@pytest.mark.parametrize("limit", [4, 601])
def test_time_limit_must_be_within_ten_minutes(client: TestClient, db: Session, limit: int) -> None:
    _seed(db)

    response = client.post("/api/plans/generate", json={"time_limit_seconds": limit})

    assert response.status_code == 422


def test_only_one_generation_at_a_time(client: TestClient, db: Session) -> None:
    _seed(db)
    db.add(PlanVersion(name="Trwa", status=PlanStatus.RUNNING, time_limit_seconds=60))
    db.commit()

    response = client.post("/api/plans/generate")

    assert response.status_code == 409
    assert "Trwa" in response.json()["detail"]


def test_solver_failure_marks_plan_as_failed(client: TestClient, db: Session, monkeypatch) -> None:
    _seed(db)

    def broken(_problem):
        raise SolverProcessError("Solver nie zakończył pracy w limicie czasu i został przerwany.")

    monkeypatch.setattr(plan_generation, "solve_in_subprocess", broken)
    plan_id = client.post("/api/plans/generate").json()["id"]

    plan = client.get(f"/api/plans/{plan_id}").json()
    assert plan["status"] == "failed"
    assert "przerwany" in plan["message"]
    assert plan["finished_at"] is not None


def test_plan_violating_hard_constraints_is_never_saved(
    client: TestClient, db: Session, monkeypatch
) -> None:
    data = _seed(db)
    slot_id = data["slots"][0].id

    def cheating(problem):
        room_id = problem.rooms[0].id
        return solver_model.Solution(
            status="OPTIMAL",
            placements=[
                solver_model.Placement(a.id, slot_id, room_id) for a in problem.assignments
            ],
        )

    monkeypatch.setattr(plan_generation, "solve_in_subprocess", cheating)
    plan_id = client.post("/api/plans/generate").json()["id"]

    plan = client.get(f"/api/plans/{plan_id}").json()
    assert plan["status"] == "failed"
    assert "narusza ograniczenia twarde" in plan["message"]
    assert db.scalar(select(func.count()).select_from(PlanEntry)) == 0


def test_list_and_delete_plans(client: TestClient, db: Session) -> None:
    _seed(db)
    first = client.post("/api/plans/generate").json()["id"]
    second = client.post("/api/plans/generate").json()["id"]

    assert [p["id"] for p in client.get("/api/plans").json()] == [second, first]
    assert client.delete(f"/api/plans/{first}").status_code == 204
    assert client.get(f"/api/plans/{first}").status_code == 404
    assert client.delete(f"/api/plans/{first}").status_code == 404
    db.expire_all()
    assert (
        db.scalar(select(func.count()).select_from(PlanEntry).where(PlanEntry.plan_id == first))
        == 0
    )


def test_running_plan_cannot_be_deleted(client: TestClient, db: Session) -> None:
    plan = PlanVersion(name="Trwa", status=PlanStatus.RUNNING, time_limit_seconds=60)
    db.add(plan)
    db.commit()

    assert client.delete(f"/api/plans/{plan.id}").status_code == 409


def test_interrupted_generations_are_failed_on_startup(db: Session) -> None:
    plan = PlanVersion(name="Przerwany", status=PlanStatus.RUNNING, time_limit_seconds=60)
    db.add(plan)
    db.commit()

    plan_generation.fail_interrupted_generations(db)

    db.refresh(plan)
    assert plan.status is PlanStatus.FAILED
    assert "ponownie" in plan.message


def test_generation_end_to_end_in_separate_process(
    client: TestClient, db: Session, monkeypatch
) -> None:
    from app.solver.runner import solve_in_subprocess

    monkeypatch.setattr(plan_generation, "solve_in_subprocess", solve_in_subprocess)
    _seed(db)

    plan_id = client.post("/api/plans/generate", json={"time_limit_seconds": 10}).json()["id"]

    plan = client.get(f"/api/plans/{plan_id}").json()
    assert plan["status"] == "completed", plan["message"]
    assert plan["scheduled_count"] == 1


def test_replacing_time_grid_cascades_to_plans_and_availability(
    client: TestClient, db: Session
) -> None:
    data = _seed(db)
    teacher_id, slot_id = data["teacher"].id, data["slots"][0].id
    client.put(
        f"/api/teachers/{teacher_id}/availability",
        json=[{"time_slot_id": slot_id, "kind": "undesired"}],
    )
    plan_id = client.post("/api/plans/generate").json()["id"]

    response = client.put(
        "/api/time-slots", json=[{"day_of_week": 1, "start_time": "08:00", "end_time": "09:30"}]
    )

    assert response.status_code == 200
    assert client.get(f"/api/teachers/{teacher_id}/availability").json() == []
    assert client.get(f"/api/plans/{plan_id}").json()["scheduled"] == []

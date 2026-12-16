"""Testy wersji planu: zapis z opisem, niemodyfikowalność, przywracanie (FR-15, NFR-05)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import PlanEntry, PlanKind, PlanVersion
from app.services import plan_generation
from app.solver import model as solver_model


def _save(client: TestClient, plan_id: int, description: str = "Wersja testowa") -> dict:
    response = client.post(f"/api/plans/{plan_id}/versions", json={"description": description})
    assert response.status_code == 201, response.text
    return response.json()


def _move(client: TestClient, plan: dict, entry: str, slot: str, room: str, plan_id=None):
    return client.put(
        f"/api/plans/{plan_id or plan['plan']}/entries/{plan[entry]}",
        json={"time_slot_id": plan[slot], "room_id": plan[room]},
    )


def _placements(client: TestClient, plan_id: int) -> dict[int, tuple]:
    """assignment_id → (blok, sala) – id jednostek różnią się między wersjami, przypisania nie."""
    board = client.get(f"/api/plans/{plan_id}/board").json()
    return {e["assignment_id"]: (e["time_slot_id"], e["room_id"]) for e in board["entries"]}


def test_save_version_with_description_and_timestamp(client, plan) -> None:
    version = _save(client, plan["plan"], "  Przeniesienie ASD na poniedziałek 10:00  ")

    assert version["version_number"] == 1
    assert version["description"] == "Przeniesienie ASD na poniedziałek 10:00"
    assert version["source_plan_id"] == plan["plan"]
    assert version["created_at"]
    assert (version["scheduled_count"], version["unscheduled_count"]) == (3, 1)
    assert _placements(client, version["id"]) == _placements(client, plan["plan"])

    second = _save(client, plan["plan"], "Druga")
    listed = client.get(f"/api/plans/{plan['plan']}/versions").json()
    assert [v["version_number"] for v in listed] == [2, 1]
    assert listed[0]["id"] == second["id"]


def test_blank_description_is_rejected(client, plan) -> None:
    response = client.post(f"/api/plans/{plan['plan']}/versions", json={"description": "   "})
    assert response.status_code == 422


def test_unsaved_changes_flag(client, plan) -> None:
    board = lambda: client.get(f"/api/plans/{plan['plan']}/board").json()["plan"]  # noqa: E731
    assert board()["has_unsaved_changes"] is False

    assert _move(client, plan, "e1", "mon10", "a113").status_code == 200
    assert board()["has_unsaved_changes"] is True

    _save(client, plan["plan"])
    assert board()["has_unsaved_changes"] is False


def test_saved_version_is_read_only_through_api(client, plan) -> None:
    version = _save(client, plan["plan"])
    board = client.get(f"/api/plans/{version['id']}/board").json()
    assert board["plan"]["kind"] == "snapshot"
    entry_id = next(e["id"] for e in board["entries"] if e["time_slot_id"] == plan["mon8"])

    moved = client.put(
        f"/api/plans/{version['id']}/entries/{entry_id}",
        json={"time_slot_id": plan["mon10"], "room_id": plan["a113"]},
    )
    assert moved.status_code == 409
    assert "tylko do odczytu" in moved.json()["detail"]
    assert (
        client.post(f"/api/plans/{version['id']}/versions", json={"description": "x"}).status_code
        == 409
    )
    assert client.delete(f"/api/plans/{version['id']}").status_code == 409


def test_saved_version_is_immutable_in_database(client, db: Session, plan) -> None:
    """NFR-05: triggery blokują zmianę zapisanej wersji także z pominięciem aplikacji."""
    version = _save(client, plan["plan"])
    entry = db.query(PlanEntry).filter(PlanEntry.plan_id == version["id"]).first()

    statements = [
        (
            "UPDATE plan_entries SET room_id = :room WHERE id = :id",
            {"room": plan["a113"], "id": entry.id},
        ),
        ("UPDATE plan_versions SET description = 'zmiana' WHERE id = :id", {"id": version["id"]}),
        (
            "INSERT INTO plan_entries (plan_id, assignment_id, reason) VALUES (:plan, :a, '')",
            {"plan": version["id"], "a": entry.assignment_id},
        ),
    ]
    for sql, params in statements:
        with pytest.raises(DBAPIError, match="niemodyfikowalna"):
            db.execute(text(sql), params)
        db.rollback()

    # Plan roboczy nadal można zmieniać.
    db.execute(
        text("UPDATE plan_versions SET description = 'ok' WHERE id = :id"), {"id": plan["plan"]}
    )
    db.commit()


def test_restore_version_replaces_working_plan(client, plan) -> None:
    v1 = _save(client, plan["plan"], "Stan wyjściowy")
    original = _placements(client, plan["plan"])

    assert _move(client, plan, "e1", "mon10", "a113").status_code == 200
    assert _move(client, plan, "e4", "tue8", "a113").status_code == 200  # nieprzydzielone → plan
    changed = _placements(client, plan["plan"])
    assert changed != original

    restored = client.post(f"/api/plans/{plan['plan']}/versions/{v1['id']}/restore")

    assert restored.status_code == 200
    assert restored.json()["has_unsaved_changes"] is False
    assert (restored.json()["scheduled_count"], restored.json()["unscheduled_count"]) == (3, 1)
    assert _placements(client, plan["plan"]) == original
    # Sama wersja się nie zmieniła, a plan roboczy dalej jest edytowalny.
    assert _placements(client, v1["id"]) == original
    board = client.get(f"/api/plans/{plan['plan']}/board").json()
    entry_id = next(e["id"] for e in board["entries"] if e["time_slot_id"] == plan["mon8"])
    moved = client.put(
        f"/api/plans/{plan['plan']}/entries/{entry_id}",
        json={"time_slot_id": plan["mon10"], "room_id": plan["a113"]},
    )
    assert moved.status_code == 200


def test_restore_errors(client, plan) -> None:
    v1 = _save(client, plan["plan"])
    base = f"/api/plans/{plan['plan']}/versions"

    assert client.post(f"{base}/999999/restore").status_code == 404
    assert client.post(f"/api/plans/999999/versions/{v1['id']}/restore").status_code == 404
    assert client.post(f"/api/plans/{v1['id']}/versions/{v1['id']}/restore").status_code == 409


def test_plan_list_shows_only_working_plans_and_delete_removes_history(
    client, db: Session, plan
) -> None:
    version = _save(client, plan["plan"])

    assert [p["id"] for p in client.get("/api/plans").json()] == [plan["plan"]]
    assert client.delete(f"/api/plans/{plan['plan']}").status_code == 204
    assert db.get(PlanVersion, version["id"]) is None


def test_generation_saves_version_one(client, db: Session, plan, monkeypatch) -> None:
    monkeypatch.setattr(plan_generation, "solve_in_subprocess", solver_model.solve)
    monkeypatch.setattr(plan_generation.get_settings(), "solver_workers", 2)

    response = client.post("/api/plans/generate", json={"time_limit_seconds": 10})
    plan_id = response.json()["id"]

    versions = client.get(f"/api/plans/{plan_id}/versions").json()
    assert [v["version_number"] for v in versions] == [1]
    assert versions[0]["description"] == "Propozycja wygenerowana przez solver."
    snapshot = db.get(PlanVersion, versions[0]["id"])
    assert snapshot.kind is PlanKind.SNAPSHOT and snapshot.sealed
    assert _placements(client, versions[0]["id"]) == _placements(client, plan_id)

"""Testy ręcznej edycji planu: siatka, sprawdzanie kolizji, wolne sale (FR-12, FR-13, FR-14)."""

from datetime import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    AvailabilityKind,
    ClassType,
    Course,
    PlanEntry,
    PlanStatus,
    PlanVersion,
    Room,
    RoomType,
    StudentGroup,
    Teacher,
    TeacherAvailability,
    TimeSlot,
)


def _assignment(course, teacher, groups, class_type, room_type) -> Assignment:
    return Assignment(
        course=course,
        teacher=teacher,
        groups=groups,
        class_type=class_type,
        required_room_type=room_type,
        units_per_week=1,
    )


@pytest.fixture
def plan(db: Session) -> dict[str, int]:
    """Gotowy plan bez kolizji:

    e1  ASD ćwiczenia  Nowak      INF-2A  pon 08:00  A1.12
    e2  BD  ćwiczenia  Zieliński  INF-2B  pon 10:00  A1.12
    e3  SO  lab        Zieliński  INF-2A  wt  08:00  L2.03
    e4  WDI ćwiczenia  Nowak      INF-2B  – nieprzydzielone –
    """
    mon8 = TimeSlot(day_of_week=0, start_time=time(8), end_time=time(9, 30))
    mon10 = TimeSlot(day_of_week=0, start_time=time(10), end_time=time(11, 30))
    mon9 = TimeSlot(day_of_week=0, start_time=time(9), end_time=time(10, 30))  # nachodzi na oba
    tue8 = TimeSlot(day_of_week=1, start_time=time(8), end_time=time(9, 30))
    a112 = Room(code="A1.12", capacity=30, room_type=RoomType.CLASSROOM)
    a113 = Room(code="A1.13", capacity=32, room_type=RoomType.CLASSROOM)
    a201 = Room(code="A2.01", capacity=20, room_type=RoomType.CLASSROOM)
    l203 = Room(code="L2.03", capacity=30, room_type=RoomType.LAB)
    inf2a = StudentGroup(code="INF-2A", name="Inf 2A", size=28)
    inf2b = StudentGroup(code="INF-2B", name="Inf 2B", size=25)
    nowak = Teacher(title="dr", first_name="Anna", last_name="Nowak")
    zielinski = Teacher(title="dr", first_name="Piotr", last_name="Zieliński")
    asd = _assignment(
        Course(code="ASD", name="Algorytmy"),
        nowak,
        [inf2a],
        ClassType.EXERCISES,
        RoomType.CLASSROOM,
    )
    bd = _assignment(
        Course(code="BD", name="Bazy danych"),
        zielinski,
        [inf2b],
        ClassType.EXERCISES,
        RoomType.CLASSROOM,
    )
    so = _assignment(
        Course(code="SO", name="Systemy operacyjne"),
        zielinski,
        [inf2a],
        ClassType.LAB,
        RoomType.LAB,
    )
    wdi = _assignment(
        Course(code="WDI", name="Wstęp do informatyki"),
        nowak,
        [inf2b],
        ClassType.EXERCISES,
        RoomType.CLASSROOM,
    )
    version = PlanVersion(
        name="Test",
        status=PlanStatus.COMPLETED,
        time_limit_seconds=10,
        scheduled_count=3,
        unscheduled_count=1,
    )
    db.add_all([mon8, mon10, mon9, tue8, a112, a113, a201, l203, asd, bd, so, wdi, version])
    db.flush()
    entries = {
        "e1": PlanEntry(plan=version, assignment_id=asd.id, time_slot_id=mon8.id, room_id=a112.id),
        "e2": PlanEntry(plan=version, assignment_id=bd.id, time_slot_id=mon10.id, room_id=a112.id),
        "e3": PlanEntry(plan=version, assignment_id=so.id, time_slot_id=tue8.id, room_id=l203.id),
        "e4": PlanEntry(plan=version, assignment_id=wdi.id, reason="Brak wolnej sali."),
    }
    db.add_all(entries.values())
    db.commit()
    ids = {name: obj.id for name, obj in entries.items()}
    ids.update(
        plan=version.id,
        mon8=mon8.id,
        mon10=mon10.id,
        mon9=mon9.id,
        tue8=tue8.id,
        a112=a112.id,
        a113=a113.id,
        a201=a201.id,
        l203=l203.id,
        nowak=nowak.id,
    )
    return ids


def _check(client: TestClient, ids: dict[str, int], entry: str, slot: str, room: str) -> dict:
    response = client.post(
        f"/api/plans/{ids['plan']}/entries/{ids[entry]}/check",
        json={"time_slot_id": ids[slot], "room_id": ids[room]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _kinds(result: dict) -> list[str]:
    return sorted(conflict["kind"] for conflict in result["conflicts"])


def test_board_contains_dictionaries_and_all_entries(client: TestClient, plan) -> None:
    board = client.get(f"/api/plans/{plan['plan']}/board").json()

    assert board["plan"]["id"] == plan["plan"]
    assert len(board["time_slots"]) == 4
    assert [room["code"] for room in board["rooms"]] == ["A1.12", "A1.13", "A2.01", "L2.03"]
    assert [group["code"] for group in board["groups"]] == ["INF-2A", "INF-2B"]
    assert {t["name"] for t in board["teachers"]} == {"dr Anna Nowak", "dr Piotr Zieliński"}
    entries = {e["id"]: e for e in board["entries"]}
    assert entries[plan["e1"]]["room_id"] == plan["a112"]
    assert entries[plan["e1"]]["group_codes"] == ["INF-2A"]
    assert entries[plan["e4"]]["time_slot_id"] is None
    assert entries[plan["e4"]]["reason"] == "Brak wolnej sali."


def test_free_target_passes_and_lists_free_rooms(client, plan) -> None:
    result = _check(client, plan, "e1", "mon10", "a113")

    assert result["ok"] is True
    assert result["conflicts"] == []
    # A1.12 zajęta przez e2, A2.01 za mała (20 < 28), L2.03 to pracownia.
    assert [room["code"] for room in result["free_rooms"]] == ["A1.13"]
    assert result["elapsed_ms"] < 1000


def test_free_rooms_are_sorted_smallest_first(client, plan) -> None:
    result = _check(client, plan, "e4", "tue8", "a113")  # INF-2B (25 os.) we wtorek

    assert result["ok"] is True
    # A2.01 (20 miejsc) za mała; A1.12 (30) przed A1.13 (32).
    assert [room["code"] for room in result["free_rooms"]] == ["A1.12", "A1.13"]


def test_room_occupied_is_reported_and_room_left_out_of_free_rooms(client, plan) -> None:
    result = _check(client, plan, "e1", "mon10", "a112")

    assert result["ok"] is False
    assert _kinds(result) == ["room_occupied"]
    assert result["conflicts"][0]["entry_ids"] == [plan["e2"]]
    assert "Sala A1.12 jest zajęta: Bazy danych" in result["conflicts"][0]["message"]
    assert [room["code"] for room in result["free_rooms"]] == ["A1.13"]


def test_group_busy(client, plan) -> None:
    result = _check(client, plan, "e1", "tue8", "a113")  # INF-2A ma wtedy SO (e3)

    assert _kinds(result) == ["group_busy"]
    assert result["conflicts"][0]["entry_ids"] == [plan["e3"]]
    assert "Grupa INF-2A ma w tym terminie: Systemy operacyjne" in result["conflicts"][0]["message"]


def test_teacher_busy(client, plan) -> None:
    result = _check(client, plan, "e2", "tue8", "a113")  # Zieliński prowadzi wtedy SO (e3)

    assert _kinds(result) == ["teacher_busy"]
    assert "dr Piotr Zieliński prowadzi w tym terminie" in result["conflicts"][0]["message"]


def test_overlapping_block_counts_as_collision(client, plan) -> None:
    # Pon 09:00–10:30 nachodzi na pon 08:00 (e1) i pon 10:00 (e2), oba w A1.12.
    result = _check(client, plan, "e4", "mon9", "a112")

    assert result["ok"] is False
    entry_ids = sorted(i for c in result["conflicts"] for i in c["entry_ids"])
    assert plan["e1"] in entry_ids and plan["e2"] in entry_ids
    assert "teacher_busy" in _kinds(result)  # Nowak prowadzi e1
    assert "group_busy" in _kinds(result)  # INF-2B ma e2


def test_room_type_and_capacity(client, plan) -> None:
    assert _kinds(_check(client, plan, "e1", "tue8", "l203")) == [
        "group_busy",
        "room_occupied",
        "room_type",
    ]
    assert _kinds(_check(client, plan, "e1", "mon10", "a201")) == ["room_capacity"]


def test_teacher_unavailable_is_hard_and_undesired_is_warning(client, db, plan) -> None:
    db.add(
        TeacherAvailability(
            teacher_id=plan["nowak"], time_slot_id=plan["mon10"], kind=AvailabilityKind.UNAVAILABLE
        )
    )
    db.add(
        TeacherAvailability(
            teacher_id=plan["nowak"], time_slot_id=plan["tue8"], kind=AvailabilityKind.UNDESIRED
        )
    )
    db.commit()

    assert _kinds(_check(client, plan, "e1", "mon10", "a113")) == ["teacher_unavailable"]
    soft = _check(client, plan, "e1", "tue8", "a113")
    assert soft["warnings"] and "woli nie prowadzić" in soft["warnings"][0]


def test_move_without_conflicts_is_saved(client, plan) -> None:
    response = client.put(
        f"/api/plans/{plan['plan']}/entries/{plan['e1']}",
        json={"time_slot_id": plan["mon10"], "room_id": plan["a113"]},
    )

    assert response.status_code == 200
    assert (response.json()["time_slot_id"], response.json()["room_id"]) == (
        plan["mon10"],
        plan["a113"],
    )
    board = client.get(f"/api/plans/{plan['plan']}/board").json()
    moved = next(e for e in board["entries"] if e["id"] == plan["e1"])
    assert (moved["time_slot_id"], moved["room_id"]) == (plan["mon10"], plan["a113"])


def test_move_with_conflict_is_rejected_and_plan_unchanged(client, plan) -> None:
    response = client.put(
        f"/api/plans/{plan['plan']}/entries/{plan['e1']}",
        json={"time_slot_id": plan["mon10"], "room_id": plan["a112"]},
    )

    assert response.status_code == 409
    assert [c["kind"] for c in response.json()["conflicts"]] == ["room_occupied"]
    board = client.get(f"/api/plans/{plan['plan']}/board").json()
    unchanged = next(e for e in board["entries"] if e["id"] == plan["e1"])
    assert (unchanged["time_slot_id"], unchanged["room_id"]) == (plan["mon8"], plan["a112"])


def test_placing_unscheduled_class_updates_counts(client, plan) -> None:
    response = client.put(
        f"/api/plans/{plan['plan']}/entries/{plan['e4']}",
        json={"time_slot_id": plan["tue8"], "room_id": plan["a113"]},
    )

    assert response.status_code == 200
    assert response.json()["reason"] == ""
    summary = client.get(f"/api/plans/{plan['plan']}/board").json()["plan"]
    assert (summary["scheduled_count"], summary["unscheduled_count"]) == (4, 0)


def test_errors(client, db, plan) -> None:
    base = f"/api/plans/{plan['plan']}/entries"
    body = {"time_slot_id": plan["mon10"], "room_id": plan["a113"]}

    assert client.post(f"{base}/999999/check", json=body).status_code == 404
    assert client.get("/api/plans/999999/board").status_code == 404
    bad_slot = {"time_slot_id": 999999, "room_id": plan["a113"]}
    assert client.post(f"{base}/{plan['e1']}/check", json=bad_slot).status_code == 422
    bad_room = {"time_slot_id": plan["mon10"], "room_id": 999999}
    assert client.put(f"{base}/{plan['e1']}", json=bad_room).status_code == 422

    version = db.get(PlanVersion, plan["plan"])
    version.status = PlanStatus.RUNNING
    db.commit()
    assert client.put(f"{base}/{plan['e1']}", json=body).status_code == 409


def test_check_is_fast_for_reference_sized_plan(client, db) -> None:
    """NFR-02: sprawdzenie kolizji < 1 s dla planu wielkości zbioru referencyjnego (600 zajęć)."""
    slots = [
        TimeSlot(day_of_week=day, start_time=time(8 + 2 * i), end_time=time(9 + 2 * i, 30))
        for day in range(5)
        for i in range(6)
    ]
    rooms = [Room(code=f"R{i:02d}", capacity=40, room_type=RoomType.CLASSROOM) for i in range(30)]
    groups = [StudentGroup(code=f"G{i:02d}", name=f"Grupa {i}", size=25) for i in range(50)]
    teachers = [Teacher(first_name="T", last_name=f"Prowadzący {i}") for i in range(100)]
    course = Course(code="C", name="Kurs")
    version = PlanVersion(name="Duży", status=PlanStatus.COMPLETED, time_limit_seconds=10)
    db.add_all([*slots, *rooms, *groups, *teachers, course, version])
    db.flush()
    entries = []
    for i in range(600):
        assignment = _assignment(
            course, teachers[i % 100], [groups[i % 50]], ClassType.EXERCISES, RoomType.CLASSROOM
        )
        db.add(assignment)
        db.flush()
        entries.append(
            PlanEntry(
                plan_id=version.id,
                assignment_id=assignment.id,
                time_slot_id=slots[i % 30].id,
                room_id=rooms[(i // 30) % 30].id,
            )
        )
    db.add_all(entries)
    db.commit()

    response = client.post(
        f"/api/plans/{version.id}/entries/{entries[0].id}/check",
        json={"time_slot_id": slots[1].id, "room_id": rooms[0].id},
    )

    assert response.status_code == 200
    assert response.json()["elapsed_ms"] < 1000

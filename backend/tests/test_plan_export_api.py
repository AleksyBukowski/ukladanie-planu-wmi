"""Testy eksportu planu do CSV i XLSX oraz blokady przy kolizjach twardych (FR-17)."""

import csv
import io
from datetime import time

import pytest
from openpyxl import load_workbook

from app.models import (
    Assignment,
    AvailabilityKind,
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
    WeekType,
)
from app.services.plan_export import PLAN_COLUMNS
from app.services.tabular import parse_table


def _export(client, plan_id: int, file_format: str):
    return client.get(f"/api/plans/{plan_id}/export", params={"format": file_format})


def _check(client, plan_id: int) -> dict:
    response = client.get(f"/api/plans/{plan_id}/export/check")
    assert response.status_code == 200, response.text
    return response.json()


def _assert_blocked(client, plan_id: int, *kinds: str) -> list[dict]:
    check = _check(client, plan_id)
    assert check["ok"] is False
    assert sorted(c["kind"] for c in check["conflicts"]) == sorted(kinds)
    for file_format in ("csv", "xlsx"):
        response = _export(client, plan_id, file_format)
        assert response.status_code == 409
        assert "zablokowany" in response.json()["detail"]
        assert response.json()["conflicts"] == check["conflicts"]
    return check["conflicts"]


# --- Pliki ---------------------------------------------------------------------------------------


def test_csv_export(client, plan) -> None:
    response = _export(client, plan["plan"], "csv")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="plan-test.csv"'
    assert response.content.startswith(b"\xef\xbb\xbf")  # BOM – polskie znaki w Excelu
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
    assert tuple(rows[0]) == PLAN_COLUMNS
    assert [row[:8] for row in rows[1:]] == [
        ["poniedziałek", "08:00", "09:30", "all", "A1.12", "ASD", "Algorytmy", "exercises"],
        ["poniedziałek", "10:00", "11:30", "all", "A1.12", "BD", "Bazy danych", "exercises"],
        ["wtorek", "08:00", "09:30", "all", "L2.03", "SO", "Systemy operacyjne", "lab"],
    ]
    assert rows[2][8:] == ["INF-2B", "", "dr", "Piotr", "Zieliński"]


def test_xlsx_export(client, plan) -> None:
    response = _export(client, plan["plan"], "xlsx")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="plan-test.xlsx"'
    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.sheetnames == ["Plan", "Nieprzydzielone"]
    rows = list(workbook["Plan"].iter_rows(values_only=True))
    assert rows[0] == PLAN_COLUMNS
    assert len(rows) == 4
    assert rows[1][:6] == ("poniedziałek", time(8), time(9, 30), "all", "A1.12", "ASD")
    unscheduled = list(workbook["Nieprzydzielone"].iter_rows(values_only=True))
    assert len(unscheduled) == 2
    assert (unscheduled[1][0], unscheduled[1][-1]) == ("WDI", "Brak wolnej sali.")


@pytest.mark.parametrize("file_format", ["csv", "xlsx"])
def test_exported_file_is_readable_by_import_parser(client, plan, file_format) -> None:
    content = _export(client, plan["plan"], file_format).content
    table = parse_table(content, f"plan.{file_format}", PLAN_COLUMNS)
    assert [row.values["course_code"] for row in table.rows] == ["ASD", "BD", "SO"]


def test_joint_class_lists_all_groups(client, db, plan) -> None:
    assignment = db.query(Assignment).join(Course).filter(Course.code == "SO").one()
    assignment.groups = db.query(StudentGroup).all()
    db.query(Room).filter(Room.code == "L2.03").one().capacity = 60
    db.commit()

    assert "INF-2A|INF-2B" in _export(client, plan["plan"], "csv").content.decode("utf-8-sig")


def test_text_is_not_exported_as_formula(client, db, plan) -> None:
    db.query(Course).filter(Course.code == "ASD").one().name = "=1+1"
    db.commit()

    assert ";'=1+1;" in _export(client, plan["plan"], "csv").content.decode("utf-8-sig")
    content = _export(client, plan["plan"], "xlsx").content
    cell = load_workbook(io.BytesIO(content))["Plan"]["G2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")


def test_saved_version_can_be_exported(client, plan) -> None:
    version = client.post(
        f"/api/plans/{plan['plan']}/versions", json={"description": "Zatwierdzony"}
    ).json()

    response = _export(client, version["id"], "csv")

    assert response.status_code == 200
    assert 'filename="plan-test-v1.csv"' in response.headers["content-disposition"]
    assert response.content == _export(client, plan["plan"], "csv").content


# --- Blokada przy kolizjach twardych -------------------------------------------------------------


def test_check_passes_and_warns_about_unscheduled(client, plan) -> None:
    check = _check(client, plan["plan"])
    assert (check["ok"], check["conflicts"], check["scheduled_count"]) == (True, [], 3)
    assert len(check["warnings"]) == 1
    assert "bez terminu" in check["warnings"][0]


def test_check_warns_about_classes_removed_with_input_data(client, db, plan) -> None:
    db.delete(db.get(TimeSlot, plan["tue8"]))
    db.commit()

    check = _check(client, plan["plan"])
    assert (check["ok"], check["scheduled_count"]) == (True, 2)
    assert any("zniknęły" in warning for warning in check["warnings"])


def test_room_too_small_blocks_export(client, db, plan) -> None:
    db.get(Room, plan["l203"]).capacity = 10
    db.commit()
    conflicts = _assert_blocked(client, plan["plan"], "room_capacity")
    assert conflicts[0]["entry_ids"] == [plan["e3"]]
    assert "Systemy operacyjne" in conflicts[0]["message"]


def test_wrong_room_type_blocks_export(client, db, plan) -> None:
    db.get(Room, plan["l203"]).room_type = RoomType.CLASSROOM
    db.commit()
    _assert_blocked(client, plan["plan"], "room_type")


def test_unavailable_teacher_blocks_export(client, db, plan) -> None:
    availability = TeacherAvailability(
        teacher_id=plan["nowak"], time_slot_id=plan["mon8"], kind=AvailabilityKind.UNDESIRED
    )
    db.add(availability)
    db.commit()
    assert _check(client, plan["plan"])["ok"] is True  # ograniczenie miękkie nie blokuje

    availability.kind = AvailabilityKind.UNAVAILABLE
    db.commit()
    _assert_blocked(client, plan["plan"], "teacher_unavailable")


def test_overlapping_slots_block_export_and_pair_is_reported_once(client, db, plan) -> None:
    """Inny blok, ale nachodzące godziny: sala A1.12 zajęta dwa razy."""
    db.get(PlanEntry, plan["e2"]).time_slot_id = plan["mon9"]
    db.commit()
    conflicts = _assert_blocked(client, plan["plan"], "room_occupied")
    assert sorted(conflicts[0]["entry_ids"]) == sorted([plan["e1"], plan["e2"]])


def test_busy_teacher_blocks_export(client, db, plan) -> None:
    entry = db.get(PlanEntry, plan["e2"])
    entry.room_id = plan["a113"]
    nowak = db.get(Teacher, plan["nowak"])
    db.get(Assignment, entry.assignment_id).teacher = nowak
    entry.time_slot_id = plan["mon8"]
    db.commit()
    _assert_blocked(client, plan["plan"], "teacher_busy")


def test_busy_group_blocks_export(client, db, plan) -> None:
    db.get(PlanEntry, plan["e3"]).time_slot_id = plan["mon8"]
    db.commit()
    _assert_blocked(client, plan["plan"], "group_busy")


def test_same_class_twice_in_one_slot_blocks_export(client, db, plan) -> None:
    entry = db.get(PlanEntry, plan["e1"])
    db.add(
        PlanEntry(
            plan_id=entry.plan_id,
            assignment_id=entry.assignment_id,
            time_slot_id=entry.time_slot_id,
            room_id=plan["a113"],
        )
    )
    db.commit()
    _assert_blocked(client, plan["plan"], "same_class")


def test_odd_and_even_weeks_do_not_collide(client, db, plan) -> None:
    db.get(TimeSlot, plan["mon8"]).week_type = WeekType.ODD
    db.get(TimeSlot, plan["mon9"]).week_type = WeekType.EVEN
    db.get(PlanEntry, plan["e2"]).time_slot_id = plan["mon9"]
    db.commit()
    assert _check(client, plan["plan"])["ok"] is True


def test_saved_version_is_blocked_after_input_data_change(client, db, plan) -> None:
    version = client.post(f"/api/plans/{plan['plan']}/versions", json={"description": "v"}).json()
    db.get(Room, plan["l203"]).capacity = 10
    db.commit()
    _assert_blocked(client, version["id"], "room_capacity")


# --- Błędy ---------------------------------------------------------------------------------------


def test_export_errors(client, db, plan) -> None:
    assert _export(client, 999999, "csv").status_code == 404
    assert client.get("/api/plans/999999/export/check").status_code == 404
    assert _export(client, plan["plan"], "pdf").status_code == 422

    running = PlanVersion(name="W toku", status=PlanStatus.RUNNING, time_limit_seconds=10)
    db.add(running)
    db.commit()
    assert _export(client, running.id, "csv").status_code == 409
    assert client.get(f"/api/plans/{running.id}/export/check").status_code == 409

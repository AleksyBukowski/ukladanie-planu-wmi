"""Testy modelu CP-SAT – każde ograniczenie twarde i miękkie osobno (NFR-07)."""

import csv
from pathlib import Path

import pytest

from app.solver.model import (
    REASON_CONFLICTS,
    REASON_TEACHER,
    AssignmentData,
    Placement,
    Problem,
    RoomData,
    Slot,
    conflict_cliques,
    find_violations,
    solve,
)
from app.solver.runner import SolverProcessError, solve_in_subprocess

REPO_ROOT = Path(__file__).resolve().parents[2]


def _slots(day_count: int = 1, per_day: int = 1) -> tuple[Slot, ...]:
    return tuple(
        Slot(id=day * 10 + k, day_of_week=day, start_minute=480 + 100 * k, end_minute=570 + 100 * k)
        for day in range(day_count)
        for k in range(per_day)
    )


def _assignment(
    id: int,
    teacher: int = 1,
    groups: tuple[int, ...] = (1,),
    size: int = 20,
    room_type: str = "classroom",
    units: int = 1,
) -> AssignmentData:
    return AssignmentData(id, teacher, groups, size, room_type, units)


def _solve(**kwargs) -> tuple[Problem, object]:
    kwargs.setdefault("slots", _slots())
    kwargs.setdefault("rooms", (RoomData(1, 30, "classroom"),))
    problem = Problem(time_limit_seconds=10, workers=2, **kwargs)
    solution = solve(problem)
    assert solution.has_solution
    assert find_violations(problem, solution.placements) == []
    return problem, solution


def _unplaced_units(solution) -> int:
    return sum(item.units for item in solution.unplaced)


def test_room_collision_leaves_one_class_unscheduled() -> None:
    _, solution = _solve(
        assignments=(_assignment(1, teacher=1, groups=(1,)), _assignment(2, teacher=2, groups=(2,)))
    )

    assert len(solution.placements) == 1
    [unplaced] = solution.unplaced
    assert unplaced.reason == REASON_CONFLICTS


def test_classes_spread_over_slots_when_possible() -> None:
    _, solution = _solve(
        slots=_slots(per_day=2),
        assignments=(
            _assignment(1, teacher=1, groups=(1,)),
            _assignment(2, teacher=2, groups=(2,)),
        ),
    )

    assert len(solution.placements) == 2
    assert {p.slot_id for p in solution.placements} == {0, 1}


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"teacher": 1, "groups": (1,)}, {"teacher": 1, "groups": (2,)}),  # ten sam prowadzący
        ({"teacher": 1, "groups": (1,)}, {"teacher": 2, "groups": (1,)}),  # ta sama grupa
        ({"teacher": 1, "groups": (1, 2)}, {"teacher": 2, "groups": (2,)}),  # zajęcia łączone
    ],
)
def test_teacher_and_group_cannot_be_in_two_places(first: dict, second: dict) -> None:
    _, solution = _solve(
        rooms=(RoomData(1, 60, "classroom"), RoomData(2, 60, "classroom")),
        assignments=(_assignment(1, **first), _assignment(2, **second)),
    )

    assert len(solution.placements) == 1
    assert _unplaced_units(solution) == 1


def test_room_capacity_and_type_are_respected() -> None:
    _, solution = _solve(
        rooms=(RoomData(1, 30, "classroom"), RoomData(2, 100, "lab")),
        assignments=(_assignment(1, size=40, room_type="classroom"),),
    )

    assert solution.placements == []
    [unplaced] = solution.unplaced
    assert unplaced.reason == "Brak sali typu classroom mieszczącej 40 osób."


def test_combined_classes_need_room_for_sum_of_groups() -> None:
    _, solution = _solve(
        rooms=(RoomData(1, 50, "lecture_hall"), RoomData(2, 70, "lecture_hall")),
        assignments=(_assignment(1, groups=(1, 2), size=60, room_type="lecture_hall"),),
    )

    assert solution.placements == [Placement(assignment_id=1, slot_id=0, room_id=2)]


def test_rooms_are_assigned_from_largest_class_to_smallest_fitting_room() -> None:
    _, solution = _solve(
        rooms=(RoomData(1, 35, "classroom"), RoomData(2, 15, "classroom")),
        assignments=(
            _assignment(1, teacher=1, groups=(1,), size=10),
            _assignment(2, teacher=2, groups=(2,), size=30),
        ),
    )

    assert {(p.assignment_id, p.room_id) for p in solution.placements} == {(1, 2), (2, 1)}


def test_hall_condition_limits_large_classes_per_slot() -> None:
    """Dwie duże grupy i jedna duża sala: w jednym bloku zmieści się tylko jedna z nich."""
    _, solution = _solve(
        rooms=(RoomData(1, 35, "classroom"), RoomData(2, 15, "classroom")),
        assignments=(
            _assignment(1, teacher=1, groups=(1,), size=30),
            _assignment(2, teacher=2, groups=(2,), size=30),
        ),
    )

    assert len(solution.placements) == 1


def test_teacher_unavailability_is_a_hard_constraint() -> None:
    _, solution = _solve(
        slots=_slots(per_day=2),
        assignments=(_assignment(1, teacher=7),),
        unavailable=frozenset({(7, 0)}),
    )
    assert solution.placements == [Placement(1, 1, 1)]

    _, solution = _solve(assignments=(_assignment(1, teacher=7),), unavailable=frozenset({(7, 0)}))
    assert solution.placements == []
    assert solution.unplaced[0].reason == REASON_TEACHER


def test_units_per_week_use_different_slots() -> None:
    _, solution = _solve(slots=_slots(per_day=3), assignments=(_assignment(1, units=2),))

    assert len(solution.placements) == 2
    assert len({p.slot_id for p in solution.placements}) == 2


def test_student_gaps_are_minimised() -> None:
    _, solution = _solve(
        slots=_slots(per_day=4),
        assignments=(_assignment(1, teacher=1), _assignment(2, teacher=2)),
        # Pierwszy blok niepreferowany dla obu – bez minimalizacji okienek wybór byłby dowolny.
        undesired=frozenset({(1, 0), (2, 0)}),
    )

    slots = sorted(p.slot_id for p in solution.placements)
    assert slots[1] - slots[0] == 1  # zajęcia jedne po drugich
    assert solution.student_gaps == 0


def test_undesired_teacher_slots_are_avoided() -> None:
    _, solution = _solve(
        slots=_slots(day_count=2),
        assignments=(_assignment(1, teacher=3),),
        undesired=frozenset({(3, 0)}),
    )

    assert solution.placements == [Placement(1, 10, 1)]
    assert solution.undesired_slots == 0


def test_conflict_cliques_handle_overlapping_and_biweekly_slots() -> None:
    slots = (
        Slot(1, 0, 480, 570, "all"),
        Slot(2, 0, 480, 570, "odd"),
        Slot(3, 0, 480, 570, "even"),
        Slot(4, 0, 540, 630, "all"),
        Slot(5, 1, 480, 570, "all"),
    )

    cliques = set(conflict_cliques(slots))

    assert any({1, 2} <= clique for clique in cliques)  # all koliduje z odd
    assert not any({2, 3} <= clique for clique in cliques)  # odd i even się nie wykluczają
    assert any({1, 4} <= clique for clique in cliques)  # 8:00–9:30 nachodzi na 9:00–10:30
    assert frozenset({5}) in cliques


def test_find_violations_reports_collisions() -> None:
    problem = Problem(
        slots=_slots(),
        rooms=(RoomData(1, 10, "classroom"),),
        assignments=(_assignment(1, teacher=1, size=20), _assignment(2, teacher=1, groups=(2,))),
        unavailable=frozenset({(1, 0)}),
    )

    violations = find_violations(problem, [Placement(1, 0, 1), Placement(2, 0, 1)])

    text = " ".join(violations)
    for expected in ("za mała", "niedostępny", "Kolizja sali", "Kolizja prowadzącego"):
        assert expected in text


def test_solver_runs_in_separate_process() -> None:
    problem = Problem(
        slots=_slots(per_day=2),
        rooms=(RoomData(1, 30, "classroom"),),
        assignments=(_assignment(1, units=2),),
        time_limit_seconds=10,
        workers=1,
    )

    solution = solve_in_subprocess(problem)

    assert solution.status == "OPTIMAL"
    assert len(solution.placements) == 2


def test_subprocess_is_killed_after_time_limit() -> None:
    problem = Problem(slots=_slots(), rooms=(), assignments=(), time_limit_seconds=0)

    with pytest.raises(SolverProcessError, match="limicie czasu"):
        solve_in_subprocess(problem, grace_seconds=0)


def test_reference_dataset_produces_collision_free_plan() -> None:
    """Zbiór referencyjny D-10 (600 jednostek) na siatce 5 dni × 7 bloków (NFR-02)."""
    export = REPO_ROOT / "data" / "usos-export"

    def read(name: str) -> list[dict[str, str]]:
        with (export / name).open(encoding="utf-8") as file:
            return list(csv.DictReader(file))

    rooms = tuple(
        RoomData(i, int(r["capacity"]), r["room_type"]) for i, r in enumerate(read("rooms.csv"))
    )
    groups = {g["code"]: (i, int(g["size"])) for i, g in enumerate(read("groups.csv"))}
    teachers = {t["external_id"]: i for i, t in enumerate(read("teachers.csv"))}
    assignments = []
    for i, row in enumerate(read("assignments.csv")):
        codes = row["group_code"].split("|")
        assignments.append(
            AssignmentData(
                i,
                teachers[row["teacher_external_id"]],
                tuple(groups[c][0] for c in codes),
                sum(groups[c][1] for c in codes),
                row["required_room_type"],
                int(row["units_per_week"]),
            )
        )
    starts = (480, 580, 680, 780, 880, 980, 1080)
    slots = tuple(Slot(d * 10 + k, d, s, s + 90) for d in range(5) for k, s in enumerate(starts))
    problem = Problem(slots, rooms, tuple(assignments), time_limit_seconds=20, workers=4)

    solution = solve(problem)

    assert solution.has_solution
    assert find_violations(problem, solution.placements) == []
    placed = len(solution.placements)
    assert placed + _unplaced_units(solution) == sum(a.units for a in assignments)

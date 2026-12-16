"""Generowanie wersji planu: dane z bazy → solver w osobnym procesie → zapis wyniku (FR-11).

Przebieg:
1. `start_generation` – sprawdza dane, tworzy `PlanVersion` w stanie `pending` (żądanie HTTP
   kończy się od razu odpowiedzią 202),
2. `run_generation` – w tle: wczytuje migawkę danych, uruchamia solver w osobnym procesie,
   zapisuje przydziały i listę zajęć nieprzydzielonych, ustawia `completed` albo `failed`.

Naraz może działać tylko jedno generowanie – solver i tak wykorzystuje wszystkie rdzenie.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import (
    Assignment,
    AvailabilityKind,
    PlanEntry,
    PlanKind,
    PlanStatus,
    PlanVersion,
    Room,
    Teacher,
    TeacherAvailability,
    TimeSlot,
)
from app.schemas.plans import (
    ClassInfo,
    PlanDetail,
    PlanRead,
    ScheduledClassRead,
    TeacherAvailabilityEntry,
    UnscheduledClassRead,
)
from app.solver.model import (
    AssignmentData,
    Problem,
    RoomData,
    Slot,
    Solution,
    Weights,
    find_violations,
)
from app.solver.runner import SolverProcessError, solve_in_subprocess

logger = logging.getLogger(__name__)

_ACTIVE = (PlanStatus.PENDING, PlanStatus.RUNNING)
_start_lock = threading.Lock()

# Funkcja rozwiązująca – w testach można ją podmienić na wywołanie w tym samym procesie.
SolveFunction = Callable[[Problem], Solution]


class PlanNotFoundError(LookupError):
    pass


class PlanGenerationBusyError(RuntimeError):
    """Inne generowanie jeszcze trwa."""


class PlanInputError(ValueError):
    """Brakuje danych potrzebnych do generowania."""


class PlanStillRunningError(RuntimeError):
    """Nie można usunąć wersji planu, która jest generowana."""


class PlanReadOnlyError(RuntimeError):
    """Zapisanej wersji planu nie można zmienić ani usunąć osobno (NFR-05)."""


class TeacherNotFoundError(LookupError):
    pass


class AvailabilityValidationError(ValueError):
    pass


# --- Zlecenie i wykonanie generowania -------------------------------------------------------


def start_generation(db: Session, name: str | None, time_limit_seconds: int | None) -> PlanVersion:
    """Tworzy wersję planu w stanie `pending`; solver uruchamia `run_generation`."""
    settings = get_settings()
    missing = []
    if db.scalar(select(TimeSlot.id).limit(1)) is None:
        missing.append("siatkę godzin")
    if db.scalar(select(Assignment.id).limit(1)) is None:
        missing.append("dane wejściowe (przypisania zajęć)")
    if missing:
        raise PlanInputError(f"Przed generowaniem planu zaimportuj {' i '.join(missing)}.")

    with _start_lock:
        active = db.scalar(select(PlanVersion).where(PlanVersion.status.in_(_ACTIVE)).limit(1))
        if active is not None:
            raise PlanGenerationBusyError(
                f"Trwa generowanie wersji „{active.name}” (id {active.id}). "
                "Poczekaj na jego zakończenie."
            )
        plan = PlanVersion(
            name=name or f"Propozycja planu {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            status=PlanStatus.PENDING,
            time_limit_seconds=time_limit_seconds or settings.solver_default_time_limit_seconds,
        )
        db.add(plan)
        db.commit()
        db.refresh(plan)
    return plan


def run_generation(plan_id: int, solve_function: SolveFunction | None = None) -> None:
    """Uruchamia solver dla wersji planu i zapisuje wynik (wywoływane w tle)."""
    solve_function = solve_function or solve_in_subprocess
    with SessionLocal() as db:
        plan = db.get(PlanVersion, plan_id)
        if plan is None or plan.status is not PlanStatus.PENDING:
            return
        plan.status = PlanStatus.RUNNING
        plan.started_at = _now()
        problem = build_problem(db, plan.time_limit_seconds)
        db.commit()

        try:
            solution = solve_function(problem)
        except SolverProcessError as exc:
            _fail(db, plan, str(exc))
            return
        except Exception:  # noqa: BLE001 – generowanie nie może zostać w stanie „running”
            logger.exception("Nieoczekiwany błąd solvera dla planu %s", plan_id)
            _fail(db, plan, "Nieoczekiwany błąd solvera – szczegóły w logach serwera.")
            return

        violations = find_violations(problem, solution.placements)
        if violations:  # zabezpieczenie – model nie powinien do tego dopuścić
            logger.error("Plan %s narusza ograniczenia twarde: %s", plan_id, violations[:20])
            _fail(db, plan, f"Wynik solvera narusza ograniczenia twarde: {violations[0]}")
            return

        try:
            _save_solution(db, plan, solution)
        except SQLAlchemyError:
            db.rollback()
            logger.exception("Nie udało się zapisać planu %s", plan_id)
            _fail(
                db,
                plan,
                "Nie udało się zapisać planu – dane wejściowe zmieniły się w trakcie "
                "generowania. Uruchom generowanie ponownie.",
            )


def fail_interrupted_generations(db: Session) -> None:
    """Przy starcie serwera: generowania przerwane restartem oznacza jako nieudane."""
    db.execute(
        update(PlanVersion)
        .where(PlanVersion.status.in_(_ACTIVE))
        .values(
            status=PlanStatus.FAILED,
            finished_at=_now(),
            message="Generowanie przerwane – serwer został uruchomiony ponownie.",
        )
    )
    db.commit()


def build_problem(db: Session, time_limit_seconds: int) -> Problem:
    """Migawka danych z bazy w postaci wejścia solvera."""
    settings = get_settings()
    slots = tuple(
        Slot(
            id=slot.id,
            day_of_week=slot.day_of_week,
            start_minute=slot.start_time.hour * 60 + slot.start_time.minute,
            end_minute=slot.end_time.hour * 60 + slot.end_time.minute,
            week_type=slot.week_type.value,
        )
        for slot in db.scalars(select(TimeSlot).order_by(TimeSlot.id))
    )
    rooms = tuple(
        RoomData(id=room.id, capacity=room.capacity, room_type=room.room_type.value)
        for room in db.scalars(select(Room).order_by(Room.id))
    )
    assignments = tuple(
        AssignmentData(
            id=a.id,
            teacher_id=a.teacher_id,
            group_ids=tuple(sorted(group.id for group in a.groups)),
            size=sum(group.size for group in a.groups),
            room_type=a.required_room_type.value,
            units=a.units_per_week,
        )
        for a in db.scalars(
            select(Assignment).options(selectinload(Assignment.groups)).order_by(Assignment.id)
        )
    )
    availability = list(db.scalars(select(TeacherAvailability)))
    return Problem(
        slots=slots,
        rooms=rooms,
        assignments=assignments,
        unavailable=frozenset(
            (e.teacher_id, e.time_slot_id)
            for e in availability
            if e.kind is AvailabilityKind.UNAVAILABLE
        ),
        undesired=frozenset(
            (e.teacher_id, e.time_slot_id)
            for e in availability
            if e.kind is AvailabilityKind.UNDESIRED
        ),
        weights=Weights(
            unscheduled=settings.solver_weight_unscheduled,
            student_gap=settings.solver_weight_student_gap,
            undesired_slot=settings.solver_weight_undesired_slot,
        ),
        time_limit_seconds=time_limit_seconds,
        workers=settings.solver_workers,
    )


def _save_solution(db: Session, plan: PlanVersion, solution: Solution) -> None:
    plan.solver_status = solution.status
    plan.finished_at = _now()
    if not solution.has_solution:
        plan.status = PlanStatus.FAILED
        plan.message = (
            "Solver nie znalazł żadnego rozwiązania w limicie czasu – zwiększ limit."
            if solution.status == "UNKNOWN"
            else f"Solver zakończył pracę bez rozwiązania (status {solution.status})."
        )
        db.commit()
        return

    db.add_all(
        PlanEntry(
            plan_id=plan.id,
            assignment_id=p.assignment_id,
            time_slot_id=p.slot_id,
            room_id=p.room_id,
        )
        for p in solution.placements
    )
    db.add_all(
        PlanEntry(plan_id=plan.id, assignment_id=u.assignment_id, reason=u.reason)
        for u in solution.unplaced
        for _ in range(u.units)
    )
    unscheduled = sum(u.units for u in solution.unplaced)
    plan.status = PlanStatus.COMPLETED
    plan.objective = solution.objective
    plan.scheduled_count = len(solution.placements)
    plan.unscheduled_count = unscheduled
    plan.student_gaps = solution.student_gaps
    plan.undesired_slots = solution.undesired_slots
    quality = (
        "rozwiązanie optymalne"
        if solution.status == "OPTIMAL"
        else "najlepsze rozwiązanie znalezione w limicie czasu"
    )
    plan.message = (
        f"Przydzielono wszystkie zajęcia ({quality})."
        if unscheduled == 0
        else f"Nie przydzielono {unscheduled} jednostek zajęć ({quality}) – lista poniżej."
    )
    db.commit()

    # FR-15: wynik solvera od razu jako wersja v1 – zawsze jest do czego wrócić po edycji.
    from app.services.plan_versions import save_generated_version  # noqa: PLC0415 – cykl importów

    save_generated_version(db, plan)


def _fail(db: Session, plan: PlanVersion, message: str) -> None:
    plan.status = PlanStatus.FAILED
    plan.finished_at = _now()
    plan.message = message[:1000]
    db.commit()


def _now() -> datetime:
    return datetime.now(UTC)


# --- Odczyt i usuwanie wersji planu ---------------------------------------------------------


def list_plans(db: Session) -> list[PlanVersion]:
    """Plany robocze od najnowszego; zapisane wersje są pod `/plans/{id}/versions`."""
    return list(
        db.scalars(
            select(PlanVersion)
            .where(PlanVersion.kind == PlanKind.WORKING)
            .order_by(PlanVersion.id.desc())
        )
    )


def get_plan(db: Session, plan_id: int) -> PlanVersion:
    plan = db.get(PlanVersion, plan_id)
    if plan is None:
        raise PlanNotFoundError(f"Wersja planu o id {plan_id} nie istnieje.")
    return plan


def get_plan_detail(db: Session, plan_id: int) -> PlanDetail:
    plan = get_plan(db, plan_id)
    entries = list(db.scalars(select(PlanEntry).where(PlanEntry.plan_id == plan_id)))
    assignment_ids = {e.assignment_id for e in entries}
    assignments = {
        a.id: a
        for a in db.scalars(
            select(Assignment)
            .where(Assignment.id.in_(assignment_ids))
            .options(
                selectinload(Assignment.groups),
                selectinload(Assignment.course),
                selectinload(Assignment.teacher),
            )
        )
    }
    slots = {s.id: s for s in db.scalars(select(TimeSlot))}
    rooms = {r.id: r for r in db.scalars(select(Room))}

    scheduled: list[ScheduledClassRead] = []
    unscheduled: dict[int, UnscheduledClassRead] = {}
    for entry in entries:
        info = _class_info(assignments[entry.assignment_id])
        if entry.time_slot_id is not None and entry.room_id is not None:
            slot, room = slots[entry.time_slot_id], rooms[entry.room_id]
            scheduled.append(
                ScheduledClassRead(
                    **info.model_dump(),
                    time_slot_id=slot.id,
                    day_of_week=slot.day_of_week,
                    start_time=slot.start_time,
                    end_time=slot.end_time,
                    room_id=room.id,
                    room_code=room.code,
                    room_capacity=room.capacity,
                )
            )
        elif entry.assignment_id in unscheduled:
            unscheduled[entry.assignment_id].units += 1
        else:
            unscheduled[entry.assignment_id] = UnscheduledClassRead(
                **info.model_dump(), units=1, reason=entry.reason
            )

    scheduled.sort(key=lambda c: (c.day_of_week, c.start_time, c.room_code))
    return PlanDetail(
        **PlanRead.model_validate(plan).model_dump(),
        scheduled=scheduled,
        unscheduled=sorted(unscheduled.values(), key=lambda c: (c.course_code, c.assignment_id)),
    )


def delete_plan(db: Session, plan_id: int) -> None:
    plan = get_plan(db, plan_id)
    if plan.status in _ACTIVE:
        raise PlanStillRunningError("Nie można usunąć wersji planu w trakcie generowania.")
    if plan.kind is PlanKind.SNAPSHOT:
        raise PlanReadOnlyError(
            "Zapisanej wersji nie można usunąć osobno – usuń plan roboczy razem z jego historią."
        )
    db.delete(plan)
    db.commit()


def _class_info(assignment: Assignment) -> ClassInfo:
    teacher = assignment.teacher
    groups = sorted(assignment.groups, key=lambda g: g.code)
    return ClassInfo(
        assignment_id=assignment.id,
        course_code=assignment.course.code,
        course_name=assignment.course.name,
        class_type=assignment.class_type,
        teacher_name=" ".join(
            part for part in (teacher.title, teacher.first_name, teacher.last_name) if part
        ),
        group_codes=[g.code for g in groups],
        group_size=sum(g.size for g in groups),
        required_room_type=assignment.required_room_type,
    )


# --- Dostępność prowadzących (FR-08, FR-10) -------------------------------------------------


def get_teacher_availability(db: Session, teacher_id: int) -> list[TeacherAvailability]:
    _ensure_teacher(db, teacher_id)
    return list(
        db.scalars(
            select(TeacherAvailability)
            .where(TeacherAvailability.teacher_id == teacher_id)
            .order_by(TeacherAvailability.time_slot_id)
        )
    )


def replace_teacher_availability(
    db: Session, teacher_id: int, entries: list[TeacherAvailabilityEntry]
) -> list[TeacherAvailability]:
    """Zastępuje wszystkie wpisy dostępności prowadzącego (w całości albo wcale)."""
    _ensure_teacher(db, teacher_id)
    slot_ids = [e.time_slot_id for e in entries]
    duplicates = sorted({s for s in slot_ids if slot_ids.count(s) > 1})
    if duplicates:
        raise AvailabilityValidationError(
            f"Blok siatki podano więcej niż raz: {', '.join(map(str, duplicates))}."
        )
    existing = set(db.scalars(select(TimeSlot.id).where(TimeSlot.id.in_(slot_ids))))
    unknown = sorted(set(slot_ids) - existing)
    if unknown:
        raise AvailabilityValidationError(
            f"Nie ma bloków siatki o id: {', '.join(map(str, unknown))}."
        )

    db.execute(delete(TeacherAvailability).where(TeacherAvailability.teacher_id == teacher_id))
    db.add_all(
        TeacherAvailability(teacher_id=teacher_id, time_slot_id=e.time_slot_id, kind=e.kind)
        for e in entries
    )
    db.commit()
    return get_teacher_availability(db, teacher_id)


def _ensure_teacher(db: Session, teacher_id: int) -> None:
    if db.get(Teacher, teacher_id) is None:
        raise TeacherNotFoundError(f"Prowadzący o id {teacher_id} nie istnieje.")

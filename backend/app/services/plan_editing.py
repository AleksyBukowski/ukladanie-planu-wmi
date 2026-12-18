"""Ręczna edycja planu w siatce tygodniowej (FR-12, FR-13, FR-14).

Planista przenosi jednostkę zajęć (`PlanEntry`) do innego bloku siatki i/lub sali. Przed
zapisem sprawdzamy ograniczenia twarde (FR-07) dla tej jednej jednostki względem reszty
planu – to kilka zapytań i jedno przejście po jednostkach planu, więc trwa milisekundy
także dla zbioru referencyjnego (NFR-02: < 1 s).

Zasada: plan nie może dostać kolizji twardej. Przeniesienie z kolizją jest odrzucane w całości
(planista widzi listę kolizji i listę wolnych sal), plan pozostaje bez zmian.

Kolidujące bloki liczymy tak samo jak solver (`slots_conflict`): ten sam dzień, nachodzące
godziny i zgodne tygodnie – dzięki temu edycja ręczna i generowanie mają jedne reguły.
"""

import time as clock
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Assignment,
    AvailabilityKind,
    ClassType,
    PlanEntry,
    PlanKind,
    PlanStatus,
    PlanVersion,
    Room,
    StudentGroup,
    Teacher,
    TeacherAvailability,
    TimeSlot,
)
from app.schemas.plan_editing import (
    BoardEntry,
    BoardGroup,
    BoardRoom,
    BoardTeacher,
    BoardTimeSlot,
    Conflict,
    ConflictKind,
    FreeRoom,
    MoveCheck,
    MoveRequest,
    PlanBoard,
)
from app.schemas.plans import PlanRead
from app.schemas.time_slots import DAY_NAMES
from app.services.plan_generation import PlanNotFoundError
from app.solver.model import Slot, slots_conflict

CLASS_TYPE_NAMES = {
    ClassType.LECTURE: "wykład",
    ClassType.EXERCISES: "ćwiczenia",
    ClassType.LAB: "laboratorium",
}
ROOM_TYPE_NAMES = {"lecture_hall": "wykładowa", "classroom": "ćwiczeniowa", "lab": "pracownia"}


class PlanNotEditableError(RuntimeError):
    """Plan nie jest gotowy do edycji (generowanie trwa albo się nie powiodło)."""


class EntryNotFoundError(LookupError):
    pass


class InvalidTargetError(ValueError):
    """Wskazany blok siatki albo sala nie istnieje."""


class MoveConflictError(RuntimeError):
    """Przeniesienie spowodowałoby kolizje twarde – nic nie zapisano."""

    def __init__(self, conflicts: list[Conflict]) -> None:
        super().__init__("Nie można przenieść zajęć – zmiana spowodowałaby kolizje.")
        self.conflicts = conflicts


# --- Odczyt planu do siatki (FR-12) ------------------------------------------------------------


def get_board(db: Session, plan_id: int) -> PlanBoard:
    plan = _get_plan(db, plan_id)
    entries = _load_entries(db, plan_id)
    return PlanBoard(
        plan=PlanRead.model_validate(plan),
        time_slots=[
            BoardTimeSlot.model_validate(slot, from_attributes=True)
            for slot in db.scalars(
                select(TimeSlot).order_by(
                    TimeSlot.day_of_week, TimeSlot.start_time, TimeSlot.week_type
                )
            )
        ],
        rooms=[
            BoardRoom.model_validate(room, from_attributes=True)
            for room in db.scalars(select(Room).order_by(Room.code))
        ],
        groups=[
            BoardGroup.model_validate(group, from_attributes=True)
            for group in db.scalars(select(StudentGroup).order_by(StudentGroup.code))
        ],
        teachers=[
            BoardTeacher(id=t.id, name=_teacher_name(t))
            for t in db.scalars(select(Teacher).order_by(Teacher.last_name, Teacher.first_name))
        ],
        entries=[_board_entry(entry, assignment) for entry, assignment in entries],
    )


# --- Sprawdzenie i wykonanie przeniesienia (FR-13, FR-14) -------------------------------------


@dataclass
class _Context:
    entry: PlanEntry
    assignment: Assignment
    target_slot: TimeSlot
    target_room: Room
    others: list[tuple[PlanEntry, Assignment]]  # pozostałe przydzielone jednostki planu
    conflicting_slot_ids: set[int]  # bloki kolidujące z docelowym (łącznie z nim samym)
    rooms: list[Room]


def check_move(db: Session, plan_id: int, entry_id: int, request: MoveRequest) -> MoveCheck:
    """Sprawdza przeniesienie bez zapisu: kolizje twarde, ostrzeżenia i wolne sale."""
    started = clock.perf_counter()
    context = _build_context(db, plan_id, entry_id, request)
    conflicts = _find_conflicts(db, context)
    return MoveCheck(
        ok=not conflicts,
        conflicts=conflicts,
        warnings=_find_warnings(db, context),
        free_rooms=_free_rooms(context),
        elapsed_ms=round((clock.perf_counter() - started) * 1000, 2),
    )


def move_entry(db: Session, plan_id: int, entry_id: int, request: MoveRequest) -> BoardEntry:
    """Przenosi jednostkę zajęć, jeśli nie powoduje to kolizji; inaczej `MoveConflictError`."""
    context = _build_context(db, plan_id, entry_id, request)
    conflicts = _find_conflicts(db, context)
    if conflicts:
        raise MoveConflictError(conflicts)

    entry, plan = context.entry, context.entry.plan
    was_unscheduled = entry.time_slot_id is None
    entry.time_slot_id = request.time_slot_id
    entry.room_id = request.room_id
    entry.reason = ""
    if was_unscheduled:
        plan.scheduled_count += 1
        plan.unscheduled_count = max(plan.unscheduled_count - 1, 0)
    plan.has_unsaved_changes = True  # FR-15: zmiana od ostatniej zapisanej wersji
    try:
        db.commit()
    except IntegrityError as exc:
        # Równoczesna zmiana tej samej sali i terminu – chroni nas UNIQUE(plan, blok, sala).
        db.rollback()
        raise MoveConflictError(
            [
                Conflict(
                    kind=ConflictKind.ROOM_OCCUPIED,
                    message=f"Sala {context.target_room.code} została właśnie zajęta "
                    "w tym terminie. Odśwież plan.",
                )
            ]
        ) from exc
    return _board_entry(entry, context.assignment)


# --- Kontrola całego planu (FR-17) --------------------------------------------------------------


def find_plan_conflicts(db: Session, plan_id: int) -> list[Conflict]:
    """Wszystkie kolizje twarde w planie – te same reguły co przy przenoszeniu zajęć.

    Edycja nie wprowadza kolizji, ale mogą one powstać po zmianie danych wejściowych
    (np. pojemności sali, siatki godzin albo dostępności prowadzącego).
    Każda kolidująca para jest zgłaszana raz; `entry_ids` zawiera obie jednostki.
    """
    slots = {slot.id: slot for slot in db.scalars(select(TimeSlot))}
    rooms = {room.id: room for room in db.scalars(select(Room))}
    unavailable = set(
        db.execute(
            select(TeacherAvailability.teacher_id, TeacherAvailability.time_slot_id).where(
                TeacherAvailability.kind == AvailabilityKind.UNAVAILABLE
            )
        ).tuples()
    )
    solver_slots = {slot_id: _solver_slot(slot) for slot_id, slot in slots.items()}
    overlapping = {
        slot_id: [other_id for other_id, o in solver_slots.items() if slots_conflict(slot, o)]
        for slot_id, slot in solver_slots.items()
    }

    conflicts: list[Conflict] = []
    checked: dict[int, list[tuple[PlanEntry, Assignment]]] = {}  # blok → sprawdzone jednostki
    for entry, assignment in _load_entries(db, plan_id):
        if entry.time_slot_id is None or entry.room_id is None:
            continue
        slot, room = slots[entry.time_slot_id], rooms[entry.room_id]
        found = _placement_conflicts(
            assignment, room, slot, (assignment.teacher_id, slot.id) in unavailable
        )
        for slot_id in overlapping[slot.id]:
            for other, other_assignment in checked.get(slot_id, []):
                found += _pair_conflicts(assignment, room, other, other_assignment)
        where = f"{_describe_class(assignment)}, {_describe_slot(slot)}"
        conflicts += [
            Conflict(
                kind=c.kind, message=f"{where}: {c.message}", entry_ids=[entry.id, *c.entry_ids]
            )
            for c in found
        ]
        checked.setdefault(slot.id, []).append((entry, assignment))
    return conflicts


# --- Szczegóły -----------------------------------------------------------------------------------


def _get_plan(db: Session, plan_id: int) -> PlanVersion:
    plan = db.get(PlanVersion, plan_id)
    if plan is None:
        raise PlanNotFoundError(f"Wersja planu o id {plan_id} nie istnieje.")
    return plan


def _load_entries(db: Session, plan_id: int) -> list[tuple[PlanEntry, Assignment]]:
    rows = db.execute(
        select(PlanEntry, Assignment)
        .join(Assignment, PlanEntry.assignment_id == Assignment.id)
        .where(PlanEntry.plan_id == plan_id)
        .options(
            selectinload(Assignment.groups),
            selectinload(Assignment.course),
            selectinload(Assignment.teacher),
        )
        .order_by(PlanEntry.id)
    )
    return [(entry, assignment) for entry, assignment in rows.tuples()]


def _build_context(db: Session, plan_id: int, entry_id: int, request: MoveRequest) -> _Context:
    plan = _get_plan(db, plan_id)
    if plan.kind is PlanKind.SNAPSHOT:
        raise PlanNotEditableError(
            "To zapisana wersja planu – jest tylko do odczytu (NFR-05). Przywróć ją do planu "
            "roboczego, aby wprowadzać zmiany."
        )
    if plan.status is not PlanStatus.COMPLETED:
        raise PlanNotEditableError(
            "Tę wersję planu można edytować dopiero po zakończeniu generowania."
        )
    entries = _load_entries(db, plan_id)
    current = next(((e, a) for e, a in entries if e.id == entry_id), None)
    if current is None:
        raise EntryNotFoundError(f"Wersja planu {plan_id} nie ma zajęć o id {entry_id}.")

    slots = {slot.id: slot for slot in db.scalars(select(TimeSlot))}
    target_slot = slots.get(request.time_slot_id)
    if target_slot is None:
        raise InvalidTargetError(f"Blok siatki o id {request.time_slot_id} nie istnieje.")
    rooms = list(db.scalars(select(Room).order_by(Room.capacity, Room.code)))
    target_room = next((room for room in rooms if room.id == request.room_id), None)
    if target_room is None:
        raise InvalidTargetError(f"Sala o id {request.room_id} nie istnieje.")

    target = _solver_slot(target_slot)
    return _Context(
        entry=current[0],
        assignment=current[1],
        target_slot=target_slot,
        target_room=target_room,
        others=[(e, a) for e, a in entries if e.id != entry_id and e.time_slot_id is not None],
        conflicting_slot_ids={
            slot.id for slot in slots.values() if slots_conflict(target, _solver_slot(slot))
        },
        rooms=rooms,
    )


def _find_conflicts(db: Session, ctx: _Context) -> list[Conflict]:
    unavailable = db.scalar(
        select(TeacherAvailability).where(
            TeacherAvailability.teacher_id == ctx.assignment.teacher_id,
            TeacherAvailability.time_slot_id == ctx.target_slot.id,
            TeacherAvailability.kind == AvailabilityKind.UNAVAILABLE,
        )
    )
    conflicts = _placement_conflicts(
        ctx.assignment, ctx.target_room, ctx.target_slot, unavailable is not None
    )
    for other, other_assignment in ctx.others:
        if other.time_slot_id in ctx.conflicting_slot_ids:
            conflicts += _pair_conflicts(ctx.assignment, ctx.target_room, other, other_assignment)
    return conflicts


def _placement_conflicts(
    assignment: Assignment, room: Room, slot: TimeSlot, teacher_unavailable: bool
) -> list[Conflict]:
    """Kolizje samego przydziału: typ i pojemność sali, niedostępność prowadzącego."""
    size = sum(group.size for group in assignment.groups)
    conflicts: list[Conflict] = []
    if room.room_type != assignment.required_room_type:
        conflicts.append(
            Conflict(
                kind=ConflictKind.ROOM_TYPE,
                message=f"Sala {room.code} jest typu „{ROOM_TYPE_NAMES[room.room_type]}”, "
                f"a zajęcia wymagają sali typu "
                f"„{ROOM_TYPE_NAMES[assignment.required_room_type]}”.",
            )
        )
    if room.capacity < size:
        conflicts.append(
            Conflict(
                kind=ConflictKind.ROOM_CAPACITY,
                message=f"Sala {room.code} ma {room.capacity} miejsc, a grupa liczy {size} osób.",
            )
        )
    if teacher_unavailable:
        conflicts.append(
            Conflict(
                kind=ConflictKind.TEACHER_UNAVAILABLE,
                message=f"{_teacher_name(assignment.teacher)} jest niedostępny/a "
                f"w terminie {_describe_slot(slot)}.",
            )
        )
    return conflicts


def _pair_conflicts(
    assignment: Assignment, room: Room, other: PlanEntry, other_assignment: Assignment
) -> list[Conflict]:
    """Kolizje z inną jednostką zajęć, która odbywa się w kolidującym bloku."""
    what = _describe_class(other_assignment)
    if other.assignment_id == assignment.id:
        return [
            Conflict(
                kind=ConflictKind.SAME_CLASS,
                message=f"Inna jednostka tych samych zajęć ({what}) odbywa się już "
                "w tym terminie.",
                entry_ids=[other.id],
            )
        ]
    conflicts: list[Conflict] = []
    if other.room_id == room.id:
        conflicts.append(
            Conflict(
                kind=ConflictKind.ROOM_OCCUPIED,
                message=f"Sala {room.code} jest zajęta: {what}.",
                entry_ids=[other.id],
            )
        )
    if other_assignment.teacher_id == assignment.teacher_id:
        conflicts.append(
            Conflict(
                kind=ConflictKind.TEACHER_BUSY,
                message=f"{_teacher_name(assignment.teacher)} prowadzi w tym terminie: {what}.",
                entry_ids=[other.id],
            )
        )
    group_ids = {group.id for group in assignment.groups}
    common = sorted(g.code for g in other_assignment.groups if g.id in group_ids)
    if common:
        label = "Grupa" if len(common) == 1 else "Grupy"
        verb = "ma" if len(common) == 1 else "mają"
        conflicts.append(
            Conflict(
                kind=ConflictKind.GROUP_BUSY,
                message=f"{label} {', '.join(common)} {verb} w tym terminie: {what}.",
                entry_ids=[other.id],
            )
        )
    return conflicts


def _find_warnings(db: Session, ctx: _Context) -> list[str]:
    undesired = db.scalar(
        select(TeacherAvailability).where(
            TeacherAvailability.teacher_id == ctx.assignment.teacher_id,
            TeacherAvailability.time_slot_id == ctx.target_slot.id,
            TeacherAvailability.kind == AvailabilityKind.UNDESIRED,
        )
    )
    if undesired is None:
        return []
    return [
        f"{_teacher_name(ctx.assignment.teacher)} woli nie prowadzić zajęć w terminie "
        f"{_describe_slot(ctx.target_slot)} (ograniczenie miękkie)."
    ]


def _free_rooms(ctx: _Context) -> list[FreeRoom]:
    size = sum(group.size for group in ctx.assignment.groups)
    occupied = {
        other.room_id for other, _ in ctx.others if other.time_slot_id in ctx.conflicting_slot_ids
    }
    return [
        FreeRoom(id=room.id, code=room.code, capacity=room.capacity, room_type=room.room_type)
        for room in ctx.rooms  # posortowane: najmniejsza pasująca sala pierwsza
        if room.id not in occupied
        and room.room_type == ctx.assignment.required_room_type
        and room.capacity >= size
    ]


def _board_entry(entry: PlanEntry, assignment: Assignment) -> BoardEntry:
    groups = sorted(assignment.groups, key=lambda g: g.code)
    return BoardEntry(
        id=entry.id,
        assignment_id=assignment.id,
        course_code=assignment.course.code,
        course_name=assignment.course.name,
        class_type=assignment.class_type,
        teacher_id=assignment.teacher_id,
        teacher_name=_teacher_name(assignment.teacher),
        group_ids=[g.id for g in groups],
        group_codes=[g.code for g in groups],
        group_size=sum(g.size for g in groups),
        required_room_type=assignment.required_room_type,
        time_slot_id=entry.time_slot_id,
        room_id=entry.room_id,
        reason=entry.reason,
    )


def _solver_slot(slot: TimeSlot) -> Slot:
    return Slot(
        id=slot.id,
        day_of_week=slot.day_of_week,
        start_minute=slot.start_time.hour * 60 + slot.start_time.minute,
        end_minute=slot.end_time.hour * 60 + slot.end_time.minute,
        week_type=slot.week_type.value,
    )


def _teacher_name(teacher: Teacher) -> str:
    return " ".join(part for part in (teacher.title, teacher.first_name, teacher.last_name) if part)


def _describe_slot(slot: TimeSlot) -> str:
    return f"{DAY_NAMES[slot.day_of_week]} {slot.start_time:%H:%M}–{slot.end_time:%H:%M}"


def _describe_class(assignment: Assignment) -> str:
    groups = ", ".join(sorted(g.code for g in assignment.groups))
    return (
        f"{assignment.course.name} ({CLASS_TYPE_NAMES[assignment.class_type]}, {groups}, "
        f"{_teacher_name(assignment.teacher)})"
    )

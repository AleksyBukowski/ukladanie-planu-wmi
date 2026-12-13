"""Ręczna edycja danych wejściowych: sale, grupy, prowadzący, przedmioty i zajęcia (FR-06, P-02).

Uzupełnia import paczki (FR-04): planista może dodać, poprawić albo usunąć pojedynczy rekord
bez ponownego wgrywania wszystkich plików. Obowiązują te same reguły co w imporcie (D-03):

- kody sal, grup i przedmiotów oraz identyfikatory USOS prowadzących są unikalne
  (`RecordConflictError` → 409),
- zajęcia odwołują się do istniejącego przedmiotu, prowadzącego i grup
  (`RecordValidationError` → 422),
- FR-07: dla każdych zajęć istnieje sala wymaganego typu, która pomieści sumę ich grup.
  Nowe lub zmienione zajęcia, które tego nie spełniają, są odrzucane (422); zmiana sali lub
  grupy, która odebrałaby salę istniejącym zajęciom, również (409).

Grupy, prowadzącego ani przedmiotu używanego w zajęciach nie można usunąć (409) – najpierw
trzeba usunąć lub zmienić te zajęcia. Dzięki temu usunięcie rekordu nie kasuje po cichu
zajęć kaskadą `ON DELETE CASCADE`.

Każda operacja to jedna transakcja – przy błędzie nic nie zostaje zapisane. Usunięcie sali
lub zajęć usuwa kaskadowo ich przydziały w zapisanych wersjach planu (`app/models/planning.py`).
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import TypeVar

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session, selectinload

from app.db.base import Base
from app.models import Assignment, AssignmentGroup, Course, Room, RoomType, StudentGroup, Teacher
from app.schemas.input_data import (
    AssignmentCreate,
    CourseCreate,
    GroupCreate,
    RoomCreate,
    TeacherCreate,
)

ModelT = TypeVar("ModelT", bound=Base)

# Ile identyfikatorów zajęć wymieniamy w komunikacie, zanim skrócimy listę.
MAX_LISTED_IDS = 10

_NOT_FOUND: dict[type[Base], str] = {
    Room: "Sala o id {} nie istnieje.",
    StudentGroup: "Grupa o id {} nie istnieje.",
    Teacher: "Prowadzący o id {} nie istnieje.",
    Course: "Przedmiot o id {} nie istnieje.",
    Assignment: "Zajęcia o id {} nie istnieją.",
}


class RecordNotFoundError(LookupError):
    """Rekord o podanym id nie istnieje (404)."""


class RecordConflictError(ValueError):
    """Zmiana koliduje z innymi danymi: duplikat klucza, rekord w użyciu, utrata sali (409)."""


class RecordValidationError(ValueError):
    """Dane rekordu są niepoprawne: nieistniejące odwołania albo brak sali (422)."""


# --- Sale ---------------------------------------------------------------------------------


def list_rooms(db: Session) -> list[Room]:
    return list(db.scalars(select(Room).order_by(Room.code)))


def get_room(db: Session, room_id: int) -> Room:
    return _get(db, Room, room_id)


def create_room(db: Session, data: RoomCreate) -> Room:
    return _save_room(db, Room(), data)


def update_room(db: Session, room_id: int, data: RoomCreate) -> Room:
    return _save_room(db, get_room(db, room_id), data)


def delete_room(db: Session, room_id: int) -> None:
    room = get_room(db, room_id)
    with _transaction(db):
        db.delete(room)
        db.flush()
        _ensure_all_assignments_fit(db)


def _save_room(db: Session, room: Room, data: RoomCreate) -> Room:
    duplicate = f"Sala o kodzie „{data.code}” już istnieje."
    _ensure_unique(db, Room.code, data.code, room.id, duplicate)
    with _transaction(db, duplicate):
        _assign(room, data.model_dump())
        db.add(room)
        db.flush()
        _ensure_all_assignments_fit(db)
    return room


# --- Grupy --------------------------------------------------------------------------------


def list_groups(db: Session) -> list[StudentGroup]:
    return list(db.scalars(select(StudentGroup).order_by(StudentGroup.code)))


def get_group(db: Session, group_id: int) -> StudentGroup:
    return _get(db, StudentGroup, group_id)


def create_group(db: Session, data: GroupCreate) -> StudentGroup:
    return _save_group(db, StudentGroup(), data)


def update_group(db: Session, group_id: int, data: GroupCreate) -> StudentGroup:
    return _save_group(db, get_group(db, group_id), data)


def delete_group(db: Session, group_id: int) -> None:
    group = get_group(db, group_id)
    used_in = db.scalars(
        select(AssignmentGroup.assignment_id)
        .where(AssignmentGroup.group_id == group_id)
        .order_by(AssignmentGroup.assignment_id)
    )
    _ensure_unused(used_in, f"grupy „{group.code}”", "jest przypisana do zajęć")
    with _transaction(db):
        db.delete(group)


def _save_group(db: Session, group: StudentGroup, data: GroupCreate) -> StudentGroup:
    duplicate = f"Grupa o kodzie „{data.code}” już istnieje."
    _ensure_unique(db, StudentGroup.code, data.code, group.id, duplicate)
    with _transaction(db, duplicate):
        _assign(group, data.model_dump())
        db.add(group)
        db.flush()
        if group.assignments:  # zmiana liczebności może sprawić, że zajęcia nie zmieszczą się
            _ensure_all_assignments_fit(db, [assignment.id for assignment in group.assignments])
    return group


# --- Prowadzący ---------------------------------------------------------------------------


def list_teachers(db: Session) -> list[Teacher]:
    return list(
        db.scalars(select(Teacher).order_by(Teacher.last_name, Teacher.first_name, Teacher.id))
    )


def get_teacher(db: Session, teacher_id: int) -> Teacher:
    return _get(db, Teacher, teacher_id)


def create_teacher(db: Session, data: TeacherCreate) -> Teacher:
    return _save_teacher(db, Teacher(), data)


def update_teacher(db: Session, teacher_id: int, data: TeacherCreate) -> Teacher:
    return _save_teacher(db, get_teacher(db, teacher_id), data)


def delete_teacher(db: Session, teacher_id: int) -> None:
    teacher = get_teacher(db, teacher_id)
    used_in = db.scalars(
        select(Assignment.id).where(Assignment.teacher_id == teacher_id).order_by(Assignment.id)
    )
    name = f"{teacher.first_name} {teacher.last_name}"
    _ensure_unused(used_in, f"prowadzącego {name}", "prowadzi zajęcia")
    with _transaction(db):
        # Wpisy niedostępności (FR-08) usuwa kaskada w bazie.
        db.delete(teacher)


def _save_teacher(db: Session, teacher: Teacher, data: TeacherCreate) -> Teacher:
    duplicate = f"Prowadzący o identyfikatorze USOS „{data.external_id}” już istnieje."
    _ensure_unique(db, Teacher.external_id, data.external_id, teacher.id, duplicate)
    with _transaction(db, duplicate):
        _assign(teacher, data.model_dump())
        db.add(teacher)
    return teacher


# --- Przedmioty ---------------------------------------------------------------------------


def list_courses(db: Session) -> list[Course]:
    return list(db.scalars(select(Course).order_by(Course.code)))


def get_course(db: Session, course_id: int) -> Course:
    return _get(db, Course, course_id)


def create_course(db: Session, data: CourseCreate) -> Course:
    return _save_course(db, Course(), data)


def update_course(db: Session, course_id: int, data: CourseCreate) -> Course:
    return _save_course(db, get_course(db, course_id), data)


def delete_course(db: Session, course_id: int) -> None:
    course = get_course(db, course_id)
    used_in = db.scalars(
        select(Assignment.id).where(Assignment.course_id == course_id).order_by(Assignment.id)
    )
    _ensure_unused(used_in, f"przedmiotu „{course.code}”", "ma przypisane zajęcia")
    with _transaction(db):
        db.delete(course)


def _save_course(db: Session, course: Course, data: CourseCreate) -> Course:
    duplicate = f"Przedmiot o kodzie „{data.code}” już istnieje."
    _ensure_unique(db, Course.code, data.code, course.id, duplicate)
    with _transaction(db, duplicate):
        _assign(course, data.model_dump())
        db.add(course)
    return course


# --- Zajęcia ------------------------------------------------------------------------------


def list_assignments(db: Session) -> list[Assignment]:
    query = select(Assignment).options(selectinload(Assignment.groups)).order_by(Assignment.id)
    return list(db.scalars(query))


def get_assignment(db: Session, assignment_id: int) -> Assignment:
    return _get(db, Assignment, assignment_id)


def create_assignment(db: Session, data: AssignmentCreate) -> Assignment:
    return _save_assignment(db, Assignment(), data)


def update_assignment(db: Session, assignment_id: int, data: AssignmentCreate) -> Assignment:
    return _save_assignment(db, get_assignment(db, assignment_id), data)


def delete_assignment(db: Session, assignment_id: int) -> None:
    assignment = get_assignment(db, assignment_id)
    with _transaction(db):
        db.delete(assignment)


def _save_assignment(db: Session, assignment: Assignment, data: AssignmentCreate) -> Assignment:
    groups = _resolve_assignment_references(db, data)
    with _transaction(db):
        _assign(assignment, data.model_dump(exclude={"group_ids"}))
        assignment.groups = groups
        db.add(assignment)
        db.flush()
        if unplaceable := _assignments_without_room(db, [assignment.id]):
            _, room_type, needed = unplaceable[0]
            suffix = " (suma grup zajęć łączonych)" if len(groups) > 1 else ""
            raise RecordValidationError(
                f"Żadna sala typu {room_type.value} nie pomieści {needed} osób{suffix}."
            )
    return assignment


def _resolve_assignment_references(db: Session, data: AssignmentCreate) -> list[StudentGroup]:
    """Sprawdza wszystkie odwołania naraz, żeby planista od razu zobaczył każdy błąd."""
    problems: list[str] = []
    if db.get(Course, data.course_id) is None:
        problems.append(_NOT_FOUND[Course].format(data.course_id))
    if db.get(Teacher, data.teacher_id) is None:
        problems.append(_NOT_FOUND[Teacher].format(data.teacher_id))

    found = {
        group.id: group
        for group in db.scalars(select(StudentGroup).where(StudentGroup.id.in_(data.group_ids)))
    }
    missing = [group_id for group_id in data.group_ids if group_id not in found]
    if len(missing) == 1:
        problems.append(_NOT_FOUND[StudentGroup].format(missing[0]))
    elif missing:
        problems.append(f"Grupy o id {_join(missing)} nie istnieją.")

    if problems:
        raise RecordValidationError(" ".join(problems))
    return [found[group_id] for group_id in data.group_ids]


# --- Reguła pojemności sal (FR-07) --------------------------------------------------------


def _assignments_without_room(
    db: Session, assignment_ids: Iterable[int] | None = None
) -> list[tuple[int, RoomType, int]]:
    """Zajęcia, dla których nie ma sali wymaganego typu mieszczącej sumę ich grup.

    Zwraca krotki (id zajęć, wymagany typ sali, liczba osób). Wymaga wcześniejszego `flush`.
    """
    max_capacity: dict[RoomType, int] = dict(
        db.execute(select(Room.room_type, func.max(Room.capacity)).group_by(Room.room_type))
        .tuples()
        .all()
    )
    query = (
        select(Assignment.id, Assignment.required_room_type, func.sum(StudentGroup.size))
        .join(AssignmentGroup, AssignmentGroup.assignment_id == Assignment.id)
        .join(StudentGroup, StudentGroup.id == AssignmentGroup.group_id)
        .group_by(Assignment.id, Assignment.required_room_type)
        .order_by(Assignment.id)
    )
    if assignment_ids is not None:
        query = query.where(Assignment.id.in_(list(assignment_ids)))
    return [
        (assignment_id, room_type, needed)
        for assignment_id, room_type, needed in db.execute(query).tuples()
        if max_capacity.get(room_type, 0) < needed
    ]


def _ensure_all_assignments_fit(db: Session, assignment_ids: Iterable[int] | None = None) -> None:
    """Odrzuca zmianę sali lub grupy, po której istniejące zajęcia straciłyby salę."""
    by_type: dict[RoomType, list[tuple[int, int]]] = {}
    for assignment_id, room_type, needed in _assignments_without_room(db, assignment_ids):
        by_type.setdefault(room_type, []).append((assignment_id, needed))
    if not by_type:
        return
    reasons = [
        f"żadna sala typu {room_type.value} nie pomieści zajęć o id "
        f"{_join(assignment_id for assignment_id, _ in items)} "
        f"(potrzeba do {max(needed for _, needed in items)} miejsc)"
        for room_type, items in by_type.items()
    ]
    raise RecordConflictError(f"Zmiana odrzucona – po niej {'; '.join(reasons)}.")


# --- Pomocnicze ---------------------------------------------------------------------------


@contextmanager
def _transaction(db: Session, integrity_message: str | None = None) -> Iterator[None]:
    """Zatwierdza zmiany z bloku albo wycofuje je w całości przy dowolnym błędzie.

    `IntegrityError` (np. równoczesny zapis tego samego kodu, który ominął wcześniejsze
    sprawdzenie) zamieniamy na `RecordConflictError` z czytelnym komunikatem.
    """
    try:
        yield
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise RecordConflictError(
            integrity_message or "Baza odrzuciła zmianę – dane mogły zostać równocześnie zmienione."
        ) from exc
    except Exception:
        db.rollback()
        raise


def _get(db: Session, model: type[ModelT], record_id: int) -> ModelT:
    record = db.get(model, record_id)
    if record is None:
        raise RecordNotFoundError(_NOT_FOUND[model].format(record_id))
    return record


def _ensure_unique(
    db: Session,
    column: InstrumentedAttribute[str] | InstrumentedAttribute[str | None],
    value: str | None,
    own_id: int | None,
    message: str,
) -> None:
    if value is None:
        return
    model = column.class_
    query = select(model.id).where(column == value)
    if own_id is not None:
        query = query.where(model.id != own_id)
    if db.scalar(query.limit(1)) is not None:
        raise RecordConflictError(message)


def _ensure_unused(assignment_ids: Iterable[int], subject: str, relation: str) -> None:
    ids = list(assignment_ids)
    if ids:
        raise RecordConflictError(
            f"Nie można usunąć {subject} – {relation} (id zajęć: {_join(ids)}). "
            "Najpierw usuń lub zmień te zajęcia."
        )


def _assign(record: Base, values: dict[str, object]) -> None:
    for name, value in values.items():
        setattr(record, name, value)


def _join(ids: Iterable[int]) -> str:
    listed = list(ids)
    text = ", ".join(str(record_id) for record_id in listed[:MAX_LISTED_IDS])
    if len(listed) > MAX_LISTED_IDS:
        text += f" i {len(listed) - MAX_LISTED_IDS} innych"
    return text

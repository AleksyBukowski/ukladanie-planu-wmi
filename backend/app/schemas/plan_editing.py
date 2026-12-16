"""Schematy ręcznej edycji planu w siatce tygodniowej (FR-12, FR-13, FR-14)."""

from datetime import time
from enum import StrEnum

from pydantic import BaseModel, Field

from app.models import ClassType, RoomType, WeekType
from app.schemas.plans import PlanRead


class BoardTimeSlot(BaseModel):
    id: int
    day_of_week: int
    start_time: time
    end_time: time
    week_type: WeekType


class BoardRoom(BaseModel):
    id: int
    code: str
    capacity: int
    room_type: RoomType


class BoardGroup(BaseModel):
    id: int
    code: str
    name: str
    size: int


class BoardTeacher(BaseModel):
    id: int
    name: str


class BoardEntry(BaseModel):
    """Jedna jednostka zajęć planu – przydzielona do terminu i sali albo nie (`null`)."""

    id: int = Field(description="Id jednostki zajęć (PlanEntry) – używane przy przenoszeniu.")
    assignment_id: int
    course_code: str
    course_name: str
    class_type: ClassType
    teacher_id: int
    teacher_name: str
    group_ids: list[int]
    group_codes: list[str]
    group_size: int = Field(description="Suma liczebności grup.")
    required_room_type: RoomType
    time_slot_id: int | None
    room_id: int | None
    reason: str = Field(description="Przyczyna nieprzydzielenia (tylko dla zajęć bez terminu).")


class PlanBoard(BaseModel):
    """Wszystko, czego potrzebuje siatka tygodniowa: plan, słowniki i zajęcia."""

    plan: PlanRead
    time_slots: list[BoardTimeSlot]
    rooms: list[BoardRoom]
    groups: list[BoardGroup]
    teachers: list[BoardTeacher]
    entries: list[BoardEntry]


class MoveRequest(BaseModel):
    """Nowy termin i sala dla jednostki zajęć."""

    time_slot_id: int
    room_id: int


class ConflictKind(StrEnum):
    ROOM_OCCUPIED = "room_occupied"  # sala zajęta w tym terminie
    TEACHER_BUSY = "teacher_busy"  # prowadzący ma inne zajęcia
    GROUP_BUSY = "group_busy"  # grupa ma inne zajęcia
    ROOM_TYPE = "room_type"  # sala innego typu niż wymagany
    ROOM_CAPACITY = "room_capacity"  # sala za mała dla grupy
    TEACHER_UNAVAILABLE = "teacher_unavailable"  # prowadzący niedostępny (FR-08)
    SAME_CLASS = "same_class"  # inna jednostka tych samych zajęć w kolidującym bloku


class Conflict(BaseModel):
    """Naruszenie ograniczenia twardego (FR-07), które spowodowałaby zmiana."""

    kind: ConflictKind
    message: str
    entry_ids: list[int] = Field(
        default_factory=list, description="Jednostki zajęć, z którymi występuje kolizja."
    )


class FreeRoom(BaseModel):
    """Sala wolna w danym terminie i pasująca do zajęć (typ i pojemność) – FR-14."""

    id: int
    code: str
    capacity: int
    room_type: RoomType


class MoveCheck(BaseModel):
    """Wynik sprawdzenia przeniesienia – nic nie zostało zapisane."""

    ok: bool = Field(description="Brak kolizji twardych – zmianę można zastosować.")
    conflicts: list[Conflict]
    warnings: list[str] = Field(
        description="Naruszenia miękkie (np. niepreferowana godzina prowadzącego) – nie blokują."
    )
    free_rooms: list[FreeRoom] = Field(
        description="Wolne sale pasujące do zajęć w docelowym terminie, od najmniejszej."
    )
    elapsed_ms: float = Field(description="Czas sprawdzania po stronie serwera (NFR-02).")


class MoveRejected(BaseModel):
    """Odpowiedź 409: przeniesienie odrzucone, plan bez zmian."""

    detail: str
    conflicts: list[Conflict]

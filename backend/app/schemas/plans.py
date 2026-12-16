"""Schematy generowania planu i jego wyniku (FR-07, FR-10, FR-11)."""

from datetime import UTC, datetime, time

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings
from app.models import AvailabilityKind, ClassType, PlanKind, PlanStatus, RoomType


class PlanGenerateRequest(BaseModel):
    """Parametry uruchomienia solvera."""

    name: str | None = Field(
        default=None,
        max_length=200,
        description="Nazwa wersji planu; domyślnie „Propozycja planu <data>”.",
    )
    time_limit_seconds: int | None = Field(
        default=None,
        description="Limit czasu solvera w sekundach (domyślnie z konfiguracji, najwyżej 600).",
        examples=[120],
    )

    @field_validator("time_limit_seconds")
    @classmethod
    def _within_limits(cls, value: int | None) -> int | None:
        settings = get_settings()
        low, high = settings.solver_min_time_limit_seconds, settings.solver_max_time_limit_seconds
        if value is not None and not low <= value <= high:
            raise ValueError(f"Limit czasu musi mieścić się w zakresie {low}–{high} s.")
        return value


class PlanRead(BaseModel):
    """Wersja planu ze statusem generowania i statystykami."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    status: PlanStatus
    time_limit_seconds: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    solver_status: str | None = Field(
        description="Status CP-SAT: OPTIMAL (optimum udowodnione), FEASIBLE (najlepsze "
        "znalezione w limicie czasu), INFEASIBLE, UNKNOWN."
    )
    message: str
    objective: int | None
    scheduled_count: int = Field(description="Liczba przydzielonych jednostek zajęć.")
    unscheduled_count: int = Field(description="Liczba nieprzydzielonych jednostek zajęć.")
    student_gaps: int = Field(description="Łączna liczba okienek w planach grup.")
    undesired_slots: int = Field(description="Zajęcia w niepreferowanych blokach prowadzących.")
    kind: PlanKind = Field(
        description="`working` – plan roboczy (edytowalny), `snapshot` – zapisana wersja (FR-15)."
    )
    source_plan_id: int | None = Field(description="Zapisana wersja: id planu roboczego.")
    version_number: int | None = Field(description="Zapisana wersja: numer (v1, v2…).")
    description: str = Field(description="Zapisana wersja: opis podany przy zapisie.")
    has_unsaved_changes: bool = Field(
        description="Plan roboczy: zmiany od ostatniego zapisu lub przywrócenia wersji."
    )

    @field_validator("created_at", "started_at", "finished_at")
    @classmethod
    def _assume_utc(cls, value: datetime | None) -> datetime | None:
        # SQLite (tryb lokalny) zwraca daty bez strefy – zapisujemy je w UTC, więc ją dopisujemy,
        # żeby przeglądarka nie potraktowała ich jako czasu lokalnego.
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class ClassInfo(BaseModel):
    """Opis zajęć (przypisania) wspólny dla zajęć przydzielonych i nieprzydzielonych."""

    assignment_id: int
    course_code: str
    course_name: str
    class_type: ClassType
    teacher_name: str
    group_codes: list[str]
    group_size: int = Field(description="Suma liczebności grup.")
    required_room_type: RoomType


class ScheduledClassRead(ClassInfo):
    time_slot_id: int
    day_of_week: int
    start_time: time
    end_time: time
    room_id: int
    room_code: str
    room_capacity: int


class UnscheduledClassRead(ClassInfo):
    units: int = Field(description="Ile jednostek tych zajęć nie udało się przydzielić.")
    reason: str


class PlanDetail(PlanRead):
    """Wersja planu z listą zajęć przydzielonych i nieprzydzielonych (FR-11)."""

    scheduled: list[ScheduledClassRead]
    unscheduled: list[UnscheduledClassRead]


class TeacherAvailabilityEntry(BaseModel):
    """Blok siatki, w którym prowadzący jest niedostępny lub woli nie prowadzić zajęć."""

    model_config = ConfigDict(from_attributes=True)

    time_slot_id: int
    kind: AvailabilityKind = Field(
        description="`unavailable` – ograniczenie twarde (FR-08), "
        "`undesired` – niepreferowana godzina, ograniczenie miękkie (FR-10)."
    )

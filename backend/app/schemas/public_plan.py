"""Schematy publikacji planu i widoku publicznego dla studentów (FR-18, NFR-04)."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field, field_validator

from app.models import PlanKind
from app.schemas.plan_editing import (
    BoardEntry,
    BoardGroup,
    BoardRoom,
    BoardTeacher,
    BoardTimeSlot,
)


class PublishedPlanInfo(BaseModel):
    """Metadane aktualnie opublikowanej wersji planu."""

    plan_id: int
    plan_name: str
    kind: PlanKind
    version_number: int | None
    source_plan_id: int | None
    description: str
    published_at: datetime

    @field_validator("published_at")
    @classmethod
    def _assume_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class PublicPlanBoard(BaseModel):
    """Dane opublikowanego planu do wyświetlenia w widoku publicznym bez logowania (FR-18)."""

    published_at: datetime
    plan_name: str
    version_number: int | None
    description: str
    time_slots: list[BoardTimeSlot]
    rooms: list[BoardRoom]
    groups: list[BoardGroup]
    teachers: list[BoardTeacher]
    entries: list[BoardEntry] = Field(
        description="Jednostki zajęć opublikowanego planu (bez danych osobowych studentów)."
    )

    @field_validator("published_at")
    @classmethod
    def _assume_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value

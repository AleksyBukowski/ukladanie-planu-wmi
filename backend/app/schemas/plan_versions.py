"""Schematy zapisanych wersji planu (FR-15)."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class VersionCreate(BaseModel):
    description: str = Field(
        min_length=1,
        max_length=1000,
        description="Opis zmian w tej wersji, np. „Przeniesienie laboratorium INF-2A na środę”.",
    )

    @field_validator("description")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Opis wersji nie może być pusty.")
        return value


class VersionRead(BaseModel):
    """Zapisana, niemodyfikowalna wersja planu roboczego."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="Id wersji – można je przekazać do `/plans/{id}/board` (podgląd).")
    source_plan_id: int
    version_number: int
    description: str
    created_at: datetime = Field(description="Znacznik czasu zapisu.")
    scheduled_count: int
    unscheduled_count: int

    @field_validator("created_at")
    @classmethod
    def _assume_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value

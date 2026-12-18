"""Schematy eksportu planu do CSV i XLSX (FR-17)."""

from pydantic import BaseModel, Field

from app.schemas.plan_editing import Conflict


class ExportCheck(BaseModel):
    """Czy plan można wyeksportować."""

    ok: bool = Field(description="Brak kolizji twardych – eksport jest dostępny.")
    conflicts: list[Conflict] = Field(description="Kolizje twarde, które blokują eksport.")
    warnings: list[str] = Field(
        description="Uwagi, które nie blokują eksportu (np. zajęcia bez terminu)."
    )
    scheduled_count: int = Field(description="Liczba zajęć, które trafią do pliku.")


class ExportRejected(BaseModel):
    """Odpowiedź 409: plan ma kolizje twarde albo nie ma jeszcze wyniku."""

    detail: str
    conflicts: list[Conflict]

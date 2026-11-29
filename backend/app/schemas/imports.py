"""Wspólne schematy raportu błędów importu (FR-05)."""

from pydantic import BaseModel, Field


class ImportIssue(BaseModel):
    file: str | None = Field(
        default=None,
        description="Plik paczki, którego dotyczy błąd (np. `rooms`); pusty przy imporcie "
        "jednego pliku.",
    )
    row: int | None = Field(
        default=None,
        description="Numer wiersza w pliku (nagłówek = 1) albo pozycja na liście w żądaniu JSON "
        "(od 1); brak, gdy błąd dotyczy całego pliku.",
    )
    column: str | None = Field(default=None, description="Kolumna, której dotyczy błąd.")
    message: str


class ImportErrorResponse(BaseModel):
    """Odpowiedź 422: import odrzucony w całości, nic nie zostało zapisane."""

    detail: str
    errors: list[ImportIssue]


class DataImportResult(BaseModel):
    """Liczba rekordów zapisanych z każdego pliku paczki (zastąpiły dotychczasowe dane)."""

    rooms: int
    groups: int
    courses: int
    teachers: int
    assignments: int

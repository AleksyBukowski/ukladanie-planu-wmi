"""Schematy ręcznej edycji danych wejściowych (FR-06, P-02).

Limity długości i zakresy liczb są takie same jak w imporcie paczki (D-03), żeby rekord
dodany ręcznie dało się wyeksportować i zaimportować z powrotem bez błędów.
Schematy `*Create` służą zarówno do tworzenia (POST), jak i pełnej aktualizacji (PUT).
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models import ClassType, RoomType


def _text(max_length: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


# Tekst bez skrajnych spacji, niepusty, o długości jak kolumna w bazie.
Text32 = Annotated[str, _text(32)]
Text64 = Annotated[str, _text(64)]
Text100 = Annotated[str, _text(100)]
Text200 = Annotated[str, _text(200)]


# --- Sale ---------------------------------------------------------------------------------


class RoomCreate(BaseModel):
    code: Text32 = Field(examples=["A1.12"])
    capacity: int = Field(ge=1, le=10_000, examples=[60])
    room_type: RoomType


class RoomRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    capacity: int
    room_type: RoomType


# --- Grupy --------------------------------------------------------------------------------


class GroupCreate(BaseModel):
    code: Text32 = Field(examples=["INF-2A"])
    name: Text200 = Field(examples=["Informatyka, II rok, grupa A"])
    size: int = Field(ge=1, le=10_000, description="Liczebność grupy (bez danych studentów).")


class GroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    size: int


# --- Prowadzący ---------------------------------------------------------------------------


class TeacherCreate(BaseModel):
    external_id: str | None = Field(
        default=None,
        max_length=64,
        description="Identyfikator z USOS; pusty dla prowadzących spoza USOS.",
    )
    title: str = Field(default="", max_length=64, examples=["dr inż."])
    first_name: Text100
    last_name: Text100

    @field_validator("external_id", "title", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("external_id")
    @classmethod
    def _empty_as_none(cls, value: str | None) -> str | None:
        # Pusty identyfikator traktujemy jak brak – inaczej dwa puste naruszyłyby UNIQUE.
        return value or None


class TeacherRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str | None
    title: str
    first_name: str
    last_name: str


# --- Przedmioty ---------------------------------------------------------------------------


class CourseCreate(BaseModel):
    code: Text64 = Field(examples=["ALG1"])
    name: Text200 = Field(examples=["Algorytmy i struktury danych"])


class CourseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


# --- Zajęcia (przypisania prowadzący–przedmiot–grupy) -------------------------------------


class AssignmentCreate(BaseModel):
    course_id: int
    teacher_id: int
    group_ids: list[int] = Field(
        min_length=1,
        description="Grupy uczestniczące w zajęciach; kilka grup = zajęcia łączone.",
    )
    class_type: ClassType
    required_room_type: RoomType
    units_per_week: int = Field(default=1, ge=1, le=50, description="Liczba bloków tygodniowo.")

    @field_validator("group_ids")
    @classmethod
    def _unique_groups(cls, value: list[int]) -> list[int]:
        duplicates = sorted({group_id for group_id in value if value.count(group_id) > 1})
        if duplicates:
            listed = ", ".join(str(group_id) for group_id in duplicates)
            raise ValueError(f"Grupa o id {listed} jest podana więcej niż raz.")
        return value


class AssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    teacher_id: int
    group_ids: list[int]
    class_type: ClassType
    required_room_type: RoomType
    units_per_week: int

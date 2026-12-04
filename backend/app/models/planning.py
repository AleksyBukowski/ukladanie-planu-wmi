"""Model danych generowania planu: dostępność prowadzących, wersje planu i przydziały.

- `TeacherAvailability` – blok siatki, w którym prowadzący nie może prowadzić zajęć
  (ograniczenie twarde, FR-08) albo woli ich nie prowadzić (ograniczenie miękkie, FR-10).
- `PlanVersion` – jedno uruchomienie solvera (FR-11) z wynikiem i statystykami.
- `PlanEntry` – jedna jednostka zajęć (jeden blok z `Assignment.units_per_week`): przydzielona
  do terminu i sali albo nieprzydzielona (`time_slot_id` i `room_id` puste, `reason` opisuje
  przyczynę).

Przydziały odwołują się do danych wejściowych kluczami obcymi z `ON DELETE CASCADE` –
zmiana danych wejściowych lub siatki godzin usuwa zależne przydziały, więc po takiej zmianie
plan trzeba wygenerować ponownie.
"""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _enum(enum_cls: type[enum.Enum]) -> Enum:
    return Enum(enum_cls, native_enum=False, values_callable=lambda e: [m.value for m in e])


class AvailabilityKind(enum.StrEnum):
    """Rodzaj wpisu dostępności prowadzącego."""

    UNAVAILABLE = "unavailable"  # nie może prowadzić zajęć – ograniczenie twarde (FR-08)
    UNDESIRED = "undesired"  # niepreferowana godzina – ograniczenie miękkie (FR-10)


class PlanStatus(enum.StrEnum):
    """Stan generowania wersji planu."""

    PENDING = "pending"  # zlecone, czeka na uruchomienie solvera
    RUNNING = "running"  # solver pracuje
    COMPLETED = "completed"  # zakończone – plan zapisany (może zawierać zajęcia nieprzydzielone)
    FAILED = "failed"  # błąd lub brak rozwiązania – `message` opisuje przyczynę


class TeacherAvailability(Base):
    """Niedostępność albo niepreferowany blok prowadzącego."""

    __tablename__ = "teacher_availability"

    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="CASCADE"), primary_key=True
    )
    time_slot_id: Mapped[int] = mapped_column(
        ForeignKey("time_slots.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[AvailabilityKind] = mapped_column(_enum(AvailabilityKind))


class PlanVersion(Base):
    """Wersja planu – wynik jednego uruchomienia solvera."""

    __tablename__ = "plan_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[PlanStatus] = mapped_column(_enum(PlanStatus), default=PlanStatus.PENDING)
    time_limit_seconds: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Status zwrócony przez CP-SAT: OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN…
    solver_status: Mapped[str | None] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(String(1000), default="")
    objective: Mapped[int | None]
    scheduled_count: Mapped[int] = mapped_column(default=0)
    unscheduled_count: Mapped[int] = mapped_column(default=0)
    student_gaps: Mapped[int] = mapped_column(default=0)
    undesired_slots: Mapped[int] = mapped_column(default=0)

    entries: Mapped[list["PlanEntry"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", passive_deletes=True
    )


class PlanEntry(Base):
    """Jednostka zajęć w wersji planu – przydzielona (termin + sala) albo nie."""

    __tablename__ = "plan_entries"
    __table_args__ = (
        # Twarda gwarancja na poziomie bazy: jedna sala w jednym bloku najwyżej raz.
        UniqueConstraint("plan_id", "time_slot_id", "room_id", name="uq_plan_entries_slot_room"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_versions.id", ondelete="CASCADE"))
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"))
    time_slot_id: Mapped[int | None] = mapped_column(
        ForeignKey("time_slots.id", ondelete="CASCADE")
    )
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(300), default="")

    plan: Mapped[PlanVersion] = relationship(back_populates="entries")

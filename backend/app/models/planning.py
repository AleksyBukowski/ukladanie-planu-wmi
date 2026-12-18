"""Model danych generowania planu: dostępność prowadzących, wersje planu i przydziały.

- `TeacherAvailability` – blok siatki, w którym prowadzący nie może prowadzić zajęć
  (ograniczenie twarde, FR-08) albo woli ich nie prowadzić (ograniczenie miękkie, FR-10).
- `PlanVersion` – plan roboczy (`kind = working`): wynik jednego uruchomienia solvera (FR-11),
  edytowany ręcznie w siatce (FR-13), albo zapisana wersja (`kind = snapshot`, FR-15):
  zamrożona kopia planu roboczego z numerem, opisem i czasem zapisu.
- `PlanEntry` – jedna jednostka zajęć (jeden blok z `Assignment.units_per_week`): przydzielona
  do terminu i sali albo nieprzydzielona (`time_slot_id` i `room_id` puste, `reason` opisuje
  przyczynę).

Przydziały odwołują się do danych wejściowych kluczami obcymi z `ON DELETE CASCADE` –
zmiana danych wejściowych lub siatki godzin usuwa zależne przydziały, więc po takiej zmianie
plan trzeba wygenerować ponownie.

Niemodyfikowalność zapisanych wersji (NFR-05) wymuszają triggery w bazie (`_SEALED_TRIGGERS`):
po zapieczętowaniu (`sealed = true`) nie da się zmienić ani wersji, ani jej przydziałów, ani
dodać nowych przydziałów – także zapytaniem SQL z pominięciem aplikacji. Usuwanie jest dozwolone
(usunięcie planu roboczego razem z historią albo kaskada po zmianie danych wejściowych).
"""

import enum
from datetime import datetime

from sqlalchemy import DDL, DateTime, Enum, ForeignKey, String, UniqueConstraint, event, func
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


class PlanKind(enum.StrEnum):
    """Rodzaj wersji planu."""

    WORKING = "working"  # plan roboczy – wynik solvera, edytowany w siatce
    SNAPSHOT = "snapshot"  # zapisana wersja planu roboczego – tylko do odczytu (NFR-05)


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

    # Wersje planu (FR-15)
    kind: Mapped[PlanKind] = mapped_column(_enum(PlanKind), default=PlanKind.WORKING)
    # Zapisana wersja → plan roboczy, z którego powstała (usunięcie planu usuwa jego historię).
    source_plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("plan_versions.id", ondelete="CASCADE")
    )
    version_number: Mapped[int | None]  # v1, v2… w obrębie planu roboczego
    description: Mapped[str] = mapped_column(String(1000), default="")
    # Zapieczętowana wersja jest niemodyfikowalna (triggery poniżej).
    sealed: Mapped[bool] = mapped_column(default=False)
    # Plan roboczy: czy ma zmiany od ostatniego zapisu lub przywrócenia wersji.
    has_unsaved_changes: Mapped[bool] = mapped_column(default=False)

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


class PublishedPlan(Base):
    """Aktualnie opublikowana wersja planu dla widoku publicznego (FR-18).

    Osobna tabela (zamiast flagi na `plan_versions`) pozwala publikować także zapieczętowane
    wersje (`sealed = true`) bez naruszania triggerów niemodyfikowalności (NFR-05).
    """

    __tablename__ = "published_plan"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_versions.id", ondelete="CASCADE"))
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    plan: Mapped[PlanVersion] = relationship()


# --- Niemodyfikowalność zapisanych wersji (NFR-05) ----------------------------------------------

_READONLY_MESSAGE = "Zapisana wersja planu jest niemodyfikowalna (NFR-05)."

_SEALED_TRIGGERS: dict[str, list[str]] = {
    "sqlite": [
        f"""
        CREATE TRIGGER plan_versions_sealed_no_update BEFORE UPDATE ON plan_versions
        WHEN OLD.sealed
        BEGIN SELECT RAISE(ABORT, '{_READONLY_MESSAGE}'); END
        """,
        f"""
        CREATE TRIGGER plan_entries_sealed_no_update BEFORE UPDATE ON plan_entries
        WHEN (SELECT sealed FROM plan_versions WHERE id = OLD.plan_id)
        BEGIN SELECT RAISE(ABORT, '{_READONLY_MESSAGE}'); END
        """,
        f"""
        CREATE TRIGGER plan_entries_sealed_no_insert BEFORE INSERT ON plan_entries
        WHEN (SELECT sealed FROM plan_versions WHERE id = NEW.plan_id)
        BEGIN SELECT RAISE(ABORT, '{_READONLY_MESSAGE}'); END
        """,
    ],
    "postgresql": [
        f"""
        CREATE OR REPLACE FUNCTION plan_sealed_readonly() RETURNS trigger AS $body$
        BEGIN
            IF TG_TABLE_NAME = 'plan_versions' THEN
                IF OLD.sealed THEN RAISE EXCEPTION '{_READONLY_MESSAGE}'; END IF;
                RETURN NEW;
            END IF;
            IF EXISTS (
                SELECT 1 FROM plan_versions
                WHERE sealed
                  AND id = CASE WHEN TG_OP = 'INSERT' THEN NEW.plan_id ELSE OLD.plan_id END
            ) THEN
                RAISE EXCEPTION '{_READONLY_MESSAGE}';
            END IF;
            RETURN NEW;
        END;
        $body$ LANGUAGE plpgsql
        """,
        """
        CREATE TRIGGER plan_versions_sealed_no_update BEFORE UPDATE ON plan_versions
        FOR EACH ROW EXECUTE FUNCTION plan_sealed_readonly()
        """,
        """
        CREATE TRIGGER plan_entries_sealed_readonly BEFORE INSERT OR UPDATE ON plan_entries
        FOR EACH ROW EXECUTE FUNCTION plan_sealed_readonly()
        """,
    ],
}

# Triggery powstają razem z tabelą `plan_entries` (po `plan_versions`, od której zależą).
for _dialect, _statements in _SEALED_TRIGGERS.items():
    for _statement in _statements:
        event.listen(
            PlanEntry.__table__,
            "after_create",
            DDL(_statement).execute_if(dialect=_dialect),
        )

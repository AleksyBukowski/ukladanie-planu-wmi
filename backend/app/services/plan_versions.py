"""Zapisywanie i przywracanie wersji planu (FR-15, NFR-05).

- **Plan roboczy** (`PlanKind.WORKING`) to wynik solvera, który planista poprawia w siatce.
- **Zapisana wersja** (`PlanKind.SNAPSHOT`) to kopia przydziałów planu roboczego z numerem,
  opisem i czasem zapisu. Po utworzeniu jest pieczętowana (`sealed`) – od tej chwili triggery
  w bazie blokują każdą zmianę jej danych (`app.models.planning`).
- **Przywrócenie** kopiuje przydziały wybranej wersji z powrotem do planu roboczego (w jednej
  transakcji). Sama wersja się nie zmienia, więc można do niej wracać wielokrotnie.

Po wygenerowaniu planu automatycznie powstaje wersja v1 – zawsze jest do czego wrócić.
"""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import PlanEntry, PlanKind, PlanStatus, PlanVersion
from app.services.plan_generation import PlanNotFoundError

GENERATED_DESCRIPTION = "Propozycja wygenerowana przez solver."


class VersionNotFoundError(LookupError):
    pass


class PlanNotWorkingError(RuntimeError):
    """Operacja wymaga planu roboczego (zapisana wersja jest tylko do odczytu)."""


class PlanNotReadyError(RuntimeError):
    """Plan nie ma jeszcze wyniku (generowanie trwa albo się nie powiodło)."""


def get_working_plan(db: Session, plan_id: int) -> PlanVersion:
    plan = db.get(PlanVersion, plan_id)
    if plan is None:
        raise PlanNotFoundError(f"Wersja planu o id {plan_id} nie istnieje.")
    if plan.kind is not PlanKind.WORKING:
        raise PlanNotWorkingError(
            "To zapisana wersja planu – jest tylko do odczytu. Przywróć ją do planu roboczego, "
            "aby wprowadzać zmiany."
        )
    if plan.status is not PlanStatus.COMPLETED:
        raise PlanNotReadyError("Plan nie ma jeszcze wyniku – poczekaj na koniec generowania.")
    return plan


def create_snapshot(db: Session, plan_id: int, description: str) -> PlanVersion:
    """Zapisuje aktualny stan planu roboczego jako nową, niemodyfikowalną wersję."""
    plan = get_working_plan(db, plan_id)
    last = db.scalar(
        select(func.max(PlanVersion.version_number)).where(PlanVersion.source_plan_id == plan.id)
    )
    number = (last or 0) + 1
    snapshot = PlanVersion(
        name=f"{plan.name} – v{number}",
        status=PlanStatus.COMPLETED,
        kind=PlanKind.SNAPSHOT,
        source_plan_id=plan.id,
        version_number=number,
        description=description,
        time_limit_seconds=plan.time_limit_seconds,
        started_at=plan.started_at,
        finished_at=plan.finished_at,
        solver_status=plan.solver_status,
        message=plan.message,
        sealed=False,
    )
    _copy_stats(plan, snapshot)
    db.add(snapshot)
    db.flush()
    _copy_entries(db, source=plan, target=snapshot)
    # Pieczętowanie na końcu tej samej transakcji – od tej chwili wersja jest tylko do odczytu.
    snapshot.sealed = True
    plan.has_unsaved_changes = False
    db.commit()
    db.refresh(snapshot)
    return snapshot


def list_versions(db: Session, plan_id: int) -> list[PlanVersion]:
    """Zapisane wersje planu roboczego, od najnowszej."""
    plan = db.get(PlanVersion, plan_id)
    if plan is None or plan.kind is not PlanKind.WORKING:
        raise PlanNotFoundError(f"Plan roboczy o id {plan_id} nie istnieje.")
    return list(
        db.scalars(
            select(PlanVersion)
            .where(PlanVersion.source_plan_id == plan_id)
            .order_by(PlanVersion.version_number.desc())
        )
    )


def restore_version(db: Session, plan_id: int, version_id: int) -> PlanVersion:
    """Zastępuje przydziały planu roboczego przydziałami wybranej wersji (w całości)."""
    plan = get_working_plan(db, plan_id)
    snapshot = db.get(PlanVersion, version_id)
    if snapshot is None or snapshot.source_plan_id != plan.id:
        raise VersionNotFoundError(f"Plan {plan_id} nie ma zapisanej wersji o id {version_id}.")

    try:
        db.execute(delete(PlanEntry).where(PlanEntry.plan_id == plan.id))
        _copy_entries(db, source=snapshot, target=plan)
        _copy_stats(snapshot, plan)
        plan.has_unsaved_changes = False
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(plan)
    return plan


def save_generated_version(db: Session, plan: PlanVersion) -> None:
    """Wersja v1 tuż po wygenerowaniu planu (wywoływane z `plan_generation`)."""
    if plan.kind is PlanKind.WORKING and plan.status is PlanStatus.COMPLETED:
        create_snapshot(db, plan.id, GENERATED_DESCRIPTION)


def _copy_entries(db: Session, source: PlanVersion, target: PlanVersion) -> None:
    rows = db.execute(
        select(
            PlanEntry.assignment_id, PlanEntry.time_slot_id, PlanEntry.room_id, PlanEntry.reason
        ).where(PlanEntry.plan_id == source.id)
    )
    db.add_all(
        PlanEntry(
            plan_id=target.id,
            assignment_id=assignment_id,
            time_slot_id=time_slot_id,
            room_id=room_id,
            reason=reason,
        )
        for assignment_id, time_slot_id, room_id, reason in rows
    )
    db.flush()


def _copy_stats(source: PlanVersion, target: PlanVersion) -> None:
    for field in (
        "objective",
        "scheduled_count",
        "unscheduled_count",
        "student_gaps",
        "undesired_slots",
    ):
        setattr(target, field, getattr(source, field))

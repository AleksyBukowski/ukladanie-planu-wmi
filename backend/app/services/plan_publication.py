"""Publikacja zatwierdzonej wersji planu i udostępnianie widoku publicznego (FR-18)."""

from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import PlanStatus, PlanVersion, PublishedPlan
from app.schemas.public_plan import PublicPlanBoard, PublishedPlanInfo
from app.services import plan_editing
from app.services.plan_generation import PlanNotFoundError
from app.services.plan_versions import PlanNotReadyError


class NoPublishedPlanError(LookupError):
    """Żadna wersja planu nie została jeszcze opublikowana."""


def _to_info(record: PublishedPlan, plan: PlanVersion) -> PublishedPlanInfo:
    return PublishedPlanInfo(
        plan_id=plan.id,
        plan_name=plan.name,
        kind=plan.kind,
        version_number=plan.version_number,
        source_plan_id=plan.source_plan_id,
        description=plan.description,
        published_at=record.published_at,
    )


def publish_plan(db: Session, plan_id: int) -> PublishedPlanInfo:
    """Oznacza wybraną ukończoną wersję planu jako aktualnie opublikowaną (FR-18)."""
    plan = db.get(PlanVersion, plan_id)
    if plan is None:
        raise PlanNotFoundError(f"Wersja planu o id {plan_id} nie istnieje.")
    if plan.status is not PlanStatus.COMPLETED:
        raise PlanNotReadyError("Można opublikować wyłącznie ukończoną wersję planu.")

    now = datetime.now(UTC)
    record = db.get(PublishedPlan, 1)
    if record is None:
        record = PublishedPlan(id=1, plan_id=plan.id, published_at=now)
        db.add(record)
    else:
        record.plan_id = plan.id
        record.published_at = now

    db.commit()
    db.refresh(record)
    return _to_info(record, plan)


def unpublish_plan(db: Session) -> None:
    """Wycofuje bieżącą publikację planu."""
    db.execute(delete(PublishedPlan))
    db.commit()


def get_published_info(db: Session) -> PublishedPlanInfo | None:
    """Zwraca metadane aktualnie opublikowanego planu lub `None`."""
    record = db.get(PublishedPlan, 1)
    if record is None:
        return None
    plan = db.get(PlanVersion, record.plan_id)
    if plan is None:
        return None
    return _to_info(record, plan)


def get_public_board(db: Session) -> PublicPlanBoard:
    """Zwraca pełną siatkę aktualnie opublikowanego planu dla studentów (bez logowania)."""
    record = db.get(PublishedPlan, 1)
    if record is None:
        raise NoPublishedPlanError("Żaden plan zajęć nie został jeszcze opublikowany.")
    board = plan_editing.get_board(db, record.plan_id)
    return PublicPlanBoard(
        published_at=record.published_at,
        plan_name=board.plan.name,
        version_number=board.plan.version_number,
        description=board.plan.description,
        time_slots=board.time_slots,
        rooms=board.rooms,
        groups=board.groups,
        teachers=board.teachers,
        entries=board.entries,
    )

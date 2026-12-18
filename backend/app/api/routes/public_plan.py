"""Endpointy publikacji planu i publicznego widoku dla studentów (FR-18, NFR-04)."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.public_plan import PublicPlanBoard, PublishedPlanInfo
from app.services import plan_publication
from app.services.plan_generation import PlanNotFoundError
from app.services.plan_publication import NoPublishedPlanError
from app.services.plan_versions import PlanNotReadyError

router = APIRouter(tags=["publikacja planu"])


@router.get("/public/status", response_model=PublishedPlanInfo | None)
def get_published_status(db: Session = Depends(get_db)) -> PublishedPlanInfo | None:
    """Informacja o aktualnie opublikowanej wersji planu (albo `null`, jeśli brak publikacji)."""
    return plan_publication.get_published_info(db)


@router.get(
    "/public/plan",
    response_model=PublicPlanBoard,
    responses={404: {"description": "Żaden plan nie został jeszcze opublikowany"}},
)
def get_public_plan(db: Session = Depends(get_db)) -> PublicPlanBoard:
    """Opublikowany plan zajęć do podglądu bez logowania (grupy, prowadzący, sale)."""
    try:
        return plan_publication.get_public_board(db)
    except (NoPublishedPlanError, PlanNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post(
    "/plans/{plan_id}/publish",
    response_model=PublishedPlanInfo,
    responses={
        404: {"description": "Wersja planu nie istnieje"},
        409: {"description": "Plan nie jest ukończony"},
    },
)
def publish_plan(plan_id: int, db: Session = Depends(get_db)) -> PublishedPlanInfo:
    """Oznacza wybraną wersję planu jako aktualnie opublikowaną (FR-18)."""
    try:
        return plan_publication.publish_plan(db, plan_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PlanNotReadyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.delete("/public/plan", status_code=status.HTTP_204_NO_CONTENT)
def unpublish_plan(db: Session = Depends(get_db)) -> Response:
    """Wycofuje bieżącą publikację planu."""
    plan_publication.unpublish_plan(db)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

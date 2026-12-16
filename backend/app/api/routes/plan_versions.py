"""Zapisywanie i przywracanie wersji planu (FR-15, NFR-05).

TODO(FR-01/FR-02): po dodaniu logowania zapis i przywracanie ograniczyć do roli planisty.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.plan_versions import VersionCreate, VersionRead
from app.schemas.plans import PlanRead
from app.services import plan_versions
from app.services.plan_generation import PlanNotFoundError
from app.services.plan_versions import (
    PlanNotReadyError,
    PlanNotWorkingError,
    VersionNotFoundError,
)

router = APIRouter(prefix="/plans/{plan_id}/versions", tags=["wersje planu"])

_ERRORS = {
    404: {"description": "Plan roboczy albo wersja nie istnieje"},
    409: {"description": "To zapisana wersja (tylko do odczytu) albo plan nie ma wyniku"},
}


@router.get("", response_model=list[VersionRead], responses={404: _ERRORS[404]})
def list_versions(plan_id: int, db: Session = Depends(get_db)) -> list[VersionRead]:
    """Zapisane wersje planu roboczego, od najnowszej."""
    try:
        return [VersionRead.model_validate(v) for v in plan_versions.list_versions(db, plan_id)]
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("", response_model=VersionRead, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def save_version(
    plan_id: int, request: VersionCreate, db: Session = Depends(get_db)
) -> VersionRead:
    """Zapisuje aktualny stan planu roboczego jako nową, niemodyfikowalną wersję z opisem."""
    try:
        return VersionRead.model_validate(
            plan_versions.create_snapshot(db, plan_id, request.description)
        )
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (PlanNotWorkingError, PlanNotReadyError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/{version_id}/restore", response_model=PlanRead, responses=_ERRORS)
def restore_version(plan_id: int, version_id: int, db: Session = Depends(get_db)) -> PlanRead:
    """Przywraca wybraną wersję jako aktualny plan roboczy.

    Niezapisane zmiany planu roboczego zostają utracone – zapisz je wcześniej jako wersję.
    Sama przywracana wersja się nie zmienia.
    """
    try:
        return PlanRead.model_validate(plan_versions.restore_version(db, plan_id, version_id))
    except (PlanNotFoundError, VersionNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (PlanNotWorkingError, PlanNotReadyError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

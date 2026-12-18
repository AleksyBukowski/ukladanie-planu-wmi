"""Eksport planu do CSV i XLSX (FR-17).

TODO(FR-01/FR-02): po dodaniu logowania eksport ograniczyć do roli planisty.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.plan_export import ExportCheck, ExportRejected
from app.services import plan_export
from app.services.plan_export import PlanHasConflictsError
from app.services.plan_generation import PlanNotFoundError
from app.services.plan_versions import PlanNotReadyError
from app.services.tabular import TabularFormat

router = APIRouter(prefix="/plans/{plan_id}/export", tags=["eksport planu"])

_NOT_FOUND = {"description": "Wersja planu nie istnieje"}


@router.get(
    "/check",
    response_model=ExportCheck,
    responses={404: _NOT_FOUND, 409: {"description": "Plan nie ma jeszcze wyniku"}},
)
def check_export(plan_id: int, db: Session = Depends(get_db)) -> ExportCheck:
    """Sprawdza, czy plan można wyeksportować: lista kolizji twardych i ostrzeżenia."""
    try:
        return plan_export.check_export(db, plan_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PlanNotReadyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get(
    "",
    response_class=Response,
    responses={
        200: {
            "description": "Plik z planem",
            "content": {
                media_type.split(";")[0]: {"schema": {"type": "string", "format": "binary"}}
                for media_type in plan_export.MEDIA_TYPES.values()
            },
        },
        404: _NOT_FOUND,
        409: {
            "model": ExportRejected,
            "description": "Plan ma kolizje twarde (eksport zablokowany) albo nie ma wyniku",
        },
    },
)
def export_plan(
    plan_id: int,
    file_format: Annotated[TabularFormat, Query(alias="format")],
    db: Session = Depends(get_db),
) -> Response:
    """Pobiera plan jako plik CSV albo XLSX. Przy kolizjach twardych zwraca 409 z ich listą."""
    try:
        file = plan_export.export_plan(db, plan_id, file_format)
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (PlanNotReadyError, PlanHasConflictsError) as exc:
        conflicts = exc.conflicts if isinstance(exc, PlanHasConflictsError) else []
        body = ExportRejected(detail=str(exc), conflicts=conflicts)
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump())
    return Response(
        content=file.content,
        media_type=file.media_type,
        headers={"Content-Disposition": f'attachment; filename="{file.filename}"'},
    )

"""Ręczna edycja planu w siatce tygodniowej (FR-12, FR-13, FR-14).

TODO(FR-01/FR-02): po dodaniu logowania przenoszenie zajęć ograniczyć do roli planisty.
TODO(FR-15): zmiany trafiają bezpośrednio do edytowanej wersji planu; zapisywanie zmian jako
nowej wersji z opisem należy do zadania o wersjach planu.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.plan_editing import BoardEntry, MoveCheck, MoveRejected, MoveRequest, PlanBoard
from app.services import plan_editing
from app.services.plan_editing import (
    EntryNotFoundError,
    InvalidTargetError,
    MoveConflictError,
    PlanNotEditableError,
)
from app.services.plan_generation import PlanNotFoundError

router = APIRouter(prefix="/plans/{plan_id}", tags=["edycja planu"])

_ERRORS = {
    404: {"description": "Wersja planu albo jednostka zajęć nie istnieje"},
    422: {"description": "Blok siatki albo sala nie istnieje"},
}


@router.get("/board", response_model=PlanBoard, responses={404: _ERRORS[404]})
def get_board(plan_id: int, db: Session = Depends(get_db)) -> PlanBoard:
    """Plan do siatki tygodniowej: bloki, sale, grupy, prowadzący i wszystkie jednostki zajęć.

    Widok grupy, prowadzącego i sali (FR-12) filtruje te dane po stronie przeglądarki.
    """
    try:
        return plan_editing.get_board(db, plan_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post(
    "/entries/{entry_id}/check",
    response_model=MoveCheck,
    responses={**_ERRORS, 409: {"description": "Plan nie jest gotowy do edycji"}},
)
def check_move(
    plan_id: int, entry_id: int, request: MoveRequest, db: Session = Depends(get_db)
) -> MoveCheck:
    """Sprawdza przeniesienie zajęć bez zapisu (FR-13): kolizje twarde, ostrzeżenia miękkie
    i sale wolne w docelowym terminie (FR-14)."""
    try:
        return plan_editing.check_move(db, plan_id, entry_id, request)
    except (PlanNotFoundError, EntryNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except InvalidTargetError as exc:
        raise HTTPException(422, str(exc)) from exc
    except PlanNotEditableError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.put(
    "/entries/{entry_id}",
    response_model=BoardEntry,
    responses={
        **_ERRORS,
        409: {
            "model": MoveRejected,
            "description": "Zmiana spowodowałaby kolizje – nic nie zapisano",
        },
    },
)
def move_entry(
    plan_id: int, entry_id: int, request: MoveRequest, db: Session = Depends(get_db)
) -> BoardEntry | JSONResponse:
    """Przenosi zajęcia do bloku i sali. Przy kolizjach twardych zwraca 409 z ich listą."""
    try:
        return plan_editing.move_entry(db, plan_id, entry_id, request)
    except (PlanNotFoundError, EntryNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except InvalidTargetError as exc:
        raise HTTPException(422, str(exc)) from exc
    except PlanNotEditableError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except MoveConflictError as exc:
        body = MoveRejected(detail=str(exc), conflicts=exc.conflicts)
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump())

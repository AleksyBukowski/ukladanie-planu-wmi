"""Endpointy generowania planu (FR-11) i dostępności prowadzących (FR-08, FR-10).

TODO(FR-01/FR-02): po dodaniu logowania generowanie i zmiany ograniczyć do roli planisty.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.plans import PlanDetail, PlanGenerateRequest, PlanRead, TeacherAvailabilityEntry
from app.services import plan_generation
from app.services.plan_generation import (
    AvailabilityValidationError,
    PlanGenerationBusyError,
    PlanInputError,
    PlanNotFoundError,
    PlanReadOnlyError,
    PlanStillRunningError,
    TeacherNotFoundError,
)

router = APIRouter(tags=["generowanie planu"])

_PLAN_NOT_FOUND = {404: {"description": "Wersja planu nie istnieje"}}


@router.post(
    "/plans/generate",
    response_model=PlanRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        409: {"description": "Trwa inne generowanie"},
        422: {"description": "Brak siatki godzin lub danych wejściowych, zły limit czasu"},
    },
)
def generate_plan(
    background_tasks: BackgroundTasks,
    request: PlanGenerateRequest | None = None,
    db: Session = Depends(get_db),
) -> PlanRead:
    """Zleca wygenerowanie propozycji planu solverem CP-SAT w osobnym procesie.

    Odpowiada od razu (202) wersją planu w stanie `pending`; postęp sprawdza się przez
    `GET /api/plans/{id}`. Po zakończeniu wersja ma stan `completed` (z listą zajęć
    nieprzydzielonych) albo `failed` (z opisem w `message`).
    """
    request = request or PlanGenerateRequest()
    try:
        plan = plan_generation.start_generation(db, request.name, request.time_limit_seconds)
    except PlanInputError as exc:
        raise HTTPException(422, str(exc)) from exc
    except PlanGenerationBusyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    background_tasks.add_task(plan_generation.run_generation, plan.id)
    return PlanRead.model_validate(plan)


@router.get("/plans", response_model=list[PlanRead])
def list_plans(db: Session = Depends(get_db)) -> list[PlanRead]:
    """Wersje planu od najnowszej."""
    return [PlanRead.model_validate(plan) for plan in plan_generation.list_plans(db)]


@router.get("/plans/{plan_id}", response_model=PlanDetail, responses=_PLAN_NOT_FOUND)
def get_plan(plan_id: int, db: Session = Depends(get_db)) -> PlanDetail:
    """Status generowania, statystyki oraz zajęcia przydzielone i nieprzydzielone."""
    try:
        return plan_generation.get_plan_detail(db, plan_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.delete(
    "/plans/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **_PLAN_NOT_FOUND,
        409: {"description": "Plan jest w trakcie generowania albo to zapisana wersja"},
    },
)
def delete_plan(plan_id: int, db: Session = Depends(get_db)) -> Response:
    try:
        plan_generation.delete_plan(db, plan_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (PlanStillRunningError, PlanReadOnlyError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/teachers/{teacher_id}/availability",
    response_model=list[TeacherAvailabilityEntry],
    responses={404: {"description": "Prowadzący nie istnieje"}},
)
def get_teacher_availability(
    teacher_id: int, db: Session = Depends(get_db)
) -> list[TeacherAvailabilityEntry]:
    """Niedostępne (`unavailable`) i niepreferowane (`undesired`) bloki prowadzącego."""
    try:
        entries = plan_generation.get_teacher_availability(db, teacher_id)
    except TeacherNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [TeacherAvailabilityEntry.model_validate(e) for e in entries]


@router.put(
    "/teachers/{teacher_id}/availability",
    response_model=list[TeacherAvailabilityEntry],
    responses={
        404: {"description": "Prowadzący nie istnieje"},
        422: {"description": "Nieistniejący lub powtórzony blok siatki"},
    },
)
def replace_teacher_availability(
    teacher_id: int, entries: list[TeacherAvailabilityEntry], db: Session = Depends(get_db)
) -> list[TeacherAvailabilityEntry]:
    """Zastępuje listę niedostępnych i niepreferowanych bloków prowadzącego.

    Bloki nieuwzględnione na liście oznaczają pełną dostępność. Pusta lista czyści wpisy.
    """
    try:
        result = plan_generation.replace_teacher_availability(db, teacher_id, entries)
    except TeacherNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except AvailabilityValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return [TeacherAvailabilityEntry.model_validate(e) for e in result]

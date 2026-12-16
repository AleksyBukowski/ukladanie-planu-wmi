"""Endpointy ręcznej edycji zajęć – przypisań prowadzący–przedmiot–grupy (FR-04, FR-06).

TODO(FR-01/FR-02): po dodaniu logowania operacje zapisu ograniczyć do roli planisty.
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.input_data_errors import http_errors, responses
from app.db.session import get_db
from app.schemas.input_data import AssignmentCreate, AssignmentRead
from app.services import input_data

router = APIRouter(prefix="/assignments", tags=["zajęcia"])


@router.get("", response_model=list[AssignmentRead])
def list_assignments(db: Session = Depends(get_db)) -> list[AssignmentRead]:
    """Wszystkie zajęcia, posortowane po id."""
    return [AssignmentRead.model_validate(item) for item in input_data.list_assignments(db)]


@router.post(
    "", response_model=AssignmentRead, status_code=status.HTTP_201_CREATED, responses=responses(422)
)
def create_assignment(data: AssignmentCreate, db: Session = Depends(get_db)) -> AssignmentRead:
    """Dodaje zajęcia.

    Przedmiot, prowadzący i grupy muszą istnieć, a sala wymaganego typu musi pomieścić sumę
    grup (FR-07) – inaczej 422.
    """
    with http_errors():
        return AssignmentRead.model_validate(input_data.create_assignment(db, data))


@router.get("/{assignment_id}", response_model=AssignmentRead, responses=responses(404))
def get_assignment(assignment_id: int, db: Session = Depends(get_db)) -> AssignmentRead:
    with http_errors():
        return AssignmentRead.model_validate(input_data.get_assignment(db, assignment_id))


@router.put("/{assignment_id}", response_model=AssignmentRead, responses=responses(404, 422))
def update_assignment(
    assignment_id: int, data: AssignmentCreate, db: Session = Depends(get_db)
) -> AssignmentRead:
    """Zmienia zajęcia. Obowiązują te same reguły co przy tworzeniu."""
    with http_errors():
        return AssignmentRead.model_validate(input_data.update_assignment(db, assignment_id, data))


@router.delete("/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT, responses=responses(404))
def delete_assignment(assignment_id: int, db: Session = Depends(get_db)) -> Response:
    """Usuwa zajęcia (i ich przydziały w wersjach planu)."""
    with http_errors():
        input_data.delete_assignment(db, assignment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

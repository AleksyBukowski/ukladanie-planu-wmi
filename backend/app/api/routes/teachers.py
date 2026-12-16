"""Endpointy ręcznej edycji prowadzących (FR-06).

Dostępność prowadzących (`/teachers/{id}/availability`) obsługuje `plans.py`.

TODO(FR-01/FR-02): po dodaniu logowania operacje zapisu ograniczyć do roli planisty.
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.input_data_errors import http_errors, responses
from app.db.session import get_db
from app.schemas.input_data import TeacherCreate, TeacherRead
from app.services import input_data

router = APIRouter(prefix="/teachers", tags=["prowadzący"])


@router.get("", response_model=list[TeacherRead])
def list_teachers(db: Session = Depends(get_db)) -> list[TeacherRead]:
    """Wszyscy prowadzący, posortowani po nazwisku i imieniu."""
    return [TeacherRead.model_validate(item) for item in input_data.list_teachers(db)]


@router.post(
    "", response_model=TeacherRead, status_code=status.HTTP_201_CREATED, responses=responses(409)
)
def create_teacher(data: TeacherCreate, db: Session = Depends(get_db)) -> TeacherRead:
    """Dodaje prowadzącego. Identyfikator USOS, jeśli podany, musi być unikalny (409)."""
    with http_errors():
        return TeacherRead.model_validate(input_data.create_teacher(db, data))


@router.get("/{teacher_id}", response_model=TeacherRead, responses=responses(404))
def get_teacher(teacher_id: int, db: Session = Depends(get_db)) -> TeacherRead:
    with http_errors():
        return TeacherRead.model_validate(input_data.get_teacher(db, teacher_id))


@router.put("/{teacher_id}", response_model=TeacherRead, responses=responses(404, 409))
def update_teacher(
    teacher_id: int, data: TeacherCreate, db: Session = Depends(get_db)
) -> TeacherRead:
    """Zmienia dane prowadzącego."""
    with http_errors():
        return TeacherRead.model_validate(input_data.update_teacher(db, teacher_id, data))


@router.delete(
    "/{teacher_id}", status_code=status.HTTP_204_NO_CONTENT, responses=responses(404, 409)
)
def delete_teacher(teacher_id: int, db: Session = Depends(get_db)) -> Response:
    """Usuwa prowadzącego wraz z jego niedostępnościami.

    Prowadzącego, który ma zajęcia, nie można usunąć (409).
    """
    with http_errors():
        input_data.delete_teacher(db, teacher_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

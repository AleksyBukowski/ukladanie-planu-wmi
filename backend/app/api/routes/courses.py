"""Endpointy ręcznej edycji przedmiotów (FR-06).

TODO(FR-01/FR-02): po dodaniu logowania operacje zapisu ograniczyć do roli planisty.
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.input_data_errors import http_errors, responses
from app.db.session import get_db
from app.schemas.input_data import CourseCreate, CourseRead
from app.services import input_data

router = APIRouter(prefix="/courses", tags=["przedmioty"])


@router.get("", response_model=list[CourseRead])
def list_courses(db: Session = Depends(get_db)) -> list[CourseRead]:
    """Wszystkie przedmioty, posortowane po kodzie."""
    return [CourseRead.model_validate(item) for item in input_data.list_courses(db)]


@router.post(
    "", response_model=CourseRead, status_code=status.HTTP_201_CREATED, responses=responses(409)
)
def create_course(data: CourseCreate, db: Session = Depends(get_db)) -> CourseRead:
    """Dodaje przedmiot. Kod przedmiotu musi być unikalny (409)."""
    with http_errors():
        return CourseRead.model_validate(input_data.create_course(db, data))


@router.get("/{course_id}", response_model=CourseRead, responses=responses(404))
def get_course(course_id: int, db: Session = Depends(get_db)) -> CourseRead:
    with http_errors():
        return CourseRead.model_validate(input_data.get_course(db, course_id))


@router.put("/{course_id}", response_model=CourseRead, responses=responses(404, 409))
def update_course(course_id: int, data: CourseCreate, db: Session = Depends(get_db)) -> CourseRead:
    """Zmienia przedmiot."""
    with http_errors():
        return CourseRead.model_validate(input_data.update_course(db, course_id, data))


@router.delete(
    "/{course_id}", status_code=status.HTTP_204_NO_CONTENT, responses=responses(404, 409)
)
def delete_course(course_id: int, db: Session = Depends(get_db)) -> Response:
    """Usuwa przedmiot. Przedmiotu z przypisanymi zajęciami nie można usunąć (409)."""
    with http_errors():
        input_data.delete_course(db, course_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

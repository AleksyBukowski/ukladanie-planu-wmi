"""Endpointy ręcznej edycji sal (FR-06).

TODO(FR-01/FR-02): po dodaniu logowania operacje zapisu ograniczyć do roli planisty.
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.input_data_errors import http_errors, responses
from app.db.session import get_db
from app.schemas.input_data import RoomCreate, RoomRead
from app.services import input_data

router = APIRouter(prefix="/rooms", tags=["sale"])


@router.get("", response_model=list[RoomRead])
def list_rooms(db: Session = Depends(get_db)) -> list[RoomRead]:
    """Wszystkie sale, posortowane po kodzie."""
    return [RoomRead.model_validate(item) for item in input_data.list_rooms(db)]


@router.post(
    "", response_model=RoomRead, status_code=status.HTTP_201_CREATED, responses=responses(409)
)
def create_room(data: RoomCreate, db: Session = Depends(get_db)) -> RoomRead:
    """Dodaje salę. Kod sali musi być unikalny (409)."""
    with http_errors():
        return RoomRead.model_validate(input_data.create_room(db, data))


@router.get("/{room_id}", response_model=RoomRead, responses=responses(404))
def get_room(room_id: int, db: Session = Depends(get_db)) -> RoomRead:
    with http_errors():
        return RoomRead.model_validate(input_data.get_room(db, room_id))


@router.put("/{room_id}", response_model=RoomRead, responses=responses(404, 409))
def update_room(room_id: int, data: RoomCreate, db: Session = Depends(get_db)) -> RoomRead:
    """Zmienia salę.

    Odrzuca zmianę, po której istniejące zajęcia nie zmieściłyby się w żadnej sali (409).
    """
    with http_errors():
        return RoomRead.model_validate(input_data.update_room(db, room_id, data))


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT, responses=responses(404, 409))
def delete_room(room_id: int, db: Session = Depends(get_db)) -> Response:
    """Usuwa salę wraz z jej przydziałami w wersjach planu.

    Odrzuca usunięcie, po którym zajęcia nie zmieściłyby się w żadnej sali (409).
    """
    with http_errors():
        input_data.delete_room(db, room_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

"""Endpointy ręcznej edycji grup studenckich (FR-06).

TODO(FR-01/FR-02): po dodaniu logowania operacje zapisu ograniczyć do roli planisty.
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.input_data_errors import http_errors, responses
from app.db.session import get_db
from app.schemas.input_data import GroupCreate, GroupRead
from app.services import input_data

router = APIRouter(prefix="/groups", tags=["grupy"])


@router.get("", response_model=list[GroupRead])
def list_groups(db: Session = Depends(get_db)) -> list[GroupRead]:
    """Wszystkie grupy, posortowane po kodzie."""
    return [GroupRead.model_validate(item) for item in input_data.list_groups(db)]


@router.post(
    "", response_model=GroupRead, status_code=status.HTTP_201_CREATED, responses=responses(409)
)
def create_group(data: GroupCreate, db: Session = Depends(get_db)) -> GroupRead:
    """Dodaje grupę. Kod grupy musi być unikalny (409)."""
    with http_errors():
        return GroupRead.model_validate(input_data.create_group(db, data))


@router.get("/{group_id}", response_model=GroupRead, responses=responses(404))
def get_group(group_id: int, db: Session = Depends(get_db)) -> GroupRead:
    with http_errors():
        return GroupRead.model_validate(input_data.get_group(db, group_id))


@router.put("/{group_id}", response_model=GroupRead, responses=responses(404, 409))
def update_group(group_id: int, data: GroupCreate, db: Session = Depends(get_db)) -> GroupRead:
    """Zmienia grupę.

    Odrzuca zmianę liczebności, po której zajęcia grupy nie zmieściłyby się w żadnej sali (409).
    """
    with http_errors():
        return GroupRead.model_validate(input_data.update_group(db, group_id, data))


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT, responses=responses(404, 409))
def delete_group(group_id: int, db: Session = Depends(get_db)) -> Response:
    """Usuwa grupę. Grupy przypisanej do zajęć nie można usunąć (409)."""
    with http_errors():
        input_data.delete_group(db, group_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

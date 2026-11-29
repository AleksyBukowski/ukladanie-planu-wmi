"""Endpoint atomowego importu danych wejściowych."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.imports import DataImportResult, ImportErrorResponse
from app.services.data_import import (
    DataImportConflictError,
    DataImportValidationError,
    import_data_bundle,
)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024

router = APIRouter(prefix="/imports", tags=["import danych"])
_IMPORT_ERRORS = {
    422: {"model": ImportErrorResponse, "description": "Błędy danych – nic nie zapisano"},
    413: {"description": "Plik jest za duży"},
    409: {"description": "Konflikt podczas zapisu"},
}


@router.post("", response_model=DataImportResult, responses=_IMPORT_ERRORS)
def import_bundle(
    rooms: UploadFile | None = File(default=None),
    groups: UploadFile | None = File(default=None),
    courses: UploadFile | None = File(default=None),
    teachers: UploadFile | None = File(default=None),
    assignments: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
) -> DataImportResult | JSONResponse:
    """Waliduje komplet pięciu plików CSV/XLSX i zastępuje nimi dane wejściowe w transakcji."""
    uploaded_files = {
        "rooms": rooms,
        "groups": groups,
        "courses": courses,
        "teachers": teachers,
        "assignments": assignments,
    }
    uploads = {
        name: _read_upload(file) for name, file in uploaded_files.items() if file is not None
    }
    try:
        return DataImportResult(**import_data_bundle(db, uploads))
    except DataImportValidationError as exc:
        body = ImportErrorResponse(detail=exc.message, errors=exc.issues)
        return JSONResponse(status_code=422, content=body.model_dump())
    except DataImportConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _read_upload(file: UploadFile) -> tuple[bytes, str | None]:
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                "Plik jest za duży – maksymalny rozmiar to "
                f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
            ),
        )
    return content, file.filename

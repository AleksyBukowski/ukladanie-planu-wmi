"""Wspólna obsługa błędów endpointów ręcznej edycji danych wejściowych (FR-06)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException, status

from app.services.input_data import (
    RecordConflictError,
    RecordNotFoundError,
    RecordValidationError,
)


@contextmanager
def http_errors() -> Iterator[None]:
    """Zamienia wyjątki serwisu na odpowiedzi 404 / 409 / 422 z komunikatem w `detail`."""
    try:
        yield
    except RecordNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except RecordConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except RecordValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


def responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Opisy kodów błędów do dokumentacji OpenAPI."""
    descriptions = {
        404: "Rekord nie istnieje",
        409: "Konflikt: zduplikowany kod, rekord używany w zajęciach albo zajęcia straciłyby salę",
        422: "Niepoprawne dane: nieistniejący przedmiot, prowadzący lub grupa, brak sali",
    }
    return {code: {"description": descriptions[code]} for code in codes}

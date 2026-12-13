"""Główny router API – tu rejestrujemy routery poszczególnych modułów.

Nowy moduł: utwórz `app/api/routes/<nazwa>.py` z `router = APIRouter(prefix="/<nazwa>")`
i dodaj go poniżej.
"""

from fastapi import APIRouter

from app.api.routes import (
    assignments,
    courses,
    groups,
    health,
    imports,
    plans,
    rooms,
    teachers,
    time_slots,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(imports.router)
api_router.include_router(plans.router)
api_router.include_router(time_slots.router)
api_router.include_router(rooms.router)
api_router.include_router(groups.router)
api_router.include_router(teachers.router)
api_router.include_router(courses.router)
api_router.include_router(assignments.router)

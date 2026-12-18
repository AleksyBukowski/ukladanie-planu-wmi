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
    plan_editing,
    plan_export,
    plan_versions,
    plans,
    public_plan,
    rooms,
    teachers,
    time_slots,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(imports.router)
api_router.include_router(plans.router)
api_router.include_router(plan_editing.router)
api_router.include_router(plan_export.router)
api_router.include_router(plan_versions.router)
api_router.include_router(public_plan.router)
api_router.include_router(time_slots.router)
api_router.include_router(rooms.router)
api_router.include_router(groups.router)
api_router.include_router(teachers.router)
api_router.include_router(courses.router)
api_router.include_router(assignments.router)

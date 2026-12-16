"""Wszystkie modele ORM.

Każdy nowy plik z modelami trzeba zaimportować tutaj – inaczej `Base.metadata.create_all`
nie utworzy jego tabel.
"""

from app.models.domain import (
    Assignment,
    AssignmentGroup,
    ClassType,
    Course,
    Room,
    RoomType,
    StudentGroup,
    Teacher,
    TimeSlot,
    WeekType,
)
from app.models.planning import (
    AvailabilityKind,
    PlanEntry,
    PlanKind,
    PlanStatus,
    PlanVersion,
    PublishedPlan,
    TeacherAvailability,
)

__all__ = [
    "Assignment",
    "AssignmentGroup",
    "AvailabilityKind",
    "ClassType",
    "Course",
    "PlanEntry",
    "PlanKind",
    "PlanStatus",
    "PlanVersion",
    "PublishedPlan",
    "Room",
    "RoomType",
    "StudentGroup",
    "Teacher",
    "TeacherAvailability",
    "TimeSlot",
    "WeekType",
]

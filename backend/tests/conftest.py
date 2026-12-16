import os

# Lokalnie testy działają na SQLite w pamięci – nie trzeba stawiać PostgreSQL.
# W CI zmienna DATABASE_URL wskazuje na prawdziwy PostgreSQL (usługa w GitHub Actions).
# Musi być ustawiona PRZED importem aplikacji, bo silnik bazy tworzony jest przy imporcie.
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")

from collections.abc import Iterator  # noqa: E402
from datetime import time  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Assignment,
    ClassType,
    Course,
    PlanEntry,
    PlanStatus,
    PlanVersion,
    Room,
    RoomType,
    StudentGroup,
    Teacher,
    TimeSlot,
)


@pytest.fixture(autouse=True)
def _clean_database() -> Iterator[None]:
    """Każdy test dostaje pustą bazę."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def make_assignment(course, teacher, groups, class_type, room_type) -> Assignment:
    return Assignment(
        course=course,
        teacher=teacher,
        groups=groups,
        class_type=class_type,
        required_room_type=room_type,
        units_per_week=1,
    )


@pytest.fixture
def plan(db: Session) -> dict[str, int]:
    """Gotowy plan bez kolizji:

    e1  ASD ćwiczenia  Nowak      INF-2A  pon 08:00  A1.12
    e2  BD  ćwiczenia  Zieliński  INF-2B  pon 10:00  A1.12
    e3  SO  lab        Zieliński  INF-2A  wt  08:00  L2.03
    e4  WDI ćwiczenia  Nowak      INF-2B  – nieprzydzielone –
    """
    mon8 = TimeSlot(day_of_week=0, start_time=time(8), end_time=time(9, 30))
    mon10 = TimeSlot(day_of_week=0, start_time=time(10), end_time=time(11, 30))
    mon9 = TimeSlot(day_of_week=0, start_time=time(9), end_time=time(10, 30))  # nachodzi na oba
    tue8 = TimeSlot(day_of_week=1, start_time=time(8), end_time=time(9, 30))
    a112 = Room(code="A1.12", capacity=30, room_type=RoomType.CLASSROOM)
    a113 = Room(code="A1.13", capacity=32, room_type=RoomType.CLASSROOM)
    a201 = Room(code="A2.01", capacity=20, room_type=RoomType.CLASSROOM)
    l203 = Room(code="L2.03", capacity=30, room_type=RoomType.LAB)
    inf2a = StudentGroup(code="INF-2A", name="Inf 2A", size=28)
    inf2b = StudentGroup(code="INF-2B", name="Inf 2B", size=25)
    nowak = Teacher(title="dr", first_name="Anna", last_name="Nowak")
    zielinski = Teacher(title="dr", first_name="Piotr", last_name="Zieliński")
    asd = make_assignment(
        Course(code="ASD", name="Algorytmy"),
        nowak,
        [inf2a],
        ClassType.EXERCISES,
        RoomType.CLASSROOM,
    )
    bd = make_assignment(
        Course(code="BD", name="Bazy danych"),
        zielinski,
        [inf2b],
        ClassType.EXERCISES,
        RoomType.CLASSROOM,
    )
    so = make_assignment(
        Course(code="SO", name="Systemy operacyjne"),
        zielinski,
        [inf2a],
        ClassType.LAB,
        RoomType.LAB,
    )
    wdi = make_assignment(
        Course(code="WDI", name="Wstęp do informatyki"),
        nowak,
        [inf2b],
        ClassType.EXERCISES,
        RoomType.CLASSROOM,
    )
    version = PlanVersion(
        name="Test",
        status=PlanStatus.COMPLETED,
        time_limit_seconds=10,
        scheduled_count=3,
        unscheduled_count=1,
    )
    db.add_all([mon8, mon10, mon9, tue8, a112, a113, a201, l203, asd, bd, so, wdi, version])
    db.flush()
    entries = {
        "e1": PlanEntry(plan=version, assignment_id=asd.id, time_slot_id=mon8.id, room_id=a112.id),
        "e2": PlanEntry(plan=version, assignment_id=bd.id, time_slot_id=mon10.id, room_id=a112.id),
        "e3": PlanEntry(plan=version, assignment_id=so.id, time_slot_id=tue8.id, room_id=l203.id),
        "e4": PlanEntry(plan=version, assignment_id=wdi.id, reason="Brak wolnej sali."),
    }
    db.add_all(entries.values())
    db.commit()
    ids = {name: obj.id for name, obj in entries.items()}
    ids.update(
        plan=version.id,
        mon8=mon8.id,
        mon10=mon10.id,
        mon9=mon9.id,
        tue8=tue8.id,
        a112=a112.id,
        a113=a113.id,
        a201=a201.id,
        l203=l203.id,
        nowak=nowak.id,
    )
    return ids

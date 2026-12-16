"""Silnik bazy danych i sesje SQLAlchemy."""

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings

settings = get_settings()

if settings.is_sqlite:
    if ":memory:" in settings.database_url:
        # Testy: baza w pamięci istnieje tylko w ramach połączenia – wszyscy dzielą jedno.
        engine = create_engine(
            settings.database_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        # Plik SQLite (scripts/start-local): każdy wątek dostaje własne połączenie z puli.
        # Jedno wspólne połączenie dla równoległych żądań psuje wyniki zapytań.
        engine = create_engine(
            settings.database_url,
            connect_args={"check_same_thread": False, "timeout": 30},
        )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        # SQLite domyślnie nie wymusza FK/ON DELETE CASCADE bez tego pragmatu.
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

else:
    engine = create_engine(settings.database_url, pool_pre_ping=True)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Zależność FastAPI: jedna sesja na żądanie HTTP."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

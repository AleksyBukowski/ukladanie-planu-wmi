"""Konfiguracja aplikacji wczytywana ze zmiennych środowiskowych (NFR-06)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://plan:plan@localhost:5432/plan"
    secret_key: str = "change-me-in-production"
    usos_base_url: str = "http://localhost:8001"

    # Solver planu (FR-10, FR-11, NFR-02). Limit czasu można podać przy każdym uruchomieniu,
    # w granicach [solver_min_time_limit_seconds, solver_max_time_limit_seconds].
    solver_default_time_limit_seconds: int = 120
    solver_min_time_limit_seconds: int = 5
    solver_max_time_limit_seconds: int = 600  # 10 minut – NFR-02
    solver_workers: int = 8  # wątki CP-SAT w procesie solvera
    # Wagi funkcji celu: kara za nieprzydzieloną jednostkę zajęć musi znacznie przewyższać
    # kary miękkie, żeby solver nigdy nie „oszczędzał” okienek kosztem nieprzydzielenia zajęć.
    solver_weight_unscheduled: int = 1000
    solver_weight_student_gap: int = 10
    solver_weight_undesired_slot: int = 5

    # Prefiks wszystkich endpointów – frontend i reverse proxy kierują /api/* do backendu.
    api_prefix: str = "/api"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()

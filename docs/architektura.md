# Architektura (D-04, wersja wstępna)

## Kontenery (C4, poziom II)

```mermaid
flowchart LR
    user["Planista / Recenzent / Student<br/>(przeglądarka)"]

    subgraph compose["Docker Compose"]
        fe["frontend<br/>React + Mantine<br/>(dev: Vite · prod: nginx)"]
        be["backend<br/>FastAPI + SQLAlchemy<br/>solver OR-Tools"]
        db[("db<br/>PostgreSQL 16")]
        usos["mock-usos<br/>eksport USOS<br/>(tylko odczyt)"]
    end

    files[/"data/usos-export/<br/>CSV/XLSX (syntetyczne)"/]

    user -->|HTTPS| fe
    fe -->|"/api/* (proxy)"| be
    be -->|SQL| db
    be -->|"HTTP GET (odczyt)"| usos
    usos --- files
```

- Frontend wywołuje wyłącznie względne ścieżki `/api/*`; w dev przekierowuje je Vite,
  w produkcji nginx. Dzięki temu nie potrzebujemy CORS ani konfiguracji adresu API.
- Prawdziwe USOS API jest poza zakresem MVP. `mock-usos` udaje źródło eksportu – backend
  może pobrać z niego plik i przekazać go temu samemu parserowi co ręczny upload (FR-04).
- Solver działa w backendzie, w osobnym procesie z limitem czasu (FR-11) – model i przebieg
  generowania: [`model-optymalizacyjny.md`](model-optymalizacyjny.md) (D-05).

## Model danych (stan początkowy)

```mermaid
erDiagram
    COURSE ||--o{ ASSIGNMENT : "dotyczy"
    TEACHER ||--o{ ASSIGNMENT : "prowadzi"
    ASSIGNMENT ||--o{ ASSIGNMENT_GROUP : "obejmuje"
    STUDENT_GROUP ||--o{ ASSIGNMENT_GROUP : "uczestniczy"
    TEACHER ||--o{ TEACHER_AVAILABILITY : "zgłasza"
    TIME_SLOT ||--o{ TEACHER_AVAILABILITY : "dotyczy"
    PLAN_VERSION ||--o{ PLAN_ENTRY : "zawiera"
    PLAN_VERSION |o--o{ PLAN_VERSION : "zapisane wersje (source_plan_id)"
    ASSIGNMENT ||--o{ PLAN_ENTRY : "jednostka zajęć"
    TIME_SLOT |o--o{ PLAN_ENTRY : "termin"
    ROOM |o--o{ PLAN_ENTRY : "sala"

    TIME_SLOT {
        int id PK
        int day_of_week "0 = pon, NOT NULL"
        time start_time "NOT NULL"
        time end_time "NOT NULL"
        enum week_type "all | odd | even"
    }
    ROOM {
        int id PK
        string code UK "NOT NULL"
        int capacity "NOT NULL"
        enum room_type "lecture_hall | classroom | lab"
    }
    STUDENT_GROUP {
        int id PK
        string code UK "NOT NULL"
        string name "NOT NULL"
        int size "NOT NULL"
    }
    TEACHER {
        int id PK
        string external_id UK "id z USOS"
        string title
        string first_name "NOT NULL"
        string last_name "NOT NULL"
    }
    COURSE {
        int id PK
        string code UK "NOT NULL"
        string name "NOT NULL"
    }
    ASSIGNMENT {
        int id PK
        int course_id FK "NOT NULL"
        int teacher_id FK "NOT NULL"
        enum class_type "lecture | exercises | lab"
        enum required_room_type "lecture_hall | classroom | lab"
        int units_per_week "NOT NULL"
    }
    ASSIGNMENT_GROUP {
        int assignment_id PK, FK
        int group_id PK, FK
    }
    TEACHER_AVAILABILITY {
        int teacher_id PK, FK
        int time_slot_id PK, FK
        enum kind "unavailable | undesired"
    }
    PLAN_VERSION {
        int id PK
        string name "NOT NULL"
        enum status "pending | running | completed | failed"
        int time_limit_seconds "NOT NULL"
        datetime created_at
        string solver_status "OPTIMAL | FEASIBLE | …"
        int scheduled_count
        int unscheduled_count
        int student_gaps
        enum kind "working | snapshot"
        int source_plan_id FK "snapshot → plan roboczy"
        int version_number "v1, v2…"
        string description "opis wersji"
        bool sealed "true = niemodyfikowalna"
        bool has_unsaved_changes
    }
    PLAN_ENTRY {
        int id PK
        int plan_id FK "NOT NULL"
        int assignment_id FK "NOT NULL"
        int time_slot_id FK "NULL = nieprzydzielone"
        int room_id FK "NULL = nieprzydzielone"
        string reason "przyczyna nieprzydzielenia"
    }
```

Kod: [`backend/app/models/domain.py`](../backend/app/models/domain.py) (dane wejściowe),
[`backend/app/models/planning.py`](../backend/app/models/planning.py) (dostępność, wersje planu).

Niedostępności i niepreferowane godziny prowadzących (FR-08, FR-10) oraz wersje planu z
przydziałami zajęć do terminów i sal (FR-11) dodano w SCRUM-8 – opis w
[`model-optymalizacyjny.md`](model-optymalizacyjny.md). Przydziały odwołują się do danych
wejściowych z `ON DELETE CASCADE`, więc zmiana danych lub siatki wymaga ponownego generowania.

**Ręczna edycja i wersje planu (US-05, US-07).** Wynik solvera to *plan roboczy*
(`kind = working`), który planista poprawia w siatce (`/api/plans/{id}/board`, sprawdzanie
kolizji i przenoszenie zajęć). *Zapisana wersja* (`kind = snapshot`) to kopia przydziałów planu
roboczego z numerem, opisem i czasem zapisu; v1 powstaje automatycznie po wygenerowaniu.
Po zapisie wersja jest pieczętowana (`sealed`), a triggery w bazie (SQLite i PostgreSQL)
blokują każdą zmianę jej danych (NFR-05). Przywrócenie kopiuje przydziały wersji do planu
roboczego. Kod: `services/plan_editing.py`, `services/plan_versions.py`.

**Eksport planu (US-09, FR-17).** `GET /api/plans/{id}/export?format=csv|xlsx` zwraca plik z planem
roboczym albo zapisaną wersją. Przed każdym eksportem cały plan jest sprawdzany tymi samymi
regułami co ręczna edycja (`find_plan_conflicts`); przy co najmniej jednej kolizji twardej
odpowiedzią jest `409` z listą kolizji. `GET /api/plans/{id}/export/check` zwraca sam wynik
kontroli. Format plików: [`format-eksportu.md`](format-eksportu.md).
Kod: `services/plan_export.py`.

Do dodania w kolejnych zadaniach: użytkownicy i role (FR-01, FR-02), uwagi recenzentów (FR-16).

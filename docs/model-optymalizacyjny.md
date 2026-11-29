# Model optymalizacyjny (D-05)

| | |
| --- | --- |
| **Wersja** | 1.0 (29.11.2026) |
| **Wymagania** | FR-07, FR-08, FR-10, FR-11, NFR-02, P-03 |
| **Kod** | [`backend/app/solver/model.py`](../backend/app/solver/model.py) (model), [`runner.py`](../backend/app/solver/runner.py) (osobny proces), [`backend/app/services/plan_generation.py`](../backend/app/services/plan_generation.py) (dane i zapis) |
| **Testy** | `backend/tests/test_solver_model.py`, `backend/tests/test_plans_api.py` |

Dokument opisuje, jak system układa propozycję planu: co jest na wejściu, jakie ograniczenia
muszą być spełnione, co solver optymalizuje i jak traktuje zajęcia, których nie da się ułożyć.
Solver to Google OR-Tools CP-SAT (P-03).

## 1. Dane wejściowe

| Dane | Źródło | Znaczenie dla modelu |
| --- | --- | --- |
| Bloki siatki godzin | `time_slots` (FR-03) | jedyne dozwolone terminy zajęć; dzień, godziny, tydzień (`all`/`odd`/`even`) |
| Sale | `rooms` | pojemność i typ (`lecture_hall`, `classroom`, `lab`) |
| Zajęcia (przypisania) | `assignments` + `assignment_groups` | prowadzący, grupy (zajęcia łączone), wymagany typ sali, `units_per_week` |
| Grupy | `student_groups` | liczebność – przy zajęciach łączonych sumowana |
| Dostępność prowadzących | `teacher_availability` | `unavailable` – twarde (FR-08), `undesired` – miękkie (FR-10) |

Jednostka zajęć to jeden blok siatki: `units_per_week = 2` oznacza dwa **różne** bloki w tygodniu.
Solver dostaje migawkę danych z chwili uruchomienia – późniejsze zmiany nie wpływają na wynik.

## 2. Zmienne decyzyjne

| Zmienna | Dziedzina | Znaczenie |
| --- | --- | --- |
| `y[a, t]` | {0, 1} | zajęcia `a` odbywają się w bloku `t` |
| `u[a]` | 0 … `units_per_week(a)` | liczba jednostek zajęć `a`, których nie przydzielono |

Zmienne `y[a, t]` powstają tylko dla bloków, w których prowadzący zajęć `a` **nie** jest
niedostępny – w ten sposób niedostępność jest spełniona z definicji. Zajęcia, dla których nie ma
żadnej sali wymaganego typu i wystarczającej pojemności, nie dostają zmiennych wcale i od razu
trafiają na listę nieprzydzielonych.

**Sala nie jest zmienną modelu** – patrz punkt 3.4 i 5.

## 3. Ograniczenia twarde (FR-07, FR-08)

### 3.1 Liczba jednostek

Dla każdych zajęć `a`: `Σ_t y[a, t] + u[a] = units_per_week(a)`.

### 3.2 Kolizje w czasie

Dwa bloki **kolidują**, gdy są tego samego dnia, ich godziny na siebie nachodzą, a tygodnie są
zgodne (`all` koliduje ze wszystkim, `odd` nie koliduje z `even`). Model wyznacza maksymalne
zbiory wzajemnie kolidujących bloków (*kliki*): przedziały na osi czasu, które parami na siebie
nachodzą, mają punkt wspólny, więc wystarczy sprawdzić początki bloków – w każdym powstają
dwie kliki: `{all + odd}` i `{all + even}`. Siatka godzin nie pozwala na nachodzące bloki tego
samego dnia (FR-03), więc w praktyce każda klika to jeden blok, ale model jest poprawny także
dla siatki z blokami dwutygodniowymi.

Dla każdej kliki `K`:

- **prowadzący** `p`: `Σ_{a prowadzi p} Σ_{t ∈ K} y[a, t] ≤ 1`,
- **grupa** `g`: `Σ_{a obejmuje g} Σ_{t ∈ K} y[a, t] ≤ 1` (zajęcia łączone liczą się dla każdej
  ze swoich grup).

### 3.3 Niedostępność prowadzących (FR-08)

Spełniona przez konstrukcję (brak zmiennych `y[a, t]` dla niedostępnych bloków).

### 3.4 Sale: typ, pojemność i kolizje sal

Zajęcia `a` mogą odbyć się w sali `r`, gdy `typ(r) = wymagany_typ(a)` i
`pojemność(r) ≥ liczebność(a)` (suma grup przy zajęciach łączonych).

Zamiast zmiennych `x[a, t, r]` model korzysta z obserwacji: dla ustalonego typu sali zbiory
pasujących sal są **zagnieżdżone** – sala, która mieści 40 osób, mieści też 30. Z twierdzenia
Halla przydział sal w bloku istnieje wtedy i tylko wtedy, gdy dla każdego typu sali `T` i progu
`n` (każdej występującej liczebności):

```
Σ_{a: typ T, liczebność(a) ≥ n} Σ_{t ∈ K} y[a, t]  ≤  |{ r : typ(r) = T, pojemność(r) ≥ n }|
```

Model zawiera tylko te nierówności, które mogą zostać naruszone (gdy zajęć wymagających `≥ n`
miejsc jest więcej niż takich sal). Dla zbioru referencyjnego daje to ok. 21 tys. zmiennych
zamiast ok. 200 tys. w wariancie `x[a, t, r]`, co skraca czas rozwiązania wielokrotnie.
Konkretne sale dobiera potem algorytm z punktu 5.

## 4. Funkcja celu (FR-10, FR-11)

```
min  W_u · Σ_a u[a]  +  W_g · Σ okienka  +  W_n · Σ zajęcia w niepreferowanych blokach
```

| Składnik | Waga (domyślna) | Zmienna środowiskowa |
| --- | --- | --- |
| nieprzydzielona jednostka zajęć | `W_u = 1000` | `SOLVER_WEIGHT_UNSCHEDULED` |
| okienko w planie grupy | `W_g = 10` | `SOLVER_WEIGHT_STUDENT_GAP` |
| zajęcia w niepreferowanym bloku prowadzącego | `W_n = 5` | `SOLVER_WEIGHT_UNDESIRED_SLOT` |

Kara za nieprzydzielenie znacznie przewyższa kary miękkie, więc solver nie „oszczędza” okienek
kosztem pomijania zajęć. Zajęcia nieprzydzielone są dopuszczalne (nie powodują braku
rozwiązania), dzięki czemu przy danych niewykonalnych planista dostaje najlepszy możliwy plan
oraz **listę zajęć, których nie udało się przydzielić** (FR-11), zamiast samego komunikatu
„brak rozwiązania”.

### 4.1 Okienka studentów

Okienko grupy `g` to wolny blok między jej zajęciami tego samego dnia. Dla bloków dnia
uporządkowanych po godzinie rozpoczęcia i zajętości `o[g, i] = Σ_{a obejmuje g} y[a, t_i]`:

```
before[i] ≥ before[i−1],  before[i] ≥ o[g, i−1]      (zajęcia wcześniej tego dnia)
after[i]  ≥ after[i+1],   after[i]  ≥ o[g, i+1]      (zajęcia później tego dnia)
gap[i]    ≥ before[i] + after[i] − 1 − o[g, i]
```

Zmienne są tylko ograniczone od dołu – minimalizacja celu sprowadza je do dokładnych wartości.
Okienko dłuższe niż jeden blok liczy się jako tyle okienek, ile bloków obejmuje.

### 4.2 Niepreferowane godziny prowadzących

Suma `y[a, t]` po parach (zajęcia, blok), w których prowadzący oznaczył blok jako `undesired`.

## 5. Przydział sal

Po rozwiązaniu, w każdym bloku zajęcia sortowane są od największej liczebności, a każde dostaje
**najmniejszą wolną salę** wymaganego typu, która je mieści. Dla zbiorów zagnieżdżonych, przy
spełnionych nierównościach z punktu 3.4, ten algorytm zawsze znajduje przydział (argument
wymiany). Przy nachodzących blokach sala zajęta w bloku kolidującym jest pomijana; gdyby mimo
to zabrakło sali, jednostka trafia na listę nieprzydzielonych zamiast łamać ograniczenie.

## 6. Zabezpieczenie wyniku

Przed zapisem plan jest sprawdzany **niezależnie od modelu** funkcją `find_violations`
(typ i pojemność sali, niedostępność, kolizje sali, prowadzącego i grupy, liczba jednostek).
Plan z jakimkolwiek naruszeniem nie jest zapisywany – wersja dostaje status `failed`.
Dodatkowo baza ma ograniczenie unikalności `(plan_id, time_slot_id, room_id)`.

## 7. Uruchamianie (FR-11, NFR-02)

1. `POST /api/plans/generate` sprawdza, czy są siatka godzin i przypisania, tworzy wersję planu
   w stanie `pending` i odpowiada od razu (`202`). Naraz może działać jedno generowanie (`409`).
2. W tle backend buduje migawkę danych i uruchamia solver **w osobnym procesie** (`spawn`).
   CP-SAT przestrzega limitu `max_time_in_seconds`; jeśli proces nie odpowie w ciągu limitu
   + 60 s marginesu, jest zabijany, a wersja dostaje stan `failed`.
3. Wynik jest weryfikowany (punkt 6) i zapisywany jako `plan_entries`: przydzielone jednostki
   z blokiem i salą, nieprzydzielone z przyczyną. Wersja dostaje stan `completed`.
4. Generowania przerwane restartem serwera są przy starcie oznaczane jako `failed`.

| Parametr | Domyślnie | Zmienna środowiskowa |
| --- | --- | --- |
| limit czasu (gdy nie podano w żądaniu) | 120 s | `SOLVER_DEFAULT_TIME_LIMIT_SECONDS` |
| dopuszczalny zakres limitu | 5–600 s | `SOLVER_MIN_TIME_LIMIT_SECONDS`, `SOLVER_MAX_TIME_LIMIT_SECONDS` |
| wątki CP-SAT | 8 | `SOLVER_WORKERS` |

Status solvera w wyniku: `OPTIMAL` – optimum udowodnione; `FEASIBLE` – najlepszy plan znaleziony
w limicie czasu (zawsze spełnia ograniczenia twarde, może mieć więcej okienek); `UNKNOWN` – nie
znaleziono żadnego planu w limicie (wersja `failed`, należy zwiększyć limit).

### Przyczyny nieprzydzielenia

| Przyczyna | Kiedy |
| --- | --- |
| Brak sali typu *T* mieszczącej *N* osób. | żadna sala nie spełnia typu i pojemności – niezależnie od reszty planu |
| Prowadzący jest dostępny w zbyt małej liczbie bloków siatki. | `units_per_week` > liczba bloków, w których prowadzący jest dostępny |
| Siatka godzin jest pusta. | brak bloków |
| Nie znaleziono terminu bez kolizji sali, prowadzącego lub grupy w limicie czasu solvera. | pozostałe przypadki – zbyt mało wolnych terminów, sal albo zbyt krótki limit |

## 8. API

| Metoda i ścieżka | Opis |
| --- | --- |
| `POST /api/plans/generate` | `{ name?, time_limit_seconds? }` → `202` wersja planu w stanie `pending` |
| `GET /api/plans` | wersje planu od najnowszej, ze statusem i statystykami |
| `GET /api/plans/{id}` | status, statystyki, `scheduled[]` (termin, sala, zajęcia) i `unscheduled[]` (zajęcia, liczba jednostek, przyczyna) |
| `DELETE /api/plans/{id}` | usuwa wersję (`409`, gdy trwa generowanie) |
| `GET/PUT /api/teachers/{id}/availability` | lista `{ time_slot_id, kind }`; `PUT` zastępuje wszystkie wpisy prowadzącego |

Widok w aplikacji: **Planowanie → Generowanie planu** (`/generowanie`).

## 9. Wyniki dla zbioru referencyjnego (NFR-02)

Zbiór D-10 (`data/usos-export/`: 30 sal, 48 grup, 100 prowadzących, 600 jednostek zajęć),
siatka 5 dni × 7 bloków po 90 minut, 8 wątków, laptop deweloperski:

| Limit czasu | Status | Przydzielone | Okienka | Czas |
| --- | --- | --- | --- | --- |
| 10 s | FEASIBLE | 600 / 600 | 157 | 10 s |
| 60 s | OPTIMAL | 600 / 600 | 0 | 7–37 s |

Wynik w każdym przypadku spełnia wszystkie ograniczenia twarde (`find_violations` = 0).
Wymóg NFR-02 (≤ 10 minut) jest spełniony z dużym zapasem.

## 10. Ograniczenia i dalszy rozwój

- Okienka liczone są w obrębie dnia bez rozróżniania tygodni nieparzystych i parzystych.
- Model nie rozkłada jednostek tych samych zajęć na różne dni ani nie minimalizuje okienek
  prowadzących – można dodać jako kolejne składniki celu.
- Dostępność prowadzących ustawia się przez API (`PUT /api/teachers/{id}/availability`);
  edycja w siatce na ekranie *Prowadzący* jest planowana razem z widokiem CRUD (FR-06, FR-08).
- Zmiana danych wejściowych lub siatki usuwa zależne przydziały (`ON DELETE CASCADE`) – po takiej
  zmianie plan należy wygenerować ponownie. Ręczna korekta i wersjonowanie: FR-12–FR-15.

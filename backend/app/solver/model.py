"""Model optymalizacyjny układania planu (OR-Tools CP-SAT) – opis w `docs/model-optymalizacyjny.md`.

Moduł nie zna bazy danych ani HTTP: dostaje `Problem` (proste, serializowalne dataclassy)
i zwraca `Solution`. Dzięki temu można go uruchomić w osobnym procesie (`app.solver.runner`)
i testować bez bazy.

Zmienne decyzyjne:
- `y[a, t]` – czy zajęcia `a` odbywają się w bloku `t` (najwyżej raz w danym bloku, więc
  `units_per_week = 2` oznacza dwa różne bloki),
- `u[a]` – ile jednostek zajęć `a` pozostaje nieprzydzielonych.

Sala nie jest zmienną modelu. Zbiory sal pasujących do zajęć danego typu są zagnieżdżone
(sala o większej pojemności pasuje do wszystkiego, do czego pasuje mniejsza), więc z
twierdzenia Halla przydział sal w bloku istnieje wtedy i tylko wtedy, gdy dla każdego typu
sali i progu liczebności `n` liczba zajęć wymagających ≥ n miejsc nie przekracza liczby sal
o pojemności ≥ n. Model wymusza te nierówności, a konkretne sale dobiera potem algorytm
zachłanny (`_assign_rooms`). To kilkadziesiąt razy mniej zmiennych niż wariant `x[a, t, r]`.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

# --- Dane wejściowe i wynik -----------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    id: int
    day_of_week: int
    start_minute: int
    end_minute: int
    week_type: str = "all"  # all | odd | even


@dataclass(frozen=True)
class RoomData:
    id: int
    capacity: int
    room_type: str


@dataclass(frozen=True)
class AssignmentData:
    id: int
    teacher_id: int
    group_ids: tuple[int, ...]
    size: int  # suma liczebności grup (zajęcia łączone)
    room_type: str
    units: int


@dataclass(frozen=True)
class Weights:
    unscheduled: int = 1000
    student_gap: int = 10
    undesired_slot: int = 5


@dataclass(frozen=True)
class Problem:
    slots: tuple[Slot, ...]
    rooms: tuple[RoomData, ...]
    assignments: tuple[AssignmentData, ...]
    unavailable: frozenset[tuple[int, int]] = frozenset()  # (teacher_id, slot_id) – twarde
    undesired: frozenset[tuple[int, int]] = frozenset()  # (teacher_id, slot_id) – miękkie
    weights: Weights = Weights()
    time_limit_seconds: float = 60.0
    workers: int = 8
    random_seed: int = 0


@dataclass(frozen=True)
class Placement:
    assignment_id: int
    slot_id: int
    room_id: int


@dataclass(frozen=True)
class Unplaced:
    assignment_id: int
    units: int
    reason: str


@dataclass
class Solution:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | MODEL_INVALID
    placements: list[Placement] = field(default_factory=list)
    unplaced: list[Unplaced] = field(default_factory=list)
    objective: int | None = None
    student_gaps: int = 0
    undesired_slots: int = 0
    wall_time_seconds: float = 0.0

    @property
    def has_solution(self) -> bool:
        return self.status in ("OPTIMAL", "FEASIBLE")


REASON_NO_ROOM = "Brak sali typu {room_type} mieszczącej {size} osób."
REASON_TEACHER = "Prowadzący jest dostępny w zbyt małej liczbie bloków siatki."
REASON_NO_SLOTS = "Siatka godzin jest pusta."
REASON_CONFLICTS = (
    "Nie znaleziono terminu bez kolizji sali, prowadzącego lub grupy w limicie czasu solvera."
)


# --- Rozwiązywanie --------------------------------------------------------------------------


def solve(problem: Problem) -> Solution:
    """Buduje model CP-SAT, rozwiązuje go w limicie czasu i zwraca plan."""
    slots_by_id = {slot.id: slot for slot in problem.slots}
    cliques = conflict_cliques(problem.slots)
    capacities_by_type: dict[str, list[int]] = defaultdict(list)
    for room in problem.rooms:
        capacities_by_type[room.room_type].append(room.capacity)

    model = cp_model.CpModel()
    y: dict[tuple[int, int], cp_model.IntVar] = {}
    unplaced_vars: dict[int, cp_model.IntVar] = {}
    structural: dict[int, str] = {}  # zajęcia, których nie da się przydzielić niezależnie od reszty

    for a in problem.assignments:
        if not problem.slots:
            structural[a.id] = REASON_NO_SLOTS
            continue
        if not any(capacity >= a.size for capacity in capacities_by_type[a.room_type]):
            structural[a.id] = REASON_NO_ROOM.format(room_type=a.room_type, size=a.size)
            continue
        allowed = [s.id for s in problem.slots if (a.teacher_id, s.id) not in problem.unavailable]
        for slot_id in allowed:
            y[a.id, slot_id] = model.new_bool_var(f"y_{a.id}_{slot_id}")
        u = model.new_int_var(max(0, a.units - len(allowed)), a.units, f"u_{a.id}")
        unplaced_vars[a.id] = u
        model.add(sum(y[a.id, s] for s in allowed) + u == a.units)
        if len(allowed) < a.units:
            structural[a.id] = REASON_TEACHER  # część jednostek i tak zostanie nieprzydzielona

    by_teacher: dict[int, list[AssignmentData]] = defaultdict(list)
    by_group: dict[int, list[AssignmentData]] = defaultdict(list)
    for a in problem.assignments:
        if a.id in unplaced_vars:
            by_teacher[a.teacher_id].append(a)
            for group_id in a.group_ids:
                by_group[group_id].append(a)

    def occupancy(items: list[AssignmentData], slot_ids: frozenset[int]) -> list:
        return [y[a.id, s] for a in items for s in slot_ids if (a.id, s) in y]

    # Ograniczenia twarde: prowadzący i grupa najwyżej na jednych zajęciach naraz.
    for clique in cliques:
        for items in (*by_teacher.values(), *by_group.values()):
            terms = occupancy(items, clique)
            if len(terms) > 1:
                model.add_at_most_one(terms)

    # Ograniczenia twarde: sale (typ i pojemność) – warunek Halla dla zbiorów zagnieżdżonych.
    by_room_type: dict[str, list[AssignmentData]] = defaultdict(list)
    for a in problem.assignments:
        if a.id in unplaced_vars:
            by_room_type[a.room_type].append(a)
    for room_type, items in by_room_type.items():
        capacities = capacities_by_type[room_type]
        for threshold in sorted({a.size for a in items}):
            rooms_available = sum(1 for capacity in capacities if capacity >= threshold)
            demanding = [a for a in items if a.size >= threshold]
            if len(demanding) <= rooms_available:
                continue
            for clique in cliques:
                terms = occupancy(demanding, clique)
                if len(terms) > rooms_available:
                    model.add(sum(terms) <= rooms_available)

    # Ograniczenia miękkie (FR-10).
    gap_vars = _student_gap_vars(model, problem.slots, by_group, y)
    teacher_of = {a.id: a.teacher_id for a in problem.assignments}
    undesired_terms = [
        var
        for (assignment_id, slot_id), var in y.items()
        if (teacher_of[assignment_id], slot_id) in problem.undesired
    ]

    weights = problem.weights
    model.minimize(
        weights.unscheduled * sum(unplaced_vars.values())
        + weights.student_gap * sum(gap_vars)
        + weights.undesired_slot * sum(undesired_terms)
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(problem.time_limit_seconds)
    solver.parameters.num_workers = max(1, problem.workers)
    solver.parameters.random_seed = problem.random_seed
    status = solver.solve(model)
    status_name = solver.status_name(status)

    solution = Solution(status=status_name, wall_time_seconds=solver.wall_time)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return solution

    chosen: dict[int, list[int]] = defaultdict(list)  # slot_id -> assignment_ids
    for (assignment_id, slot_id), var in y.items():
        if solver.value(var):
            chosen[slot_id].append(assignment_id)

    assignments_by_id = {a.id: a for a in problem.assignments}
    placements, room_failures = _assign_rooms(chosen, assignments_by_id, problem, slots_by_id)
    solution.placements = placements
    solution.objective = round(solver.objective_value)
    solution.student_gaps = sum(solver.value(var) for var in gap_vars)
    solution.undesired_slots = sum(solver.value(var) for var in undesired_terms)

    for a in problem.assignments:
        missing = a.units if a.id not in unplaced_vars else solver.value(unplaced_vars[a.id])
        missing += room_failures.get(a.id, 0)
        if missing:
            reason = structural.get(a.id, REASON_CONFLICTS)
            solution.unplaced.append(Unplaced(assignment_id=a.id, units=missing, reason=reason))
    return solution


# --- Kolizje bloków -------------------------------------------------------------------------


def slots_conflict(first: Slot, second: Slot) -> bool:
    """Czy dwa bloki się wykluczają: ten sam dzień, nachodzące godziny i zgodne tygodnie."""
    if first.day_of_week != second.day_of_week:
        return False
    if first.start_minute >= second.end_minute or second.start_minute >= first.end_minute:
        return False
    return "all" in (first.week_type, second.week_type) or first.week_type == second.week_type


def conflict_cliques(slots: tuple[Slot, ...]) -> list[frozenset[int]]:
    """Maksymalne zbiory wzajemnie kolidujących bloków.

    Przedziały na osi czasu, które parami na siebie nachodzą, mają punkt wspólny – wystarczy
    więc rozpatrzyć początki bloków. Bloki tygodni nieparzystych i parzystych się nie
    wykluczają, więc w każdym punkcie powstają dwie kliki: {all + odd} i {all + even}.
    Przy siatce bez nachodzących bloków każda klika to pojedynczy blok.
    """
    cliques: set[frozenset[int]] = set()
    for anchor in slots:
        for parity in ("odd", "even"):
            members = frozenset(
                s.id
                for s in slots
                if s.day_of_week == anchor.day_of_week
                and s.start_minute <= anchor.start_minute < s.end_minute
                and s.week_type in ("all", parity)
            )
            if members:
                cliques.add(members)
    # Usuń kliki zawarte w innych.
    return [c for c in cliques if not any(c < other for other in cliques)]


# --- Okienka studentów (FR-10) --------------------------------------------------------------


def _student_gap_vars(
    model: cp_model.CpModel,
    slots: tuple[Slot, ...],
    by_group: dict[int, list[AssignmentData]],
    y: dict[tuple[int, int], cp_model.IntVar],
) -> list[cp_model.IntVar]:
    """Zmienne „okienko grupy g w bloku t”: wolny blok między zajęciami tego samego dnia.

    Dla bloków dnia uporządkowanych po godzinie: `before[i]` ≥ zajętość któregokolwiek
    wcześniejszego bloku, `after[i]` – późniejszego, a `gap[i] ≥ before + after − 1 − zajętość`.
    Minimalizacja celu sprowadza te zmienne do dokładnych wartości.
    """
    days: dict[int, list[Slot]] = defaultdict(list)
    for slot in slots:
        days[slot.day_of_week].append(slot)
    for day_slots in days.values():
        day_slots.sort(key=lambda s: (s.start_minute, s.end_minute))

    gaps: list[cp_model.IntVar] = []
    for group_id, items in by_group.items():
        for day, day_slots in days.items():
            if len(day_slots) < 3:
                continue
            occupied = [sum(y[a.id, s.id] for a in items if (a.id, s.id) in y) for s in day_slots]
            n = len(day_slots)
            before = [model.new_bool_var(f"b_{group_id}_{day}_{i}") for i in range(n)]
            after = [model.new_bool_var(f"a_{group_id}_{day}_{i}") for i in range(n)]
            for i in range(1, n):
                model.add(before[i] >= before[i - 1])
                model.add(before[i] >= occupied[i - 1])
            for i in range(n - 2, -1, -1):
                model.add(after[i] >= after[i + 1])
                model.add(after[i] >= occupied[i + 1])
            for i in range(1, n - 1):
                gap = model.new_bool_var(f"gap_{group_id}_{day}_{i}")
                model.add(gap >= before[i] + after[i] - 1 - occupied[i])
                gaps.append(gap)
    return gaps


# --- Przydział sal --------------------------------------------------------------------------


def _assign_rooms(
    chosen: dict[int, list[int]],
    assignments: dict[int, AssignmentData],
    problem: Problem,
    slots_by_id: dict[int, Slot],
) -> tuple[list[Placement], dict[int, int]]:
    """Dobiera sale zachłannie: zajęcia od największych, każde do najmniejszej pasującej sali.

    Dla zbiorów zagnieżdżonych (warunek Halla spełniony w modelu) ten algorytm zawsze znajduje
    przydział. Przy nachodzących blokach sala zajęta w bloku kolidującym jest pomijana; gdyby
    mimo to zabrakło sali, jednostka trafia na listę nieprzydzielonych.
    """
    rooms_by_type: dict[str, list[RoomData]] = defaultdict(list)
    for room in sorted(problem.rooms, key=lambda r: (r.capacity, r.id)):
        rooms_by_type[room.room_type].append(room)

    placements: list[Placement] = []
    failures: dict[int, int] = defaultdict(int)
    used: dict[int, set[int]] = defaultdict(set)  # slot_id -> zajęte sale
    ordered_slots = sorted(
        chosen, key=lambda s: (slots_by_id[s].day_of_week, slots_by_id[s].start_minute, s)
    )
    for slot_id in ordered_slots:
        slot = slots_by_id[slot_id]
        busy = set(used[slot_id])
        for other_id, rooms in used.items():
            if other_id != slot_id and slots_conflict(slot, slots_by_id[other_id]):
                busy |= rooms
        for assignment_id in sorted(chosen[slot_id], key=lambda a: -assignments[a].size):
            a = assignments[assignment_id]
            room = next(
                (
                    r
                    for r in rooms_by_type[a.room_type]
                    if r.capacity >= a.size and r.id not in busy
                ),
                None,
            )
            if room is None:
                failures[assignment_id] += 1
                continue
            busy.add(room.id)
            used[slot_id].add(room.id)
            placements.append(Placement(assignment_id, slot_id, room.id))
    return placements, failures


# --- Niezależna weryfikacja planu -----------------------------------------------------------


def find_violations(problem: Problem, placements: list[Placement]) -> list[str]:
    """Sprawdza ograniczenia twarde gotowego planu niezależnie od modelu CP-SAT.

    Zwraca opisy naruszeń (pusta lista = plan poprawny). Używane w testach i jako
    zabezpieczenie po rozwiązaniu.
    """
    slots = {s.id: s for s in problem.slots}
    rooms = {r.id: r for r in problem.rooms}
    assignments = {a.id: a for a in problem.assignments}
    violations: list[str] = []

    for p in placements:
        a, room = assignments[p.assignment_id], rooms[p.room_id]
        if room.room_type != a.room_type:
            violations.append(f"Zajęcia {a.id}: sala {room.id} ma typ {room.room_type}.")
        if room.capacity < a.size:
            violations.append(f"Zajęcia {a.id}: sala {room.id} za mała ({room.capacity}<{a.size}).")
        if (a.teacher_id, p.slot_id) in problem.unavailable:
            violations.append(f"Zajęcia {a.id}: prowadzący niedostępny w bloku {p.slot_id}.")

    counts: dict[int, int] = defaultdict(int)
    for p in placements:
        counts[p.assignment_id] += 1
    for assignment_id, count in counts.items():
        if count > assignments[assignment_id].units:
            violations.append(f"Zajęcia {assignment_id}: przydzielono {count} jednostek.")

    for i, first in enumerate(placements):
        for second in placements[i + 1 :]:
            if not slots_conflict(slots[first.slot_id], slots[second.slot_id]):
                continue
            a, b = assignments[first.assignment_id], assignments[second.assignment_id]
            label = f"bloki {first.slot_id}/{second.slot_id}"
            if first.assignment_id == second.assignment_id:
                violations.append(f"Zajęcia {a.id} dwa razy w kolidujących blokach ({label}).")
                continue
            if first.room_id == second.room_id:
                violations.append(
                    f"Kolizja sali {first.room_id}: zajęcia {a.id} i {b.id}, {label}."
                )
            if a.teacher_id == b.teacher_id:
                violations.append(f"Kolizja prowadzącego {a.teacher_id}: {a.id} i {b.id}, {label}.")
            for group_id in set(a.group_ids) & set(b.group_ids):
                violations.append(f"Kolizja grupy {group_id}: zajęcia {a.id} i {b.id}, {label}.")
    return violations

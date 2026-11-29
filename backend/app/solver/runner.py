"""Uruchamianie solvera w osobnym procesie z limitem czasu (FR-11, NFR-02).

Osobny proces chroni serwer API: obliczenia CP-SAT zajmują wszystkie rdzenie i dużo pamięci,
a w razie zawieszenia lub awarii biblioteki natywnej proces można po prostu zabić.
CP-SAT sam przestrzega `max_time_in_seconds`; dodatkowy margines (`GRACE_SECONDS`) obejmuje
start procesu i zbudowanie modelu – po jego przekroczeniu proces jest zabijany.
"""

import multiprocessing
import traceback
from multiprocessing.connection import Connection

from app.solver.model import Problem, Solution, solve

GRACE_SECONDS = 60.0


class SolverProcessError(RuntimeError):
    """Proces solvera zakończył się błędem albo przekroczył limit czasu."""


def solve_in_subprocess(problem: Problem, grace_seconds: float = GRACE_SECONDS) -> Solution:
    """Rozwiązuje `problem` w nowym procesie i zwraca wynik albo zgłasza `SolverProcessError`."""
    # „spawn” działa tak samo na Windowsie i Linuksie i nie dziedziczy połączeń z bazą.
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_worker, args=(problem, sender), daemon=True)
    process.start()
    sender.close()
    try:
        if not receiver.poll(problem.time_limit_seconds + grace_seconds):
            raise SolverProcessError(
                "Solver nie zakończył pracy w limicie czasu i został przerwany."
            )
        try:
            kind, payload = receiver.recv()
        except EOFError as exc:
            raise SolverProcessError(
                f"Proces solvera zakończył się nieoczekiwanie (kod {process.exitcode})."
            ) from exc
        if kind == "error":
            raise SolverProcessError(f"Błąd solvera: {payload}")
        return payload
    finally:
        receiver.close()
        if process.is_alive():
            process.kill()
        process.join(timeout=10)


def _worker(problem: Problem, sender: Connection) -> None:
    try:
        sender.send(("ok", solve(problem)))
    except Exception as exc:  # noqa: BLE001 – każdy błąd ma trafić do procesu nadrzędnego
        sender.send(("error", f"{exc}\n{traceback.format_exc(limit=5)}"))
    finally:
        sender.close()

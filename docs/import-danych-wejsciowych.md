# Import danych wejściowych (FR-04, FR-05, NFR-05)

Endpoint `POST /api/imports` przyjmuje jedną paczkę pięciu plików CSV lub XLSX
(pierwszy arkusz XLSX), jako pola formularza `rooms`, `groups`, `courses`, `teachers`
i `assignments`. Każdy plik może mieć maksymalnie 5 MB. CSV jest odczytywany przez wspólny
parser opisany w [import-siatki-godzin.md](import-siatki-godzin.md).

## Wymagane kolumny

Kolejność kolumn jest dowolna. Nagłówki są porównywane bez uwzględniania wielkości liter.
Kolumny spoza poniższych list są pomijane.

| Plik | Kolumny | Reguły typów |
| --- | --- | --- |
| `rooms` | `code`, `capacity`, `room_type` | niepusty kod, dodatnia liczba całkowita, `lecture_hall` / `classroom` / `lab` |
| `groups` | `code`, `name`, `size` | niepusty kod i nazwa, dodatnia liczba całkowita |
| `courses` | `code`, `name` | niepusty kod i nazwa |
| `teachers` | `external_id`, `title`, `first_name`, `last_name` | wymagany identyfikator, imię i nazwisko; `title` może być pusty |
| `assignments` | `course_code`, `teacher_external_id`, `group_code`, `class_type`, `required_room_type`, `units_per_week` | identyfikatory niepuste, dodatnia liczba całkowita dla `units_per_week`; typy: `lecture` / `exercises` / `lab` oraz `lecture_hall` / `classroom` / `lab` |

Przypisanie musi wskazywać istniejący lub importowany przedmiot, prowadzącego i grupę.
Dla typu sali wymaganego przez przypisanie musi istnieć sala o pojemności co najmniej równej
liczebności grupy. Kody i identyfikatory muszą być unikalne w paczce oraz nie mogą już
występować w bazie.

## Zapis i błędy

Import **dopisuje nowe rekordy**; nie usuwa ani nie aktualizuje istniejących danych.
Wymagania FR-05 i NFR-05 nakazują atomowość, ale nie określają semantyki zastępowania.
Przyjęto więc wariant nieinwazyjny: istniejący klucz jest błędem, a wcześniejszy stan bazy
pozostaje bez zmian. Najpierw parsowane i walidowane są wszystkie pliki, potem dane są
sprawdzane względem bazy, a zapis encji i przypisań odbywa się w jednej transakcji.
Każdy błąd walidacji zwraca `422` z listą `{row, column, message}`; numer wiersza odpowiada
wierszowi w pliku (nagłówek to zwykle wiersz 1), a komunikat wskazuje nazwę pliku.
Niepowodzenie zapisu wycofuje całą transakcję.

Przykładowe pliki szablonowe znajdują się w `data/usos-export/`.

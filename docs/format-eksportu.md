# Format eksportu planu (FR-17)

Plan eksportuje się z ekranu *Plan tygodniowy* przyciskiem **Eksportuj** – dla planu roboczego
albo zapisanej wersji (*Wersje planu* → *Podgląd*).

**Blokada.** Eksport jest niedostępny, dopóki plan ma co najmniej jedną kolizję twardą: zajęta
sala, prowadzący lub grupa, zły typ albo za mała sala, niedostępny prowadzący. Kolizje mogą
pojawić się także w zapisanej wersji, jeśli po jej zapisaniu zmieniono dane wejściowe.
Zajęcia bez terminu nie blokują eksportu – system tylko o nich ostrzega.

## Pliki

| | CSV | XLSX |
| --- | --- | --- |
| Zawartość | zajęcia z terminem i salą | arkusz `Plan` – to samo co CSV; arkusz `Nieprzydzielone` – zajęcia bez terminu i przyczyna (tylko jeśli takie są) |
| Szczegóły | UTF-8 z BOM, separator `;` (otwiera się poprawnie w polskim Excelu) | godziny jako komórki czasu, filtr i zablokowany nagłówek |

W CSV tekst zaczynający się od `=`, `+`, `-` lub `@` jest poprzedzony apostrofem, żeby arkusz
nie wykonał go jako formuły.

## Kolumny

Jeden wiersz to jedna jednostka zajęć (jeden blok w tygodniu). Nazwy i wartości są zgodne ze
specyfikacją importu ([D-03](format-importu.md)).

| Kolumna | Opis |
| --- | --- |
| `day_of_week` | nazwa dnia, np. `poniedziałek` |
| `start_time`, `end_time` | godziny bloku, `GG:MM` |
| `week_type` | `all` (co tydzień), `odd` (nieparzyste), `even` (parzyste) |
| `room_code` | oznaczenie sali |
| `course_code`, `course_name` | kod i nazwa przedmiotu |
| `class_type` | `lecture`, `exercises`, `lab` |
| `group_code` | kod grupy; zajęcia łączone: kody rozdzielone `\|` |
| `teacher_external_id` | identyfikator prowadzącego z USOS |
| `teacher_title`, `teacher_first_name`, `teacher_last_name` | tytuł, imię i nazwisko prowadzącego |

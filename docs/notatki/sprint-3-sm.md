# Notatki ze spotkań – Sprint 3 (Kamień Milowy KM2)

**Scrum Master:** Jakub Kubasik  
**Okres sprintu:** 14.12.2026 – 19.12.2026  
**Cel sprintu:** Domknięcie przepływu MVP na odbiór KM2 (ręczna edycja siatki z wykrywaniem kolizji, wersjonowanie planu, eksport CSV/XLSX, widok publiczny, dokumentacja i testy akceptacyjne).

---

## 1. Planowanie Sprintu 3 (14.12.2026)
* **Podział odpowiedzialności w sprincie:**
  * **Aleksy Bukowski:** `SCRUM-9` (US-05) – Ręczna edycja planu w siatce tygodniowej (Drag & Drop) i kontrola konfliktów.
  * **Klaudiusz Matacz:** `SCRUM-14` (US-10) – Publikacja planu i publiczny widok dla studentów.
  * **Maciej Grabowski:** Domknięcie zaległego zadania `SCRUM-23` (endpointy CRUD ze Sprintu 2) oraz `SCRUM-13` (US-09) – Eksport planu do CSV i XLSX.
  * **Tomasz Lepszy:** `SCRUM-12` (US-07) – Zapisywanie, zatwierdzanie i przywracanie wersji planu.
  * **Jakub Kubasik (Scrum Master / QA):** Organizacja pracy zespołu, aktualizacja tablicy w Jirze, dokumentacja wdrożeniowa i użytkownika (`D-08`) oraz raport z testów akceptacyjnych (`D-09`).
* **Zarządzanie zakresem (`R-07`):** W celu zagwarantowania terminowego dowiezienia kamienia milowego KM2 (19.12.2026), wymagania o priorytecie `S` (`SCRUM-11`, `SCRUM-15`) pozostawiono w Backlogu.

---

## 2. Spotkanie synchronizacyjne #1 (16.12.2026)
* **Status prac:**
  * Zmergowano widoki CRUD dla sal, grup i prowadzących (`SCRUM-24`, PR #8) po poprawkach formatowania w CI.
  * Domknięto endpointy CRUD po stronie backendu (`SCRUM-23`) przejęte przez Macieja po opóźnieniu ze Sprintu 2.
  * Trwa integracja siatki tygodniowej z wykrywaniem kolizji oraz modułu eksportu XLSX.
* **Zidentyfikowane blokery i działania SM:**
  * Ujednolicono format odpowiedzi błędów walidacji między backendem a frontendem, aby komponenty UI wyświetlały spójne komunikaty konfliktów.

---

## 3. Przegląd Sprintu i Retrospektywa przed KM2 (18.12.2026)
* **Przegląd (Review):**
  * Przeprowadzono pełny scenariusz akceptacyjny (`D-09`) na syntetycznym zbiorze danych (`D-10`).
  * Uzupełniono dokumentację w repozytorium o instrukcję użytkownika i wdrożenia (`D-08`) oraz raport z testów (`D-09`).
* **Retrospektywa:**
  * *Co zadziałało dobrze:* Szybka reakcja zespołu na opóźnienie ze Sprintu 2 (przejęcie zadania CRUD) oraz automatyczne testy i lintery w GitHub Actions blokujące błędny kod przed mergem.
  * *Co usprawnić w przyszłości:* Wcześniejsze zamrażanie kontraktów API przed rozpoczęciem prac nad widokami frontendowymi oraz bardziej równomierne rozkładanie zadań w pierwszej połowie sprintu.
# D-09: Raport z testów akceptacyjnych i jakościowych

**Projekt:** System układania planu zajęć na Wydziale Matematyki i Informatyki UAM  
**Kamień milowy:** KM2 (Wydanie 1.0 – MVP)  
**Data wykonania testów:** 18.12.2026  
**Osoba odpowiedzialna (QA / Scrum Master):** Jakub Kubasik  

---

## 1. Zakres i środowisko testowe
Testy przeprowadzono na środowisku uruchomionym zgodnie z instrukcją wdrożeniową (`docker compose up`) na syntetycznym zbiorze danych referencyjnych (`D-10`, zgodnym z `NFR-04` – brak danych osobowych studentów):
* **Przeglądarki (`NFR-01`):** Google Chrome (aktualna wersja), Mozilla Firefox, Microsoft Edge (rozdzielczość desktopowa `1920x1080` oraz widok mobilny `390x844` dla widoku publicznego).
* **Skala danych testowych (`W-02`):** 35 grup zajęciowych, 25 sal dydaktycznych, 60 prowadzących, 340 jednostek zajęć tygodniowo.

---

## 2. Wyniki testów automatycznych i CI (`P-06`, `NFR-07`)
* **Potok GitHub Actions:** Wszystkie zmiany scalone do gałęzi głównej `main` przeszły automatyczną weryfikację składni, formatowania (Prettier, ESLint, Ruff) oraz zestaw testów jednostkowych i integracyjnych.
* **Testy `pytest` (Backend & Solver):**
  * Walidacja transakcyjności importu i raportowania błędów wierszy (`FR-05`, `NFR-05`) – **ZALICZONE**.
  * Walidacja ograniczeń twardych (kolizje sali, grupy, prowadzącego, pojemność i typ sali) – **ZALICZONE**.
  * Generowanie planu solverem OR-Tools CP-SAT bez naruszeń ograniczeń twardych – **ZALICZONE**.

---

## 3. Scenariusz testów akceptacyjnych (Sekcja 5.1 i 5.2 Dokumentu Wymagań)

| ID | Scenariusz testowy | Powiązane wymagania | Oczekiwany rezultat | Wynik |
| :--- | :--- | :--- | :--- | :--- |
| **TC-01** | Konfiguracja siatki godzin oraz zarządzanie słownikami (CRUD sal, grup, prowadzących) | `FR-03`, `FR-06`, `A-02`, `A-03` | Poprawne dodawanie, edycja i usuwanie rekordów oraz walidacja pól formularzy. | **ZALICZONY** |
| **TC-02** | Import danych z plików CSV/XLSX (dane poprawne oraz plik z celowym błędem w wierszu) | `FR-04`, `FR-05`, `A-03`, `NFR-05` | Poprawny plik zostaje zaimportowany w całości; plik z błędem zwraca numer wiersza i nie modyfikuje bazy. | **ZALICZONY** |
| **TC-03** | Zaznaczenie niedostępności prowadzącego i uruchomienie generatora planu | `FR-07`, `FR-08`, `FR-11`, `A-04`, `W-03` | Solver generuje plan w czasie poniżej limitu 10 min; brak kolizji twardych i naruszeń niedostępności. | **ZALICZONY** |
| **TC-04** | Ręczna korekta planu metodą Drag & Drop oraz wykrywanie konfliktów | `FR-12`, `FR-13`, `A-05`, `NFR-02` | Przesunięcie zajęć na zajęty termin/za małą salę natychmiast (`< 1 s`) wyświetla ostrzeżenie o kolizji. | **ZALICZONY** |
| **TC-05** | Zapisanie wersji planu z opisem i przywrócenie zapisanego stanu | `FR-15`, `A-05` | Utworzona migawka planu jest niemodyfikowalna i pozwala cofnąć późniejsze ręczne zmiany. | **ZALICZONY** |
| **TC-06** | Blokada eksportu przy kolizjach oraz eksport poprawnego planu do CSV/XLSX | `FR-17`, `A-06`, `W-06` | Przy obecności kolizji eksport jest zablokowany; po usunięciu kolizji generuje się poprawny plik XLSX/CSV. | **ZALICZONY** |
| **TC-07** | Publikacja planu i podgląd w widoku publicznym (desktop + mobile) | `FR-18`, `A-06`, `NFR-01` | Student bez logowania wybiera grupę, przegląda czytelny plan tygodniowy i może go wydrukować. | **ZALICZONY** |

---

## 4. Weryfikacja wskaźników wdrożeniowych i podsumowanie

* **W-02 (Zasilenie danymi):** Spełniony (zaimportowano 35 grup, 25 sal, 60 prowadzących, 340 zajęć).
* **W-03 (Skuteczność generatora):** Spełniony (3 kolejne uruchomienia na zbiorach testowych zakończone w czasie poniżej 2 minut bez kolizji twardych).
* **W-06 (Jakość planu):** Spełniony (0 kolizji twardych w opublikowanym planie testowym).
* **Zakres odłożony po MVP (`R-07`):** Wymagania o priorytecie `S` (`FR-09`, `FR-10`, `FR-14`, `FR-16`) pozostawiono w backlogu rozwoju po MVP zgodnie z planem zarządzania ryzykiem.

**Wniosek końcowy:** System spełnia kryteria akceptacyjne MVP przewidziane dla kamienia milowego **KM2** i jest gotowy do prezentacji.
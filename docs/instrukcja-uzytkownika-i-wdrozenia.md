# D-08: Instrukcja użytkownika i wdrożenia

**Projekt:** System układania planu zajęć na Wydziale Matematyki i Informatyki UAM  
**Wersja:** 1.0 (Wydanie MVP – KM2)  
**Data:** 19.12.2026  

---

## 1. Instrukcja wdrożenia i uruchomienia (Administrator / DevOps)

### 1.1 Wymagania wstępne
* System operacyjny: Linux / Windows / macOS z zainstalowanym środowiskiem **Docker** oraz wtyczką **Docker Compose** (v2+).
* Wolne porty lokalne: `5173` (frontend), `8000` (backend API), `5432` (baza danych PostgreSQL).

### 1.2 Konfiguracja środowiska
1. Sklonuj repozytorium projektu:
   ```bash
   git clone [https://github.com/AleksyBukowski/ukladanie-planu-wmi.git](https://github.com/AleksyBukowski/ukladanie-planu-wmi.git)
   cd ukladanie-planu-wmi
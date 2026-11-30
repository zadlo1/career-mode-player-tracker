# Career Mode Tracker

Aplikacja do prowadzenia własnej bazy kariery w EA FC: zawodnicy, sezony, kluby i rozgrywki.
Dane trzymane są lokalnie (baza w `data/`) i nie są częścią repozytorium.

Aplikacja działa na FastAPI + HTMX. Poprzednia wersja (Streamlit) jest dostępna w wydaniu
`v1-streamlit`.

## Co potrafi
- lista zawodników z filtrami (gra, klub, ulubieni, typ, status) i sortowaniem,
- karta zawodnika: sezony, szacowany potencjał, wykresy OVR i wartości, zdjęcie,
- rankingi zawodników i pojedynczych sezonów (z filtrem pozycji),
- aktualizacja sezonu całej kadry: nowy sezon na początku, statystyki na koniec,
- loga klubów,
- opis modelu potencjału i tego, czego nauczył się z Twojej bazy.

## Wymagania
- [uv](https://docs.astral.sh/uv/) (zarządza Pythonem i bibliotekami)

Instalacja uv na Windowsie:

    winget install --id=astral-sh.uv -e

## Uruchomienie

    uv sync
    uv run careertracker

Aplikacja działa pod adresem http://127.0.0.1:8000. Do pracy nad kodem:

    uv run careertracker --reload

Dane (baza `career.db` i grafiki w `images/`) trafiają do katalogu `data/` w miejscu
uruchomienia. Inny katalog można wskazać zmienną `CAREERTRACKER_DATA_DIR`.

### Przeniesienie danych z wersji Streamlit
Schemat bazy jest zgodny ze starą wersją. Wystarczy skopiować stary katalog `data/`
(plik `career.db` i folder `images/`) do katalogu danych; brakujące kolumny dodadzą się
same przy pierwszym uruchomieniu.

## Szacowanie potencjału
POT (szac.) łączy dwa źródła:
1. **wzór z gry**: różnica POT - OVR z wieku, OVR i wartości, dopasowana do ok. 14 tys.
   zawodników FC 26 (`tools/fit_potential_model.py`), z poprawką za tempo rozwoju,
2. **historię Twojej bazy**: zawodnicy, którzy skończyli rozwój (sezon w wieku 26+),
   pokazują, do jakiego OVR naprawdę doszli z podobnego punktu startu. Podobieństwo
   liczy się z wieku, OVR, wartości rynkowej względem typowej dla pozycji (model wartości
   uczony na bazie, bo np. obrońcy są wyceniani niżej niż napastnicy) i pozycji.

Udział bazy to n / (n + 3), gdzie n to liczba podobnych zawodników. Przy pustej bazie
liczy sam wzór, a z każdą zakończoną karierą coraz więcej zależy od Twoich danych.

## Testy

    uv run pytest

## Struktura

    src/careertracker/
      domain/     czysta logika (kraje, sezony, pozycje, oceny, kwoty, statystyki, potencjał)
      db/         połączenie, migracje (PRAGMA user_version) i zapytania SQLite
      services/   przypadki użycia: lista zawodników, rankingi, aktualizacja sezonu,
                  potencjał na danych z bazy, loga i zdjęcia
      web/        FastAPI (routes/), szablony Jinja, HTMX, wykresy SVG, pliki statyczne
    tests/
    tools/        skrypty pomocnicze (pobieranie flag, dopasowanie modelu potencjału)
    data/         baza i grafiki (poza gitem)

## Licencje
HTMX (`src/careertracker/web/static/htmx.min.js`) na licencji 0BSD, kopia w `LICENSE-htmx.txt`.
Flagi państw w `src/careertracker/web/static/flags` pochodzą z projektu
[flag-icons](https://github.com/lipis/flag-icons) (licencja MIT, kopia licencji obok flag).
Projekt nie zawiera żadnych grafik ani danych należących do EA.

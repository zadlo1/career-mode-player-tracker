# Career Mode Tracker

Aplikacja do prowadzenia własnej bazy kariery w EA FC: zawodnicy, sezony, kluby i rozgrywki.
Dane trzymane są lokalnie (baza w `data/`) i nie są częścią repozytorium.

Aplikacja działa na FastAPI + HTMX. Poprzednia wersja (Streamlit) jest dostępna w wydaniu
`v1-streamlit`.

## Co potrafi
- **strona startowa**: pulpit bieżącej kariery (klub, sezon, wartość kadry, trofea,
  wyniki ostatniego sezonu, liderzy kadry, ostatnie transfery, szybkie akcje), a przy
  pustej bazie lista pierwszych kroków,
- **profile karier**: przełącznik „Profil” w górnym pasku wybiera karierę, a pulpit,
  lista zawodników, rankingi i aktualizacja sezonu domyślnie pokazują tylko ją.
  Profil „Wszystkie kariery” to porównanie karier: bilans, % zwycięstw, punkty na
  mecz, bramki, trofea (z wyróżnieniem najlepszej kariery) i wspólna gablota,
- **kariery**: gra i menedżer (nazwisko, narodowość). Menedżer może w trakcie kariery
  zmieniać kluby; zapisywane jest, od którego sezonu prowadzi który klub,
- **wyniki zespołu** w każdym sezonie i w każdych rozgrywkach: miejsce w lidze albo
  osiągnięty etap pucharu, bilans zwycięstw, remisów i porażek oraz bramki. Trofea
  (1. miejsce w lidze, wygrany puchar) liczą się same, a kariera ma gablotę trofeów,
- **słowniki**: państwa (gotowa lista z flagami), rozgrywki (ligi i puchary krajowe,
  w tym kilka pucharów w jednym kraju, oraz rozgrywki kontynentalne) i kluby, wszystko z logo.
  Klub i liga należą do państwa, a liga klubu jest zapisywana w czasie (awanse i
  spadki). Liga może mieć kilka turniejów w sezonie (np. Apertura i Clausura w Liga MX)
  i mistrza wyłanianego w fazie play-off; każdy turniej to osobny wynik i osobne trofeum,
- **zawodnicy kariery** (z oznaczeniem wychowanków akademii): sezony (OVR, wartość,
  statystyki, także w podziale na rozgrywki) tylko w klubie kariery,
  szacowany potencjał, wykresy, transfery i wypożyczenia, zdjęcie,
- lista zawodników z filtrami, rankingi (także dla ligi lub klubu w danym sezonie),
  aktualizacja sezonu całej kadry (w kadrze, wypożyczony, odszedł, emerytura),
- opis modelu potencjału i tego, czego nauczył się z Twojej bazy.

## Wymagania
- [uv](https://docs.astral.sh/uv/) (zarządza Pythonem i bibliotekami)

Instalacja uv na Windowsie:

    winget install --id=astral-sh.uv -e

## Uruchomienie

Na Windowsie wystarczy dwukrotnie kliknąć `start.bat` w katalogu projektu: aplikacja
wystartuje i otworzy się w przeglądarce. Okno konsoli trzeba zostawić otwarte, jego
zamknięcie wyłącza aplikację. Wygodnie jest przypiąć skrót do `start.bat` na pulpicie
albo na pasku zadań.

Z terminala:

    uv sync
    uv run careertracker --open

Aplikacja działa pod adresem http://127.0.0.1:8000. Do pracy nad kodem:

    uv run careertracker --reload

Dane (baza `careertracker.db` i grafiki w `images/`) trafiają do katalogu `data/` w miejscu
uruchomienia. Inny katalog można wskazać zmienną `CAREERTRACKER_DATA_DIR`.

Baza (`careertracker.db`) ma inny schemat niż w wersji Streamlit i startuje pusta.
Stary plik `career.db` nie jest używany ani zmieniany.

### Kopia zapasowa
Przy każdym uruchomieniu (najwyżej raz dziennie) aplikacja zapisuje pełną kopię
(baza i grafiki) w `data/backups/` i trzyma ostatnich 10. Na stronie „Kopia” można
pobrać pełną kopię albo tabele w CSV i przywrócić dane z pliku `.zip` lub `.db`
(przed przywróceniem zapisuje się kopia obecnego stanu).

## Potencjał
Od FC 27 potencjał jest widoczny w grze: wpisuje się go w polu POT przy sezonie albo
w aktualizacji sezonu (kolumna POT pojawia się dla karier w FC 27+ i w karierach,
w których POT był już wpisany). Wpisany POT ma pierwszeństwo przed szacunkiem.

### Szacowanie (starsze części gry i sezony bez POT)
Szacunek łączy dwa źródła:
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
      db/         połączenie, migracje (PRAGMA user_version), zapytania SQLite:
                  catalog.py (państwa, rozgrywki, kluby, kariery, wyniki),
                  repository.py (zawodnicy, sezony, transfery)
      services/   przypadki użycia: formularze, lista zawodników, rankingi,
                  aktualizacja sezonu, potencjał na danych z bazy, loga i zdjęcia
      web/        FastAPI (routes/), szablony Jinja, HTMX, wykresy SVG, pliki statyczne
    tests/
    tools/        skrypty pomocnicze (pobieranie flag, dopasowanie modelu potencjału)
    data/         baza i grafiki (poza gitem)

## Licencje
HTMX (`src/careertracker/web/static/htmx.min.js`) na licencji 0BSD, kopia w `LICENSE-htmx.txt`.
Flagi państw w `src/careertracker/web/static/flags` pochodzą z projektu
[flag-icons](https://github.com/lipis/flag-icons) (licencja MIT, kopia licencji obok flag).
Projekt nie zawiera żadnych grafik ani danych należących do EA.

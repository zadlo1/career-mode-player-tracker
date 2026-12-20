"""Połączenie z bazą SQLite i migracje schematu.

Słowniki (państwa, rozgrywki, kluby) są osobnymi tabelami. Klub należy do państwa,
liga i puchar krajowy też, ale klub nie jest na stałe przypisany do ligi: tabela
``club_leagues`` mówi, od którego sezonu klub gra w danej lidze (awans lub spadek to
nowy wpis). Tak samo ``career_clubs`` zapisuje zmiany klubu przez menedżera kariery.

Wersja schematu jest zapisana w ``PRAGMA user_version``.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from careertracker.domain.countries import COUNTRIES

SCHEMA = """
CREATE TABLE countries (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    code  TEXT UNIQUE,            -- kod flagi (PL, GB-ENG), może go nie być
    name  TEXT NOT NULL UNIQUE
);

-- Rozgrywki: ligi i puchary krajowe (z państwem) oraz kontynentalne (bez państwa).
CREATE TABLE competitions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    type        TEXT    NOT NULL
                CHECK (type IN ('league', 'cup', 'continental', 'other')),
    country_id  INTEGER REFERENCES countries(id),
    tier        INTEGER,          -- poziom ligi, 1 = najwyższy
    region      TEXT              -- np. Europa (dla rozgrywek kontynentalnych)
);

CREATE TABLE clubs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    short_name  TEXT,
    country_id  INTEGER NOT NULL REFERENCES countries(id),
    UNIQUE (country_id, name)
);

-- Od sezonu from_season klub gra w lidze league_id (do następnego wpisu).
CREATE TABLE club_leagues (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    club_id      INTEGER NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
    league_id    INTEGER NOT NULL REFERENCES competitions(id) ON DELETE CASCADE,
    from_season  TEXT    NOT NULL,
    UNIQUE (club_id, from_season)
);

-- Kariera: gra i menedżer (nie zmienia się w trakcie kariery).
CREATE TABLE careers (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    game                    INTEGER NOT NULL,
    manager_name            TEXT    NOT NULL,
    manager_nationality_id  INTEGER REFERENCES countries(id),
    name                    TEXT
);

-- Od sezonu from_season menedżer prowadzi klub club_id (zmiana klubu = nowy wpis).
CREATE TABLE career_clubs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id    INTEGER NOT NULL REFERENCES careers(id) ON DELETE CASCADE,
    club_id      INTEGER NOT NULL REFERENCES clubs(id),
    from_season  TEXT    NOT NULL,
    UNIQUE (career_id, from_season)
);

-- Wynik prowadzonego zespołu w rozgrywkach w sezonie.
CREATE TABLE team_results (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id        INTEGER NOT NULL REFERENCES careers(id) ON DELETE CASCADE,
    season           TEXT    NOT NULL,
    club_id          INTEGER NOT NULL REFERENCES clubs(id),
    competition_id   INTEGER NOT NULL REFERENCES competitions(id),
    league_position  INTEGER,     -- miejsce w tabeli (ligi)
    stage            TEXT,        -- osiągnięty etap (puchary i rozgrywki kontynentalne)
    wins             INTEGER,
    draws            INTEGER,
    losses           INTEGER,
    goals_for        INTEGER,
    goals_against    INTEGER,
    UNIQUE (career_id, season, competition_id)
);

CREATE TABLE players (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id        INTEGER NOT NULL REFERENCES careers(id) ON DELETE CASCADE,
    name             TEXT    NOT NULL,
    display_name     TEXT,
    position         TEXT    NOT NULL,
    nationality_id   INTEGER REFERENCES countries(id),
    origin_club_id   INTEGER REFERENCES clubs(id) ON DELETE SET NULL,
    is_favorite      INTEGER NOT NULL DEFAULT 0,
    is_generated     INTEGER NOT NULL DEFAULT 0,
    squad_status     TEXT CHECK (squad_status IN ('left', 'retired')),
    left_to_club_id  INTEGER REFERENCES clubs(id) ON DELETE SET NULL,
    left_season      TEXT
);

-- Sezon zawodnika w klubie kariery (klub wynika z career_clubs). Sezonów na
-- wypożyczeniu i w innych klubach nie zapisujemy.
CREATE TABLE seasons (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id  INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season     TEXT    NOT NULL,
    position   TEXT,
    age        INTEGER,
    ovr        INTEGER,
    value_eur  INTEGER,
    matches    INTEGER NOT NULL DEFAULT 0,
    goals      INTEGER NOT NULL DEFAULT 0,
    assists    INTEGER NOT NULL DEFAULT 0,
    UNIQUE (player_id, season)
);

-- Transfery i wypożyczenia zawodnika (historia ruchów, bez wyników).
CREATE TABLE transfers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id     INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season        TEXT    NOT NULL,
    kind          TEXT    NOT NULL
                  CHECK (kind IN ('transfer', 'free', 'loan', 'loan_return')),
    from_club_id  INTEGER REFERENCES clubs(id) ON DELETE SET NULL,
    to_club_id    INTEGER REFERENCES clubs(id) ON DELETE SET NULL,
    fee_eur       INTEGER
);

CREATE INDEX idx_seasons_player ON seasons(player_id);
CREATE INDEX idx_transfers_player ON transfers(player_id);
CREATE INDEX idx_players_career ON players(career_id);
CREATE INDEX idx_club_leagues_league ON club_leagues(league_id);
CREATE INDEX idx_team_results_competition ON team_results(competition_id);
"""


def _migration_1(conn: sqlite3.Connection) -> None:
    """Schemat startowy i lista państw z flagami."""
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO countries (code, name) VALUES (?, ?)", COUNTRIES.items()
    )


def _migration_2(conn: sqlite3.Connection) -> None:
    """Statystyki zawodnika w sezonie w podziale na rozgrywki.

    Kolumny matches/goals/assists w seasons zostają sumą za sezon: gdy sezon ma
    rozbicie na rozgrywki, suma jest liczona z niego przy każdym zapisie.
    """
    conn.executescript(
        """
        CREATE TABLE season_stats (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            season_id       INTEGER NOT NULL REFERENCES seasons(id) ON DELETE CASCADE,
            competition_id  INTEGER NOT NULL
                            REFERENCES competitions(id) ON DELETE CASCADE,
            matches         INTEGER NOT NULL DEFAULT 0,
            goals           INTEGER NOT NULL DEFAULT 0,
            assists         INTEGER NOT NULL DEFAULT 0,
            UNIQUE (season_id, competition_id)
        );
        CREATE INDEX idx_season_stats_competition ON season_stats(competition_id);
        """
    )


def _migration_3(conn: sqlite3.Connection) -> None:
    """Wychowanek: zawodnik z akademii prowadzonego klubu."""
    conn.execute("ALTER TABLE players ADD COLUMN is_academy INTEGER NOT NULL DEFAULT 0")


def _migration_4(conn: sqlite3.Connection) -> None:
    """Potencjał z gry (od FC 27 widoczny w grze). Puste = szacunek aplikacji."""
    conn.execute("ALTER TABLE seasons ADD COLUMN potential INTEGER")


def _migration_5(conn: sqlite3.Connection) -> None:
    """Ligi z kilkoma turniejami w sezonie (np. Apertura i Clausura w Meksyku)
    i z mistrzem wyłanianym w fazie play-off.

    Wynik zespołu dostaje turniej (phase, pusty dla zwykłej ligi), a ten sam
    sezon i rozgrywki mogą mieć osobny wynik w każdym turnieju.
    """
    conn.executescript(
        """
        ALTER TABLE competitions ADD COLUMN split_names TEXT;
        ALTER TABLE competitions ADD COLUMN has_playoffs INTEGER NOT NULL DEFAULT 0;

        CREATE TABLE team_results_new (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            career_id        INTEGER NOT NULL REFERENCES careers(id) ON DELETE CASCADE,
            season           TEXT    NOT NULL,
            club_id          INTEGER NOT NULL REFERENCES clubs(id),
            competition_id   INTEGER NOT NULL REFERENCES competitions(id),
            phase            TEXT    NOT NULL DEFAULT '',
            league_position  INTEGER,
            stage            TEXT,
            wins             INTEGER,
            draws            INTEGER,
            losses           INTEGER,
            goals_for        INTEGER,
            goals_against    INTEGER,
            UNIQUE (career_id, season, competition_id, phase)
        );
        INSERT INTO team_results_new (
            id, career_id, season, club_id, competition_id, league_position, stage,
            wins, draws, losses, goals_for, goals_against
        )
        SELECT id, career_id, season, club_id, competition_id, league_position, stage,
               wins, draws, losses, goals_for, goals_against
        FROM team_results;
        DROP TABLE team_results;
        ALTER TABLE team_results_new RENAME TO team_results;
        CREATE INDEX idx_team_results_competition ON team_results(competition_id);
        """
    )


MIGRATIONS = [_migration_1, _migration_2, _migration_3, _migration_4, _migration_5]
SCHEMA_VERSION = len(MIGRATIONS)


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._migrated = False

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Połączenie w transakcji: zatwierdzane na końcu, wycofywane przy błędzie.

        Przy pierwszym połączeniu schemat jest doprowadzany do aktualnej wersji.
        """
        if not self._migrated:
            self.migrate()
        with self._open() as conn:
            yield conn

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Połączenie należy do jednego żądania, ale FastAPI może je obsłużyć
        # w innym wątku niż ten, w którym zależność je otworzyła.
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def migrate(self) -> int:
        """Wykonuje brakujące migracje i zwraca wersję schematu."""
        with self._open() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for number, migration in enumerate(MIGRATIONS, start=1):
                if number > version:
                    migration(conn)
                    conn.execute(f"PRAGMA user_version = {number}")
        self._migrated = True
        return max(version, SCHEMA_VERSION)

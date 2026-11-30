"""Połączenie z bazą SQLite i migracje schematu.

Schemat jest zgodny z bazą z wersji Streamlit (``data/career.db``), więc starą bazę
wystarczy skopiować do katalogu danych. Wersja schematu jest zapisana
w ``PRAGMA user_version``.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from careertracker.domain.countries import COUNTRIES, NAME_TO_CODE

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    display_name  TEXT,
    position      TEXT    NOT NULL,
    nationality   TEXT,
    game          INTEGER NOT NULL,
    managed_club  TEXT    NOT NULL,
    original_club TEXT,
    is_favorite   INTEGER NOT NULL DEFAULT 0,
    is_generated  INTEGER NOT NULL DEFAULT 0,
    squad_status  TEXT,
    left_to       TEXT,
    left_season   TEXT
);

CREATE TABLE IF NOT EXISTS seasons (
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
"""


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _migration_1(conn: sqlite3.Connection) -> None:
    """Schemat startowy, także dla baz ze starszych wersji aplikacji Streamlit."""
    conn.executescript(SCHEMA)

    if "position" not in _columns(conn, "seasons"):
        conn.execute("ALTER TABLE seasons ADD COLUMN position TEXT")
        conn.execute(
            """
            UPDATE seasons
            SET position = (
                SELECT p.position FROM players p WHERE p.id = seasons.player_id
            )
            WHERE position IS NULL
            """
        )

    players = _columns(conn, "players")
    if "is_generated" not in players:
        conn.execute(
            "ALTER TABLE players ADD COLUMN is_generated INTEGER NOT NULL DEFAULT 0"
        )
    for column in ("squad_status", "left_to", "left_season"):
        if column not in players:
            conn.execute(f"ALTER TABLE players ADD COLUMN {column} TEXT")

    # Narodowości zapisane pełną nazwą zamieniane na kody flag.
    rows = conn.execute(
        "SELECT DISTINCT nationality FROM players "
        "WHERE nationality IS NOT NULL AND TRIM(nationality) != ''"
    ).fetchall()
    for row in rows:
        value = row["nationality"]
        code = NAME_TO_CODE.get(value.strip().lower())
        if value not in COUNTRIES and code:
            conn.execute(
                "UPDATE players SET nationality = ? WHERE nationality = ?",
                (code, value),
            )


def _migration_2(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_seasons_player ON seasons(player_id)")


MIGRATIONS = [_migration_1, _migration_2]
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

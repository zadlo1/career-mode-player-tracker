"""Zapytania do bazy. Każda funkcja dostaje otwarte połączenie (transakcję)."""

import sqlite3
from dataclasses import dataclass

PLAYER_FIELDS = (
    "name",
    "display_name",
    "position",
    "nationality",
    "game",
    "managed_club",
    "original_club",
    "is_generated",
)
SEASON_FIELDS = (
    "season",
    "position",
    "age",
    "ovr",
    "value_eur",
    "matches",
    "goals",
    "assists",
)


class DuplicateSeasonError(ValueError):
    """Zawodnik ma już sezon o tej nazwie."""


@dataclass
class PlayerData:
    name: str
    display_name: str | None
    position: str
    nationality: str | None
    game: int
    managed_club: str
    original_club: str | None
    is_generated: bool = False


@dataclass
class SeasonData:
    season: str
    position: str | None
    age: int | None
    ovr: int | None
    value_eur: int | None
    matches: int = 0
    goals: int = 0
    assists: int = 0


def _values(data, fields) -> list:
    values = [getattr(data, f) for f in fields]
    return [int(v) if isinstance(v, bool) else v for v in values]


# ---------- zawodnicy ----------

PLAYERS_QUERY = """
SELECT p.id, p.name,
       COALESCE(NULLIF(TRIM(p.display_name), ''), p.name) AS shown_name,
       p.display_name,
       COALESCE(NULLIF(TRIM(ls.position), ''), p.position) AS position,
       p.position AS start_position,
       p.nationality, p.game, p.managed_club, p.original_club, p.is_favorite,
       p.is_generated, p.squad_status, p.left_to, p.left_season,
       ls.season AS last_season, ls.age, ls.ovr, ls.value_eur, pk.peak_age,
       agg.max_ovr, agg.max_value, agg.seasons_count,
       COALESCE(agg.matches, 0) AS matches,
       COALESCE(agg.goals, 0) AS goals,
       COALESCE(agg.assists, 0) AS assists
FROM players p
LEFT JOIN seasons ls ON ls.id = (
    SELECT s.id FROM seasons s WHERE s.player_id = p.id
    ORDER BY s.season DESC LIMIT 1
)
LEFT JOIN (
    SELECT player_id, MAX(ovr) AS max_ovr, MAX(value_eur) AS max_value,
           COUNT(*) AS seasons_count, SUM(matches) AS matches,
           SUM(goals) AS goals, SUM(assists) AS assists
    FROM seasons GROUP BY player_id
) agg ON agg.player_id = p.id
LEFT JOIN (
    SELECT s.player_id, MIN(s.age) AS peak_age
    FROM seasons s
    JOIN (SELECT player_id, MAX(ovr) AS best_ovr FROM seasons GROUP BY player_id) mx
      ON mx.player_id = s.player_id AND s.ovr = mx.best_ovr
    GROUP BY s.player_id
) pk ON pk.player_id = p.id
"""


def list_players(conn: sqlite3.Connection) -> list[dict]:
    """Zawodnicy z danymi z ostatniego sezonu i sumami ze wszystkich sezonów."""
    rows = conn.execute(PLAYERS_QUERY + " ORDER BY shown_name COLLATE NOCASE")
    return [dict(r) for r in rows]


def get_player(conn: sqlite3.Connection, player_id: int) -> dict | None:
    row = conn.execute(PLAYERS_QUERY + " WHERE p.id = ?", (player_id,)).fetchone()
    return dict(row) if row else None


def add_player(conn: sqlite3.Connection, data: PlayerData) -> int:
    cur = conn.execute(
        f"INSERT INTO players ({', '.join(PLAYER_FIELDS)}) "
        f"VALUES ({', '.join('?' * len(PLAYER_FIELDS))})",
        _values(data, PLAYER_FIELDS),
    )
    return cur.lastrowid


def update_player(conn: sqlite3.Connection, player_id: int, data: PlayerData) -> None:
    assignments = ", ".join(f"{f} = ?" for f in PLAYER_FIELDS)
    conn.execute(
        f"UPDATE players SET {assignments} WHERE id = ?",
        [*_values(data, PLAYER_FIELDS), player_id],
    )


def delete_player(conn: sqlite3.Connection, player_id: int) -> None:
    conn.execute("DELETE FROM players WHERE id = ?", (player_id,))


def set_favorite(conn: sqlite3.Connection, player_id: int, value: bool) -> None:
    conn.execute(
        "UPDATE players SET is_favorite = ? WHERE id = ?", (int(value), player_id)
    )


def set_player_status(
    conn: sqlite3.Connection, player_id: int, status, left_to, left_season
) -> None:
    conn.execute(
        "UPDATE players SET squad_status = ?, left_to = ?, left_season = ? "
        "WHERE id = ?",
        (status, left_to, left_season, player_id),
    )


def games(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute("SELECT DISTINCT game FROM players ORDER BY game DESC")
    return [r["game"] for r in rows]


def managed_clubs(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT managed_club FROM players ORDER BY managed_club COLLATE NOCASE"
    )
    return [r["managed_club"] for r in rows]


def all_clubs(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT managed_club AS club FROM players
        UNION
        SELECT original_club FROM players
        WHERE original_club IS NOT NULL AND TRIM(original_club) != ''
        ORDER BY club COLLATE NOCASE
        """
    )
    return [r["club"] for r in rows]


# ---------- sezony ----------

SEASON_COLUMNS = "id, player_id, " + ", ".join(SEASON_FIELDS)


def player_seasons(conn: sqlite3.Connection, player_id: int) -> list[dict]:
    rows = conn.execute(
        f"SELECT {SEASON_COLUMNS} FROM seasons WHERE player_id = ? ORDER BY season",
        (player_id,),
    )
    return [dict(r) for r in rows]


def all_seasons(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        f"SELECT {SEASON_COLUMNS} FROM seasons ORDER BY player_id, season"
    )
    return [dict(r) for r in rows]


def get_season(conn: sqlite3.Connection, season_id: int) -> dict | None:
    row = conn.execute(
        f"SELECT {SEASON_COLUMNS} FROM seasons WHERE id = ?", (season_id,)
    ).fetchone()
    return dict(row) if row else None


def add_season(conn: sqlite3.Connection, player_id: int, data: SeasonData) -> int:
    try:
        cur = conn.execute(
            f"INSERT INTO seasons (player_id, {', '.join(SEASON_FIELDS)}) "
            f"VALUES (?, {', '.join('?' * len(SEASON_FIELDS))})",
            [player_id, *_values(data, SEASON_FIELDS)],
        )
    except sqlite3.IntegrityError as error:
        raise DuplicateSeasonError(data.season) from error
    return cur.lastrowid


def update_season(conn: sqlite3.Connection, season_id: int, data: SeasonData) -> None:
    assignments = ", ".join(f"{f} = ?" for f in SEASON_FIELDS)
    try:
        conn.execute(
            f"UPDATE seasons SET {assignments} WHERE id = ?",
            [*_values(data, SEASON_FIELDS), season_id],
        )
    except sqlite3.IntegrityError as error:
        raise DuplicateSeasonError(data.season) from error


def delete_season(conn: sqlite3.Connection, season_id: int) -> None:
    conn.execute("DELETE FROM seasons WHERE id = ?", (season_id,))


def update_season_stats(conn: sqlite3.Connection, changes: list[tuple]) -> None:
    """changes: krotki (mecze, gole, asysty, id_sezonu)."""
    conn.executemany(
        "UPDATE seasons SET matches = ?, goals = ?, assists = ? WHERE id = ?", changes
    )


def career_seasons(conn: sqlite3.Connection, game: int, club: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT s.season FROM seasons s JOIN players p ON p.id = s.player_id
        WHERE p.game = ? AND p.managed_club = ? ORDER BY s.season
        """,
        (game, club),
    )
    return [r["season"] for r in rows]


def career_season_rows(
    conn: sqlite3.Connection, game: int, club: str, season: str
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT s.id AS season_id, p.id AS player_id,
               COALESCE(NULLIF(TRIM(p.display_name), ''), p.name) AS shown_name,
               COALESCE(NULLIF(TRIM(s.position), ''), p.position) AS position,
               s.matches, s.goals, s.assists
        FROM seasons s JOIN players p ON p.id = s.player_id
        WHERE p.game = ? AND p.managed_club = ? AND s.season = ?
        ORDER BY shown_name COLLATE NOCASE
        """,
        (game, club, season),
    )
    return [dict(r) for r in rows]

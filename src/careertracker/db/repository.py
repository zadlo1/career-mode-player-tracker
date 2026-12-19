"""Zawodnicy i ich sezony. Każda funkcja dostaje otwarte połączenie (transakcję)."""

import sqlite3
from dataclasses import dataclass

from careertracker.db.catalog import execute

PLAYER_FIELDS = (
    "career_id",
    "name",
    "display_name",
    "position",
    "nationality_id",
    "origin_club_id",
    "is_generated",
    "is_academy",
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
    "potential",
)


class DuplicateSeasonError(ValueError):
    """Zawodnik ma już sezon o tej nazwie."""


@dataclass
class PlayerData:
    career_id: int
    name: str
    display_name: str | None
    position: str
    nationality_id: int | None = None
    origin_club_id: int | None = None
    is_generated: bool = False
    is_academy: bool = False


@dataclass
class SeasonData:
    """Sezon w klubie kariery (klub wynika z tego, kogo prowadził menedżer)."""

    season: str
    position: str | None
    age: int | None
    ovr: int | None
    value_eur: int | None
    matches: int = 0
    goals: int = 0
    assists: int = 0
    potential: int | None = None  # POT z gry (FC 27+); None = szacunek aplikacji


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
       p.career_id, r.game, r.manager_name,
       p.nationality_id, nc.code AS nationality_code, nc.name AS nationality_name,
       p.origin_club_id, ok.name AS origin_club,
       p.is_favorite, p.is_generated, p.is_academy, p.squad_status,
       p.left_to_club_id, lk.name AS left_to_club, p.left_season,
       ls.season AS last_season, ls.age, ls.ovr, ls.value_eur,
       ls.potential, pk.peak_age,
       agg.max_ovr, agg.max_value, agg.seasons_count,
       COALESCE(agg.matches, 0) AS matches,
       COALESCE(agg.goals, 0) AS goals,
       COALESCE(agg.assists, 0) AS assists
FROM players p
JOIN careers r ON r.id = p.career_id
LEFT JOIN countries nc ON nc.id = p.nationality_id
LEFT JOIN clubs ok ON ok.id = p.origin_club_id
LEFT JOIN clubs lk ON lk.id = p.left_to_club_id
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


def list_players(conn: sqlite3.Connection, where: str = "", params=()) -> list[dict]:
    """Zawodnicy z danymi z ostatniego sezonu i sumami ze wszystkich sezonów."""
    sql = PLAYERS_QUERY + (f" WHERE {where}" if where else "")
    rows = conn.execute(sql + " ORDER BY shown_name COLLATE NOCASE", params)
    return [dict(r) for r in rows]


def get_player(conn: sqlite3.Connection, player_id: int) -> dict | None:
    players = list_players(conn, "p.id = ?", (player_id,))
    return players[0] if players else None


def add_player(conn: sqlite3.Connection, data: PlayerData) -> int:
    return execute(
        conn,
        f"INSERT INTO players ({', '.join(PLAYER_FIELDS)}) "
        f"VALUES ({', '.join('?' * len(PLAYER_FIELDS))})",
        _values(data, PLAYER_FIELDS),
    ).lastrowid


def update_player(conn: sqlite3.Connection, player_id: int, data: PlayerData) -> None:
    assignments = ", ".join(f"{f} = ?" for f in PLAYER_FIELDS)
    execute(
        conn,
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
    conn: sqlite3.Connection, player_id: int, status, left_to_club_id, left_season
) -> None:
    execute(
        conn,
        "UPDATE players SET squad_status = ?, left_to_club_id = ?, left_season = ? "
        "WHERE id = ?",
        (status, left_to_club_id, left_season, player_id),
    )


# ---------- sezony ----------

SEASON_COLUMNS = """
s.id, s.player_id, p.career_id, s.season, s.position, s.age,
s.ovr, s.value_eur, s.matches, s.goals, s.assists, s.potential
"""
SEASON_FROM = "FROM seasons s JOIN players p ON p.id = s.player_id"


def player_seasons(conn: sqlite3.Connection, player_id: int) -> list[dict]:
    rows = conn.execute(
        f"SELECT {SEASON_COLUMNS} {SEASON_FROM} "
        "WHERE s.player_id = ? ORDER BY s.season",
        (player_id,),
    )
    return [dict(r) for r in rows]


def all_seasons(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        f"SELECT {SEASON_COLUMNS} {SEASON_FROM} ORDER BY s.player_id, s.season"
    )
    return [dict(r) for r in rows]


def get_season(conn: sqlite3.Connection, season_id: int) -> dict | None:
    row = conn.execute(
        f"SELECT {SEASON_COLUMNS} {SEASON_FROM} WHERE s.id = ?", (season_id,)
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


def career_seasons(conn: sqlite3.Connection, career_id: int) -> list[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT s.season FROM seasons s JOIN players p ON p.id = s.player_id
        WHERE p.career_id = ? ORDER BY s.season
        """,
        (career_id,),
    )
    return [r["season"] for r in rows]


def career_season_rows(
    conn: sqlite3.Connection, career_id: int, season: str
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT s.id AS season_id, p.id AS player_id,
               COALESCE(NULLIF(TRIM(p.display_name), ''), p.name) AS shown_name,
               COALESCE(NULLIF(TRIM(s.position), ''), p.position) AS position,
               s.matches, s.goals, s.assists
        FROM seasons s JOIN players p ON p.id = s.player_id
        WHERE p.career_id = ? AND s.season = ?
        ORDER BY shown_name COLLATE NOCASE
        """,
        (career_id, season),
    )
    return [dict(r) for r in rows]


# ---------- transfery ----------

TRANSFER_FIELDS = ("season", "kind", "from_club_id", "to_club_id", "fee_eur")


@dataclass
class TransferData:
    season: str
    kind: str  # transfer, free, loan, loan_return
    from_club_id: int | None
    to_club_id: int | None
    fee_eur: int | None = None


TRANSFERS_QUERY = """
SELECT t.id, t.player_id, t.season, t.kind, t.fee_eur,
       t.from_club_id, fk.name AS from_club, t.to_club_id, tk.name AS to_club
FROM transfers t
LEFT JOIN clubs fk ON fk.id = t.from_club_id
LEFT JOIN clubs tk ON tk.id = t.to_club_id
"""


def player_transfers(conn: sqlite3.Connection, player_id: int) -> list[dict]:
    rows = conn.execute(
        TRANSFERS_QUERY + " WHERE t.player_id = ? ORDER BY t.season, t.id",
        (player_id,),
    )
    return [dict(r) for r in rows]


def add_transfer(conn: sqlite3.Connection, player_id: int, data: TransferData) -> int:
    return execute(
        conn,
        f"INSERT INTO transfers (player_id, {', '.join(TRANSFER_FIELDS)}) "
        f"VALUES (?, {', '.join('?' * len(TRANSFER_FIELDS))})",
        [player_id, *(getattr(data, f) for f in TRANSFER_FIELDS)],
    ).lastrowid


def delete_transfer(conn: sqlite3.Connection, player_id: int, transfer_id: int) -> None:
    conn.execute(
        "DELETE FROM transfers WHERE id = ? AND player_id = ?", (transfer_id, player_id)
    )


# ---------- statystyki w rozgrywkach ----------

STATS_QUERY = """
SELECT st.id, st.season_id, st.competition_id, st.matches, st.goals, st.assists,
       l.name AS competition_name, l.type AS competition_type,
       c.code AS competition_country_code
FROM season_stats st
JOIN competitions l ON l.id = st.competition_id
LEFT JOIN countries c ON c.id = l.country_id
"""
STATS_ORDER = """
ORDER BY CASE l.type WHEN 'league' THEN 0 WHEN 'cup' THEN 1
         WHEN 'continental' THEN 2 ELSE 3 END, l.name
"""


def season_stats(conn: sqlite3.Connection, season_ids) -> dict:
    """{id sezonu: [statystyki w rozgrywkach]} dla podanych sezonów."""
    ids = list(season_ids)
    if not ids:
        return {}
    marks = ", ".join("?" * len(ids))
    rows = conn.execute(
        f"{STATS_QUERY} WHERE st.season_id IN ({marks}) {STATS_ORDER}", ids
    )
    result = {}
    for row in rows:
        result.setdefault(row["season_id"], []).append(dict(row))
    return result


def all_season_stats(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(STATS_QUERY + STATS_ORDER)]


def set_season_stats(conn: sqlite3.Connection, season_id: int, stats: dict) -> None:
    """Zastępuje rozbicie sezonu: {id rozgrywek: (mecze, gole, asysty)}.

    Puste rozbicie usuwa je i zostawia sumy w sezonie bez zmian; niepuste
    przelicza sumy sezonu.
    """
    conn.execute("DELETE FROM season_stats WHERE season_id = ?", (season_id,))
    if not stats:
        return
    conn.executemany(
        "INSERT INTO season_stats (season_id, competition_id, matches, goals, assists) "
        "VALUES (?, ?, ?, ?, ?)",
        [(season_id, cid, *values) for cid, values in stats.items()],
    )
    totals = [sum(values[i] for values in stats.values()) for i in range(3)]
    conn.execute(
        "UPDATE seasons SET matches = ?, goals = ?, assists = ? WHERE id = ?",
        (*totals, season_id),
    )


def career_transfers(
    conn: sqlite3.Connection, career_id: int, limit: int = 8
) -> list[dict]:
    """Ostatnie transfery zawodników kariery (od najnowszego sezonu)."""
    rows = conn.execute(
        """
        SELECT t.id, t.player_id, t.season, t.kind, t.fee_eur,
               COALESCE(NULLIF(TRIM(p.display_name), ''), p.name) AS shown_name,
               t.from_club_id, fk.name AS from_club, t.to_club_id, tk.name AS to_club
        FROM transfers t
        JOIN players p ON p.id = t.player_id
        LEFT JOIN clubs fk ON fk.id = t.from_club_id
        LEFT JOIN clubs tk ON tk.id = t.to_club_id
        WHERE p.career_id = ?
        ORDER BY t.season DESC, t.id DESC LIMIT ?
        """,
        (career_id, limit),
    )
    return [dict(r) for r in rows]

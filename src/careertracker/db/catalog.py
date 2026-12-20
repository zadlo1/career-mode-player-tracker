"""Słowniki: państwa, rozgrywki, kluby (z historią lig), kariery i wyniki zespołu."""

import sqlite3
from dataclasses import dataclass

from careertracker.domain.seasons import season_key


class InUseError(ValueError):
    """Rekordu nie można usunąć, bo inne dane się do niego odwołują."""


class DuplicateError(ValueError):
    """Taki rekord już istnieje."""


def _rows(cursor) -> list[dict]:
    return [dict(r) for r in cursor]


def _one(cursor) -> dict | None:
    row = cursor.fetchone()
    return dict(row) if row else None


def execute(conn: sqlite3.Connection, sql: str, params=()) -> sqlite3.Cursor:
    """Wykonuje zapis, zamieniając błędy więzów SQLite na czytelne wyjątki."""
    try:
        return conn.execute(sql, params)
    except sqlite3.IntegrityError as error:
        if "UNIQUE" in str(error):
            raise DuplicateError(str(error)) from error
        if "FOREIGN KEY" in str(error):
            raise InUseError(str(error)) from error
        raise


# ---------- państwa ----------

COUNTRY_STATS = """
SELECT c.id, c.code, c.name,
       (SELECT COUNT(*) FROM competitions l WHERE l.country_id = c.id) AS leagues,
       (SELECT COUNT(*) FROM clubs k WHERE k.country_id = c.id) AS clubs,
       (SELECT COUNT(*) FROM players p WHERE p.nationality_id = c.id) AS players
FROM countries c
"""


def list_countries(conn: sqlite3.Connection) -> list[dict]:
    return _rows(conn.execute(COUNTRY_STATS + " ORDER BY c.name"))


def get_country(conn: sqlite3.Connection, country_id: int) -> dict | None:
    return _one(conn.execute(COUNTRY_STATS + " WHERE c.id = ?", (country_id,)))


def add_country(conn: sqlite3.Connection, name: str, code: str | None) -> int:
    return execute(
        conn, "INSERT INTO countries (name, code) VALUES (?, ?)", (name, code)
    ).lastrowid


# ---------- rozgrywki ----------


@dataclass
class CompetitionData:
    name: str
    type: str
    country_id: int | None = None
    tier: int | None = None
    region: str | None = None
    # turnieje w sezonie oddzielone przecinkami, np. "Apertura, Clausura"
    split_names: str | None = None
    has_playoffs: bool = False  # mistrz z fazy play-off zamiast z 1. miejsca


COMPETITIONS_QUERY = """
SELECT l.id, l.name, l.type, l.tier, l.region, l.country_id,
       l.split_names, l.has_playoffs,
       c.name AS country_name, c.code AS country_code
FROM competitions l LEFT JOIN countries c ON c.id = l.country_id
"""
COMPETITION_ORDER = """
ORDER BY CASE l.type WHEN 'continental' THEN 0 ELSE 1 END, c.name,
         CASE l.type WHEN 'league' THEN 0 WHEN 'cup' THEN 1 ELSE 2 END,
         COALESCE(l.tier, 99), l.name COLLATE NOCASE
"""


def list_competitions(
    conn: sqlite3.Connection, country_id: int | None = None, type: str | None = None
) -> list[dict]:
    conditions, params = [], []
    if country_id:
        conditions.append("l.country_id = ?")
        params.append(country_id)
    if type:
        conditions.append("l.type = ?")
        params.append(type)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    return _rows(
        conn.execute(f"{COMPETITIONS_QUERY} {where} {COMPETITION_ORDER}", params)
    )


def list_leagues(conn: sqlite3.Connection, country_id: int | None = None) -> list[dict]:
    return list_competitions(conn, country_id, "league")


def get_competition(conn: sqlite3.Connection, competition_id: int) -> dict | None:
    return _one(conn.execute(COMPETITIONS_QUERY + " WHERE l.id = ?", (competition_id,)))


def _check_unique(conn, data: CompetitionData, competition_id=None) -> None:
    """SQLite nie pilnuje unikalności z pustym państwem, więc robimy to tutaj."""
    row = conn.execute(
        "SELECT id FROM competitions "
        "WHERE name = ? AND country_id IS ? AND id IS NOT ?",
        (data.name, data.country_id, competition_id),
    ).fetchone()
    if row:
        raise DuplicateError(data.name)


def add_competition(conn: sqlite3.Connection, data: CompetitionData) -> int:
    _check_unique(conn, data)
    return execute(
        conn,
        "INSERT INTO competitions "
        "(name, type, country_id, tier, region, split_names, has_playoffs) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            data.name,
            data.type,
            data.country_id,
            data.tier,
            data.region,
            data.split_names,
            int(data.has_playoffs),
        ),
    ).lastrowid


def update_competition(
    conn: sqlite3.Connection, competition_id: int, data: CompetitionData
) -> None:
    _check_unique(conn, data, competition_id)
    execute(
        conn,
        "UPDATE competitions SET name = ?, type = ?, country_id = ?, tier = ?, "
        "region = ?, split_names = ?, has_playoffs = ? WHERE id = ?",
        (
            data.name,
            data.type,
            data.country_id,
            data.tier,
            data.region,
            data.split_names,
            int(data.has_playoffs),
            competition_id,
        ),
    )


def competition_usage(conn: sqlite3.Connection, competition_id: int) -> int:
    """Ile wyników zespołu i statystyk zawodników jest w tych rozgrywkach."""
    return sum(
        conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE competition_id = ?", (competition_id,)
        ).fetchone()[0]
        for table in ("team_results", "season_stats")
    )


def delete_competition(conn: sqlite3.Connection, competition_id: int) -> None:
    """Usuwa rozgrywki (z historią lig klubów); z wynikami zespołu się nie da."""
    execute(conn, "DELETE FROM competitions WHERE id = ?", (competition_id,))


# ---------- kluby ----------


@dataclass
class ClubData:
    name: str
    country_id: int
    short_name: str | None = None


CLUBS_QUERY = """
SELECT k.id, k.name, k.short_name, k.country_id,
       c.name AS country_name, c.code AS country_code
FROM clubs k JOIN countries c ON c.id = k.country_id
"""


def list_clubs(conn: sqlite3.Connection, country_id: int | None = None) -> list[dict]:
    where, params = ("", ())
    if country_id:
        where, params = "WHERE k.country_id = ?", (country_id,)
    return _rows(
        conn.execute(
            f"{CLUBS_QUERY} {where} ORDER BY k.name COLLATE NOCASE, c.name", params
        )
    )


def get_club(conn: sqlite3.Connection, club_id: int) -> dict | None:
    return _one(conn.execute(CLUBS_QUERY + " WHERE k.id = ?", (club_id,)))


def add_club(conn: sqlite3.Connection, data: ClubData) -> int:
    return execute(
        conn,
        "INSERT INTO clubs (name, short_name, country_id) VALUES (?, ?, ?)",
        (data.name, data.short_name, data.country_id),
    ).lastrowid


def update_club(conn: sqlite3.Connection, club_id: int, data: ClubData) -> None:
    execute(
        conn,
        "UPDATE clubs SET name = ?, short_name = ?, country_id = ? WHERE id = ?",
        (data.name, data.short_name, data.country_id, club_id),
    )


def club_usage(conn: sqlite3.Connection, club_id: int) -> dict:
    """Ile razy klub jest używany (kariery blokują usunięcie)."""
    count = {
        "careers": "SELECT COUNT(*) FROM career_clubs WHERE club_id = ?",
        "results": "SELECT COUNT(*) FROM team_results WHERE club_id = ?",
        "players": "SELECT COUNT(*) FROM players WHERE origin_club_id = ? "
        "OR left_to_club_id = ?",
        "transfers": "SELECT COUNT(*) FROM transfers "
        "WHERE from_club_id = ? OR to_club_id = ?",
    }
    return {
        key: conn.execute(sql, (club_id,) * sql.count("?")).fetchone()[0]
        for key, sql in count.items()
    }


def delete_club(conn: sqlite3.Connection, club_id: int) -> None:
    """Usuwa klub; zawodnicy i sezony tracą tylko odwołanie do niego.

    Klubu prowadzonego w karierze albo z wynikami nie można usunąć (InUseError).
    """
    execute(conn, "DELETE FROM clubs WHERE id = ?", (club_id,))


# ---------- historia lig klubu ----------


def club_league_history(conn: sqlite3.Connection, club_id: int) -> list[dict]:
    """Wpisy "od sezonu X w lidze Y", od najstarszego."""
    return _rows(
        conn.execute(
            """
            SELECT cl.id, cl.from_season, cl.league_id, l.name AS league_name,
                   l.tier, c.code AS country_code
            FROM club_leagues cl
            JOIN competitions l ON l.id = cl.league_id
            LEFT JOIN countries c ON c.id = l.country_id
            WHERE cl.club_id = ? ORDER BY cl.from_season
            """,
            (club_id,),
        )
    )


def all_career_clubs(conn: sqlite3.Connection) -> list[dict]:
    return _rows(
        conn.execute(
            "SELECT cc.career_id, cc.club_id, cc.from_season, k.name AS club_name "
            "FROM career_clubs cc JOIN clubs k ON k.id = cc.club_id "
            "ORDER BY cc.career_id, cc.from_season"
        )
    )


def all_club_leagues(conn: sqlite3.Connection) -> list[dict]:
    return _rows(
        conn.execute(
            "SELECT club_id, league_id, from_season FROM club_leagues "
            "ORDER BY club_id, from_season"
        )
    )


def set_club_league(
    conn: sqlite3.Connection, club_id: int, league_id: int, from_season: str
) -> None:
    """Od sezonu ``from_season`` klub gra w lidze (nadpisuje wpis z tego sezonu)."""
    execute(
        conn,
        """
        INSERT INTO club_leagues (club_id, league_id, from_season) VALUES (?, ?, ?)
        ON CONFLICT (club_id, from_season) DO UPDATE SET league_id = excluded.league_id
        """,
        (club_id, league_id, from_season),
    )


def delete_club_league(conn: sqlite3.Connection, club_id: int, entry_id: int) -> None:
    conn.execute(
        "DELETE FROM club_leagues WHERE id = ? AND club_id = ?", (entry_id, club_id)
    )


def league_clubs(conn: sqlite3.Connection, league_id: int) -> list[dict]:
    """Kluby, które kiedykolwiek grały w lidze, z sezonami wejścia do niej."""
    return _rows(
        conn.execute(
            CLUBS_QUERY
            + """
            WHERE k.id IN (SELECT club_id FROM club_leagues WHERE league_id = ?)
            ORDER BY k.name COLLATE NOCASE
            """,
            (league_id,),
        )
    )


# ---------- kariery ----------


@dataclass
class CareerData:
    game: int
    manager_name: str
    manager_nationality_id: int | None = None
    name: str | None = None


CAREERS_QUERY = """
SELECT r.id, r.game, r.name, r.manager_name, r.manager_nationality_id,
       c.name AS manager_country, c.code AS manager_country_code,
       cc.club_id, k.name AS club_name, cc.from_season AS club_since,
       (SELECT COUNT(*) FROM players p WHERE p.career_id = r.id) AS players
FROM careers r
LEFT JOIN countries c ON c.id = r.manager_nationality_id
LEFT JOIN career_clubs cc ON cc.id = (
    SELECT x.id FROM career_clubs x WHERE x.career_id = r.id
    ORDER BY x.from_season DESC LIMIT 1
)
LEFT JOIN clubs k ON k.id = cc.club_id
"""


def list_careers(conn: sqlite3.Connection) -> list[dict]:
    """Kariery z aktualnym (ostatnim) klubem menedżera."""
    return _rows(
        conn.execute(CAREERS_QUERY + " ORDER BY r.game DESC, r.manager_name, r.id")
    )


def get_career(conn: sqlite3.Connection, career_id: int) -> dict | None:
    return _one(conn.execute(CAREERS_QUERY + " WHERE r.id = ?", (career_id,)))


def add_career(conn: sqlite3.Connection, data: CareerData) -> int:
    return execute(
        conn,
        "INSERT INTO careers (game, manager_name, manager_nationality_id, name) "
        "VALUES (?, ?, ?, ?)",
        (data.game, data.manager_name, data.manager_nationality_id, data.name),
    ).lastrowid


def update_career(conn: sqlite3.Connection, career_id: int, data: CareerData) -> None:
    execute(
        conn,
        "UPDATE careers SET game = ?, manager_name = ?, manager_nationality_id = ?, "
        "name = ? WHERE id = ?",
        (
            data.game,
            data.manager_name,
            data.manager_nationality_id,
            data.name,
            career_id,
        ),
    )


def delete_career(conn: sqlite3.Connection, career_id: int) -> None:
    """Usuwa karierę razem z jej klubami, wynikami, zawodnikami i ich sezonami."""
    conn.execute("DELETE FROM careers WHERE id = ?", (career_id,))


def games(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute("SELECT DISTINCT game FROM careers ORDER BY 1 DESC")
    return [r[0] for r in rows]


# ---------- kluby menedżera ----------


def career_clubs(conn: sqlite3.Connection, career_id: int) -> list[dict]:
    """Wpisy "od sezonu X prowadzę klub Y", od najstarszego."""
    return _rows(
        conn.execute(
            """
            SELECT cc.id, cc.club_id, cc.from_season, k.name AS club_name,
                   c.code AS country_code
            FROM career_clubs cc
            JOIN clubs k ON k.id = cc.club_id
            JOIN countries c ON c.id = k.country_id
            WHERE cc.career_id = ? ORDER BY cc.from_season
            """,
            (career_id,),
        )
    )


def set_career_club(
    conn: sqlite3.Connection, career_id: int, club_id: int, from_season: str
) -> None:
    execute(
        conn,
        """
        INSERT INTO career_clubs (career_id, club_id, from_season) VALUES (?, ?, ?)
        ON CONFLICT (career_id, from_season) DO UPDATE SET club_id = excluded.club_id
        """,
        (career_id, club_id, from_season),
    )


def delete_career_club(conn: sqlite3.Connection, career_id: int, entry_id: int) -> None:
    conn.execute(
        "DELETE FROM career_clubs WHERE id = ? AND career_id = ?", (entry_id, career_id)
    )


# ---------- wyniki zespołu ----------

RESULT_FIELDS = (
    "season",
    "club_id",
    "competition_id",
    "phase",
    "league_position",
    "stage",
    "wins",
    "draws",
    "losses",
    "goals_for",
    "goals_against",
)


@dataclass
class ResultData:
    season: str
    club_id: int
    competition_id: int
    league_position: int | None = None
    stage: str | None = None  # etap pucharu albo fazy play-off ligi
    wins: int | None = None
    draws: int | None = None
    losses: int | None = None
    goals_for: int | None = None
    goals_against: int | None = None
    phase: str = ""  # turniej w lidze z kilkoma turniejami (np. Apertura)


RESULTS_QUERY = """
SELECT t.id, t.career_id, t.season, t.club_id, k.name AS club_name,
       t.competition_id, l.name AS competition_name, l.type AS competition_type,
       l.country_id AS competition_country_id, c.code AS competition_country_code,
       l.has_playoffs AS competition_playoffs, l.split_names AS competition_splits,
       t.phase, t.league_position, t.stage, t.wins, t.draws, t.losses,
       t.goals_for, t.goals_against
FROM team_results t
JOIN clubs k ON k.id = t.club_id
JOIN competitions l ON l.id = t.competition_id
LEFT JOIN countries c ON c.id = l.country_id
"""


def list_results(conn: sqlite3.Connection, where: str = "", params=()) -> list[dict]:
    sql = RESULTS_QUERY + (f" WHERE {where}" if where else "")
    return _rows(
        conn.execute(
            sql + " ORDER BY t.season, CASE l.type WHEN 'league' THEN 0 "
            "WHEN 'cup' THEN 1 WHEN 'continental' THEN 2 ELSE 3 END, l.name, "
            # turnieje w kolejności z ustawień ligi (Apertura przed Clausurą)
            "instr(COALESCE(l.split_names, ''), t.phase)",
            params,
        )
    )


def get_result(conn: sqlite3.Connection, result_id: int) -> dict | None:
    rows = list_results(conn, "t.id = ?", (result_id,))
    return rows[0] if rows else None


def save_result(conn: sqlite3.Connection, career_id: int, data: ResultData) -> int:
    """Dodaje wynik albo nadpisuje wynik tej kariery w tych rozgrywkach, sezonie
    i turnieju."""
    values = [getattr(data, f) for f in RESULT_FIELDS]
    keys = ("season", "competition_id", "phase")
    updates = ", ".join(f"{f} = excluded.{f}" for f in RESULT_FIELDS if f not in keys)
    return execute(
        conn,
        f"INSERT INTO team_results (career_id, {', '.join(RESULT_FIELDS)}) "
        f"VALUES (?, {', '.join('?' * len(RESULT_FIELDS))}) "
        "ON CONFLICT (career_id, season, competition_id, phase) "
        f"DO UPDATE SET {updates}",
        [career_id, *values],
    ).lastrowid


def delete_result(conn: sqlite3.Connection, career_id: int, result_id: int) -> None:
    conn.execute(
        "DELETE FROM team_results WHERE id = ? AND career_id = ?",
        (result_id, career_id),
    )


def latest_season(conn: sqlite3.Connection) -> str | None:
    """Najnowszy sezon zapisany w bazie (sezony zawodników, wyniki, kluby kariery)."""
    labels = [
        row[0]
        for row in conn.execute(
            "SELECT season FROM seasons UNION SELECT season FROM team_results "
            "UNION SELECT from_season FROM career_clubs"
        )
    ]
    return max(labels, key=season_key) if labels else None

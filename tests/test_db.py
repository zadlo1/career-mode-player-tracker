import sqlite3

import pytest

from careertracker.db import repository as repo
from careertracker.db.database import SCHEMA_VERSION, Database
from conftest import player_data, season_data

OLD_STREAMLIT_SCHEMA = """
CREATE TABLE players (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, display_name TEXT,
    position TEXT NOT NULL, nationality TEXT, game INTEGER NOT NULL,
    managed_club TEXT NOT NULL, original_club TEXT,
    is_favorite INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE seasons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    season TEXT NOT NULL, age INTEGER, ovr INTEGER, value_eur INTEGER,
    matches INTEGER NOT NULL DEFAULT 0, goals INTEGER NOT NULL DEFAULT 0,
    assists INTEGER NOT NULL DEFAULT 0, UNIQUE (player_id, season)
);
INSERT INTO players (name, position, nationality, game, managed_club)
VALUES ('Jan Kowalski', 'CB', 'Polska', 26, 'Lech');
INSERT INTO seasons (player_id, season, age, ovr) VALUES (1, '2026/27', 20, 70);
"""


def test_new_database_gets_current_schema(db):
    assert db.migrate() == SCHEMA_VERSION
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert repo.list_players(conn) == []


def test_old_streamlit_database_is_upgraded_without_losing_data(tmp_path):
    path = tmp_path / "career.db"
    raw = sqlite3.connect(path)
    raw.executescript(OLD_STREAMLIT_SCHEMA)
    raw.close()

    db = Database(path)
    with db.connect() as conn:
        player = repo.get_player(conn, 1)
        season = repo.player_seasons(conn, 1)[0]
    assert player["nationality"] == "PL"  # nazwa kraju zamieniona na kod flagi
    assert player["is_generated"] == 0
    assert player["squad_status"] is None
    assert season["position"] == "CB"  # pozycja sezonu uzupełniona z zawodnika
    assert db.migrate() == SCHEMA_VERSION


def test_migrations_are_idempotent(db):
    db.migrate()
    db.migrate()
    with Database(db.path).connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_player_list_has_last_season_and_totals(db):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(display_name="Kowal"))
        repo.add_season(conn, pid, season_data("2026/27", 18, 62, 800_000))
        repo.add_season(conn, pid, season_data("2027/28", 19, 70, 5_000_000))
        repo.add_season(conn, pid, season_data("2028/29", 20, 69, 4_000_000))
        p = repo.list_players(conn)[0]
    assert p["shown_name"] == "Kowal"
    assert (p["age"], p["ovr"], p["last_season"]) == (20, 69, "2028/29")
    assert (p["max_ovr"], p["max_value"], p["peak_age"]) == (70, 5_000_000, 19)
    assert (p["matches"], p["goals"], p["assists"]) == (90, 30, 12)
    assert p["seasons_count"] == 3


def test_player_without_seasons_has_zero_totals(db):
    with db.connect() as conn:
        repo.add_player(conn, player_data())
        p = repo.list_players(conn)[0]
    assert (p["matches"], p["goals"], p["assists"]) == (0, 0, 0)
    assert p["max_ovr"] is None
    assert p["position"] == "ST"


def test_duplicate_season_is_rejected(db):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data())
        repo.add_season(conn, pid, season_data("2026/27"))
        with pytest.raises(repo.DuplicateSeasonError):
            repo.add_season(conn, pid, season_data("2026/27"))


def test_failed_transaction_is_rolled_back(db):
    with pytest.raises(RuntimeError), db.connect() as conn:
        repo.add_player(conn, player_data())
        raise RuntimeError
    with db.connect() as conn:
        assert repo.list_players(conn) == []


def test_deleting_player_deletes_seasons(db):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data())
        repo.add_season(conn, pid, season_data())
        repo.delete_player(conn, pid)
        assert repo.all_seasons(conn) == []


def test_clubs_and_games_lists(db):
    with db.connect() as conn:
        repo.add_player(conn, player_data())
        repo.add_player(
            conn, player_data(game=25, managed_club="Arka", original_club="")
        )
        assert repo.games(conn) == [26, 25]
        assert repo.managed_clubs(conn) == ["Arka", "Lech Poznań"]
        assert repo.all_clubs(conn) == ["Arka", "Lech Poznań", "Wisła Kraków"]


def test_career_season_rows(db):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data())
        sid = repo.add_season(conn, pid, season_data("2026/27", position=None))
        repo.add_player(conn, player_data(managed_club="Inny"))
        assert repo.career_seasons(conn, 26, "Lech Poznań") == ["2026/27"]
        rows = repo.career_season_rows(conn, 26, "Lech Poznań", "2026/27")
        assert [(r["season_id"], r["position"]) for r in rows] == [(sid, "ST")]
        repo.update_season_stats(conn, [(5, 1, 2, sid)])
        assert repo.get_season(conn, sid)["matches"] == 5

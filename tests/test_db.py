import sqlite3

import pytest

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.db.database import SCHEMA_VERSION, Database
from careertracker.domain.countries import COUNTRIES
from conftest import player_data, season_data


def test_new_database_has_schema_and_countries(db):
    assert db.migrate() == SCHEMA_VERSION
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert len(cat.list_countries(conn)) == len(COUNTRIES)
        assert repo.list_players(conn) == []


def test_migrations_are_idempotent(db):
    db.migrate()
    db.migrate()
    with Database(db.path).connect() as conn:
        assert len(cat.list_countries(conn)) == len(COUNTRIES)


def test_competitions(db, world):
    with db.connect() as conn:
        leagues = cat.list_leagues(conn)
        assert [c["name"] for c in leagues] == ["Ekstraklasa", "I liga"]
        everything = cat.list_competitions(conn)
        assert everything[0]["name"] == "Liga Mistrzów"  # kontynentalne na górze
        assert everything[0]["country_id"] is None
        cup = cat.get_competition(conn, world["cup"])
        assert (cup["type"], cup["country_name"]) == ("cup", "Polska")
        # kilka pucharów w jednym kraju to nie problem
        cat.add_competition(
            conn, cat.CompetitionData("Superpuchar", "cup", world["pl"])
        )
        with pytest.raises(cat.DuplicateError):
            cat.add_competition(
                conn, cat.CompetitionData("Puchar Polski", "cup", world["pl"])
            )
        with pytest.raises(cat.DuplicateError):  # unikalność także bez państwa
            cat.add_competition(
                conn, cat.CompetitionData("Liga Mistrzów", "continental")
            )


def test_club_league_history_with_promotion(db, world):
    with db.connect() as conn:
        wisla = world["wisla"]
        cat.set_club_league(conn, wisla, world["first_league"], "2026/27")
        cat.set_club_league(conn, wisla, world["ekstraklasa"], "2028/29")
        history = cat.club_league_history(conn, wisla)
        assert [(h["from_season"], h["league_name"]) for h in history] == [
            ("2026/27", "I liga"),
            ("2028/29", "Ekstraklasa"),
        ]
        # ten sam sezon nadpisuje wpis
        cat.set_club_league(conn, wisla, world["first_league"], "2028/29")
        assert len(cat.club_league_history(conn, wisla)) == 2
        assert {c["id"] for c in cat.league_clubs(conn, world["first_league"])} == {
            wisla
        }


def test_duplicate_club_in_same_country(db, world):
    with db.connect() as conn, pytest.raises(cat.DuplicateError):
        cat.add_club(conn, cat.ClubData("Lech Poznań", world["pl"]))


def test_career_with_club_changes(db, world):
    with db.connect() as conn:
        career = world["career"]
        cat.set_career_club(conn, career, world["wisla"], "2028/29")
        row = cat.get_career(conn, career)
        assert (row["manager_name"], row["manager_country"]) == ("Jan Trener", "Polska")
        assert (row["club_name"], row["club_since"]) == ("Wisła Kraków", "2028/29")
        assert [c["club_name"] for c in cat.career_clubs(conn, career)] == [
            "Lech Poznań",
            "Wisła Kraków",
        ]
        assert cat.club_usage(conn, world["lech"])["careers"] == 1


def test_results_are_upserted_per_competition_and_season(db, world):
    with db.connect() as conn:
        career, lech = world["career"], world["lech"]
        league = cat.ResultData(
            "2026/27", lech, world["ekstraklasa"], 3, None, 18, 6, 10
        )
        cat.save_result(conn, career, league)
        cat.save_result(
            conn, career, cat.ResultData("2026/27", lech, world["cup"], None, "winner")
        )
        corrected = cat.ResultData(
            "2026/27", lech, world["ekstraklasa"], 1, None, 22, 6, 6
        )
        cat.save_result(conn, career, corrected)
        results = cat.list_results(conn, "t.career_id = ?", (career,))
        assert [
            (r["competition_name"], r["league_position"], r["stage"]) for r in results
        ] == [
            ("Ekstraklasa", 1, None),
            ("Puchar Polski", None, "winner"),
        ]
        assert cat.competition_usage(conn, world["cup"]) == 1
        cat.delete_result(conn, career, results[1]["id"])
        assert len(cat.list_results(conn)) == 1


def test_player_list_has_last_season_and_totals(db, world):
    with db.connect() as conn:
        pid = repo.add_player(
            conn,
            player_data(
                world["career"],
                display_name="Kowal",
                nationality_id=world["pl"],
                origin_club_id=world["wisla"],
            ),
        )
        repo.add_season(conn, pid, season_data("2026/27", 18, 62, 800_000))
        repo.add_season(conn, pid, season_data("2027/28", 19, 70, 5_000_000))
        repo.add_season(conn, pid, season_data("2028/29", 20, 69, 4_000_000))
        p = repo.list_players(conn)[0]
    assert p["shown_name"] == "Kowal"
    assert (p["nationality_code"], p["origin_club"], p["manager_name"]) == (
        "PL",
        "Wisła Kraków",
        "Jan Trener",
    )
    assert (p["age"], p["ovr"], p["last_season"]) == (20, 69, "2028/29")
    assert (p["max_ovr"], p["max_value"], p["peak_age"]) == (70, 5_000_000, 19)
    assert (p["matches"], p["goals"], p["assists"]) == (90, 30, 12)


def test_duplicate_season_is_rejected(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        repo.add_season(conn, pid, season_data("2026/27"))
        with pytest.raises(repo.DuplicateSeasonError):
            repo.add_season(conn, pid, season_data("2026/27"))


def test_transfers(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        loan = repo.TransferData("2027/28", "loan", world["lech"], world["wisla"])
        tid = repo.add_transfer(conn, pid, loan)
        repo.add_transfer(
            conn,
            pid,
            repo.TransferData(
                "2026/27", "transfer", world["wisla"], world["lech"], 2_000_000
            ),
        )
        transfers = repo.player_transfers(conn, pid)
        assert [(t["season"], t["kind"], t["to_club"]) for t in transfers] == [
            ("2026/27", "transfer", "Lech Poznań"),
            ("2027/28", "loan", "Wisła Kraków"),
        ]
        repo.delete_transfer(conn, pid, tid)
        assert len(repo.player_transfers(conn, pid)) == 1


def test_deleting_club_keeps_players_but_not_career_clubs(db, world):
    with db.connect() as conn:
        pid = repo.add_player(
            conn, player_data(world["career"], origin_club_id=world["wisla"])
        )
        cat.delete_club(conn, world["wisla"])
        assert repo.get_player(conn, pid)["origin_club_id"] is None
        with pytest.raises(cat.InUseError):
            cat.delete_club(conn, world["lech"])  # prowadzony w karierze


def test_deleting_career_removes_players_and_results(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        repo.add_season(conn, pid, season_data())
        result = cat.ResultData("2026/27", world["lech"], world["cup"], None, "final")
        cat.save_result(conn, world["career"], result)
        cat.delete_career(conn, world["career"])
        assert repo.list_players(conn) == [] and repo.all_seasons(conn) == []
        assert cat.list_results(conn) == []


def test_failed_transaction_is_rolled_back(db, world):
    with pytest.raises(RuntimeError), db.connect() as conn:
        repo.add_player(conn, player_data(world["career"]))
        raise RuntimeError
    with db.connect() as conn:
        assert repo.list_players(conn) == []


def test_career_season_rows(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        sid = repo.add_season(conn, pid, season_data("2026/27", position=None))
        assert repo.career_seasons(conn, world["career"]) == ["2026/27"]
        rows = repo.career_season_rows(conn, world["career"], "2026/27")
        assert [(r["season_id"], r["position"]) for r in rows] == [(sid, "ST")]
        repo.update_season_stats(conn, [(5, 1, 2, sid)])
        assert repo.get_season(conn, sid)["matches"] == 5
        assert repo.all_seasons(conn)[0]["career_id"] == world["career"]


def test_season_stats_replace_and_recompute_totals(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        sid = repo.add_season(conn, pid, season_data("2026/27"))
        repo.set_season_stats(
            conn, sid, {world["ekstraklasa"]: (30, 12, 4), world["ucl"]: (8, 5, 1)}
        )
        season = repo.get_season(conn, sid)
        assert (season["matches"], season["goals"], season["assists"]) == (38, 17, 5)
        stats = repo.season_stats(conn, [sid])[sid]
        assert [s["competition_name"] for s in stats] == [
            "Ekstraklasa",
            "Liga Mistrzów",
        ]
        assert cat.competition_usage(conn, world["ucl"]) == 1
        repo.set_season_stats(conn, sid, {})
        assert repo.season_stats(conn, [sid]) == {}
        repo.set_season_stats(conn, sid, {world["cup"]: (2, 1, 0)})
        repo.delete_season(conn, sid)
        assert repo.all_season_stats(conn) == []
        assert repo.season_stats(conn, []) == {}


def test_database_from_first_version_gets_new_tables(tmp_path):
    from careertracker.db import database

    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.row_factory = sqlite3.Row
    database._migration_1(raw)
    raw.execute("PRAGMA user_version = 1")
    raw.commit()
    raw.close()
    with Database(path).connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert repo.all_season_stats(conn) == []


def test_tournament_results_are_stored_per_phase(db, world):
    with db.connect() as conn:
        mx = cat.add_competition(
            conn,
            cat.CompetitionData(
                "Liga MX", "league", world["pl"], 1, None, "Apertura, Clausura", True
            ),
        )
        competition = cat.get_competition(conn, mx)
        assert (competition["split_names"], competition["has_playoffs"]) == (
            "Apertura, Clausura",
            1,
        )
        for phase, position, stage in (
            ("Clausura", 2, "winner"),
            ("Apertura", 1, "sf"),
        ):
            data = cat.ResultData(
                "2026/27", world["lech"], mx, position, stage, phase=phase
            )
            cat.save_result(conn, world["career"], data)
        corrected = cat.ResultData(
            "2026/27", world["lech"], mx, 3, "qf", phase="Apertura"
        )
        cat.save_result(conn, world["career"], corrected)
        rows = cat.list_results(conn)
        assert [(r["phase"], r["league_position"], r["stage"]) for r in rows] == [
            ("Apertura", 3, "qf"),  # kolejność z ustawień ligi
            ("Clausura", 2, "winner"),
        ]
        assert rows[0]["competition_playoffs"] == 1


def test_migration_from_version_4_keeps_results(tmp_path):
    from careertracker.db import database

    path = tmp_path / "v4.db"
    raw = sqlite3.connect(path)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    for migration in database.MIGRATIONS[:4]:
        migration(raw)
    raw.execute("PRAGMA user_version = 4")
    raw.execute(
        "INSERT INTO competitions (name, type, country_id) VALUES ('Liga', 'league', 1)"
    )
    raw.execute("INSERT INTO clubs (name, country_id) VALUES ('Klub', 1)")
    raw.execute("INSERT INTO careers (game, manager_name) VALUES (26, 'Jan')")
    raw.execute(
        "INSERT INTO team_results (career_id, season, club_id, competition_id, "
        "league_position) VALUES (1, '2026/27', 1, 1, 1)"
    )
    raw.commit()
    raw.close()
    with Database(path).connect() as conn:
        rows = cat.list_results(conn)
        assert [(r["phase"], r["league_position"]) for r in rows] == [("", 1)]

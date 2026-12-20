from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.services import transfers as svc
from conftest import player_data


def test_sale_from_career_club_marks_player_as_left(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        sale = repo.TransferData(
            "2027/28", "transfer", world["lech"], world["wisla"], 5_000_000
        )
        repo.add_transfer(conn, pid, sale)
        assert (
            svc.apply_transfer(conn, repo.get_player(conn, pid), sale)
            == "zawodnik odszedł z kadry"
        )
        player = repo.get_player(conn, pid)
        assert (
            player["squad_status"],
            player["left_to_club"],
            player["left_season"],
        ) == (
            "left",
            "Wisła Kraków",
            "2027/28",
        )
        back = repo.TransferData("2029/30", "transfer", world["wisla"], world["lech"])
        assert svc.apply_transfer(conn, player, back) == "zawodnik wrócił do kadry"
        assert repo.get_player(conn, pid)["squad_status"] is None


def test_loans_and_other_clubs_do_not_change_status(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        player = repo.get_player(conn, pid)
        loan = repo.TransferData("2027/28", "loan", world["lech"], world["wisla"])
        assert svc.apply_transfer(conn, player, loan) is None
        elsewhere = repo.TransferData("2027/28", "transfer", world["wisla"], None)
        assert svc.apply_transfer(conn, player, elsewhere) is None
        before_career = repo.TransferData(
            "2020/21", "transfer", world["lech"], world["wisla"]
        )
        assert svc.apply_transfer(conn, player, before_career) is None
        assert repo.get_player(conn, pid)["squad_status"] is None


def test_record_departure_skips_duplicates_and_same_club(db, world):
    with db.connect() as conn:
        pid = repo.add_player(conn, player_data(world["career"]))
        assert svc.record_departure(
            conn, pid, "2027/28", world["lech"], world["wisla"], 1
        )
        assert not svc.record_departure(
            conn, pid, "2027/28", world["lech"], world["wisla"]
        )
        assert not svc.record_departure(
            conn, pid, "2027/28", world["lech"], world["lech"]
        )
        assert not svc.record_departure(conn, pid, "2027/28", world["lech"], None)
        assert len(repo.player_transfers(conn, pid)) == 1
        assert svc.career_club_at(conn, world["career"], "2030/31") == world["lech"]
        assert svc.career_club_at(conn, world["career"], "2020/21") is None
        assert cat.get_career(conn, world["career"])["club_id"] == world["lech"]


def test_away_rows_and_timeline():
    transfers = [
        {"season": "2025/26", "kind": "transfer", "from_club_id": 9, "to_club_id": 1},
        {"season": "2027/28", "kind": "loan", "from_club_id": 1, "to_club_id": 2},
        {
            "season": "2028/29",
            "kind": "loan_return",
            "from_club_id": 2,
            "to_club_id": 1,
        },
        {"season": "2029/30", "kind": "transfer", "from_club_id": 1, "to_club_id": 3},
        {"season": "2024/25", "kind": "transfer", "from_club_id": 8, "to_club_id": 9},
    ]
    away = svc.away_rows(transfers, lambda season: 1)  # klub kariery: 1
    assert [(t["season"], t["to_club_id"]) for t in away] == [
        ("2027/28", 2),  # wypożyczenie
        ("2029/30", 3),  # sprzedaż
        ("2024/25", 9),  # przejście między innymi klubami przed przyjściem
    ]
    seasons = [{"season": "2026/27"}, {"season": "2029/30"}]
    timeline = svc.season_timeline(seasons, away)
    assert [(r["season"], r["row_kind"]) for r in timeline] == [
        ("2024/25", "away"),
        ("2026/27", "season"),
        ("2027/28", "away"),
        ("2029/30", "season"),  # najpierw sezon u nas, potem sprzedaż
        ("2029/30", "away"),
    ]

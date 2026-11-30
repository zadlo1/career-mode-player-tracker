from careertracker.domain import competitions as comp
from careertracker.domain.leagues import (
    CareerClubIndex,
    LeagueIndex,
    history_periods,
    league_at,
)
from careertracker.domain.seasons import season_key

HISTORY = [
    {"club_id": 1, "league_id": 20, "from_season": "2028/29"},  # awans
    {"club_id": 1, "league_id": 10, "from_season": "2026/27"},
]


def test_league_at_follows_promotions_and_relegations():
    assert league_at(HISTORY, "2025/26") is None  # przed pierwszym wpisem
    assert league_at(HISTORY, "2026/27") == 10
    assert league_at(HISTORY, "2027/28") == 10
    assert league_at(HISTORY, "2028/29") == 20
    assert league_at(HISTORY, "2035/36") == 20


def test_league_index_for_many_clubs():
    index = LeagueIndex(
        [*HISTORY, {"club_id": 2, "league_id": 30, "from_season": "2026"}]
    )
    assert index.league_of(1, "2029/30") == 20
    assert index.league_of(2, "2027") == 30
    assert index.league_of(3, "2027/28") is None
    assert index.league_of(None, "2027/28") is None


def test_career_club_index():
    index = CareerClubIndex(
        [
            {"career_id": 7, "club_id": 1, "from_season": "2026/27"},
            {"career_id": 7, "club_id": 2, "from_season": "2029/30"},
        ]
    )
    assert index.club_of(7, "2028/29") == 1
    assert index.club_of(7, "2029/30") == 2


def test_history_periods():
    periods = history_periods(HISTORY)
    assert [(p["from_season"], p["until"]) for p in periods] == [
        ("2026/27", "2028/29"),
        ("2028/29", None),
    ]
    assert history_periods([]) == []


def test_season_key_orders_formats():
    seasons = ["2027/28", "2026", "2026/27", "2025/26"]
    assert sorted(seasons, key=season_key) == ["2025/26", "2026", "2026/27", "2027/28"]


def test_trophies_and_result_text():
    assert comp.is_trophy("league", 1, None)
    assert not comp.is_trophy("league", 2, None)
    assert comp.is_trophy("cup", None, "winner")
    assert comp.is_trophy("continental", None, "winner")
    assert not comp.is_trophy("cup", None, "final")
    assert comp.result_text("league", 3, None) == "3. miejsce"
    assert comp.result_text("continental", None, "qf") == "Ćwierćfinał"
    assert comp.result_text("cup", None, None) == "-"
    assert comp.balance_points(20, 5) == 65

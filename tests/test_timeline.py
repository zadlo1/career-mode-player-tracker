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


def test_playoff_league_champion_is_playoff_winner():
    # Liga MX: 1. miejsce w tabeli to nie tytuł, tytuł daje wygrana liguilla
    assert not comp.is_trophy("league", 1, None, playoffs=True)
    assert not comp.is_trophy("league", 1, "final", playoffs=True)
    assert comp.is_trophy("league", 5, "winner", playoffs=True)
    assert (
        comp.result_text("league", 3, "sf", playoffs=True)
        == "3. miejsce · play-off: Półfinał"
    )
    assert (
        comp.result_text("league", 7, "winner", playoffs=True)
        == "7. miejsce · play-off: mistrz"
    )
    assert comp.result_text("league", 12, None, playoffs=True) == "12. miejsce"


def test_split_names_and_labels():
    assert comp.split_names(" Apertura, Clausura ,") == ["Apertura", "Clausura"]
    assert comp.split_names(None) == []
    result = {
        "competition_name": "Liga MX",
        "competition_type": "league",
        "competition_playoffs": 1,
        "league_position": 2,
        "stage": "winner",
        "phase": "Apertura",
    }
    assert comp.competition_label(result) == "Liga MX · Apertura"
    assert comp.result_trophy(result)
    assert comp.describe_result(result) == "2. miejsce · play-off: mistrz"
    assert comp.competition_label(result | {"phase": ""}) == "Liga MX"

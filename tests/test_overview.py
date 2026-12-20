from careertracker.services import overview


def result(
    career, season, kind="league", position=None, stage=None, w=0, d=0, lo=0, gf=0, ga=0
):
    return {
        "career_id": career,
        "season": season,
        "competition_type": kind,
        "competition_playoffs": 0,
        "league_position": position,
        "stage": stage,
        "wins": w,
        "draws": d,
        "losses": lo,
        "goals_for": gf,
        "goals_against": ga,
    }


CAREERS = [{"id": 1, "manager_name": "A"}, {"id": 2, "manager_name": "B"}]
RESULTS = [
    result(1, "2026/27", position=1, w=20, d=5, lo=5, gf=60, ga=20),
    result(1, "2026/27", "cup", stage="winner", w=5, gf=12, ga=2),
    result(1, "2027/28", "continental", stage="winner", w=8, d=2, gf=20, ga=8),
    result(2, "2026/27", position=4, w=10, d=10, lo=10, gf=30, ga=30),
]
STINTS = [
    {"career_id": 1, "from_season": "2026/27", "club_name": "Lech"},
    {"career_id": 1, "from_season": "2028/29", "club_name": "Arsenal"},
    {"career_id": 2, "from_season": "2026/27", "club_name": "Necaxa"},
]
PLAYERS = [
    {"id": 7, "career_id": 1, "max_ovr": 80, "shown_name": "X"},
    {"id": 8, "career_id": 1, "max_ovr": 85, "shown_name": "Y"},
    {"id": 9, "career_id": 2, "max_ovr": None, "shown_name": "Z"},
]
SEASONS = [{"career_id": 2, "season": "2025/26"}]


def test_summaries():
    first, second = overview.summarize_careers(
        CAREERS, RESULTS, STINTS, PLAYERS, SEASONS
    )
    assert first.clubs == ["Lech", "Arsenal"]
    assert (first.seasons, first.first_season, first.last_season) == (
        3,
        "2026/27",
        "2028/29",
    )
    assert (first.wins, first.draws, first.losses, first.matches) == (33, 7, 5, 45)
    assert (first.goals_for, first.goals_against) == (92, 30)
    assert [first.trophies_of(k) for k in ("league", "cup", "continental")] == [1, 1, 1]
    assert first.best_player["id"] == 8 and first.players == 2
    assert round(first.win_rate, 3) == round(33 / 45, 3)
    assert (second.seasons, second.first_season) == (
        2,
        "2025/26",
    )  # sezon zawodnika też
    assert second.best_player is None and second.trophies == []


def test_leaders():
    summaries = overview.summarize_careers(CAREERS, RESULTS, STINTS, PLAYERS, SEASONS)
    leaders = overview.leaders(summaries)
    assert leaders["trophies"] == 1 and leaders["win_rate"] == 1
    empty = overview.summarize_careers(CAREERS, [], [], [], [])
    assert overview.leaders(empty)["trophies"] is None

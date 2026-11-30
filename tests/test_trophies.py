from careertracker.services import trophies as svc


def result(
    season, name, comp_id, kind="cup", position=None, stage=None, career=1, club=1
):
    return {
        "career_id": career,
        "season": season,
        "club_id": club,
        "competition_id": comp_id,
        "competition_name": name,
        "competition_type": kind,
        "league_position": position,
        "stage": stage,
    }


RESULTS = [
    result("2026/27", "Ekstraklasa", 1, "league", position=1),
    result("2026/27", "Puchar Polski", 2, stage="winner"),
    result("2027/28", "Ekstraklasa", 1, "league", position=1),
    result("2027/28", "Puchar Polski", 2, stage="final"),  # finał to nie trofeum
    result("2028/29", "Premier League", 3, "league", position=1, club=2),
    result("2026/27", "Ekstraklasa", 1, "league", position=1, career=2),  # inna kariera
]


def season(player, label, club=1, career=1, matches=0):
    return {
        "player_id": player,
        "season": label,
        "career_id": career,
        "club_id": club,
        "matches": matches,
    }


def test_player_gets_team_trophies_from_seasons_in_squad():
    seasons = [
        season(1, "2026/27"),  # 0 meczów: wystarczy być w kadrze
        season(1, "2027/28"),
        season(2, "2027/28"),
        season(3, "2028/29", club=1),  # w tym sezonie kariera grała innym klubem
    ]
    won = svc.trophies_by_player(seasons, RESULTS)
    assert [(t["season"], t["competition_name"]) for t in won[1]] == [
        ("2026/27", "Ekstraklasa"),
        ("2026/27", "Puchar Polski"),
        ("2027/28", "Ekstraklasa"),
    ]
    assert len(won[2]) == 1
    assert 3 not in won


def test_cabinet_and_summary():
    won = svc.trophies_by_player([season(1, "2026/27"), season(1, "2027/28")], RESULTS)[
        1
    ]
    cabinet = svc.cabinet(won)
    assert [(c["name"], c["seasons"]) for c in cabinet] == [
        ("Ekstraklasa", ["2026/27", "2027/28"]),
        ("Puchar Polski", ["2026/27"]),
    ]
    assert svc.summary(won) == "2× Ekstraklasa, 1× Puchar Polski"
    assert svc.cabinet([]) == [] and svc.summary([]) == ""

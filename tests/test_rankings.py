from careertracker.services import rankings as svc


def player(pid, name, position):
    return {
        "id": pid,
        "shown_name": name,
        "position": position,
        "start_position": position,
    }


def season(pid, label, matches=0, goals=0, assists=0, ovr=None, value=None, **extra):
    return {
        "player_id": pid,
        "career_id": 1,
        "season": label,
        "club_id": extra.get("club", 1),
        "position": extra.get("position"),
        "age": extra.get("age"),
        "ovr": ovr,
        "value_eur": value,
        "matches": matches,
        "goals": goals,
        "assists": assists,
    }


PLAYERS = [
    player(1, "Napastnik", "ST"),
    player(2, "Obrońca", "CB"),
    player(3, "Bramkarz", "GK"),
]
SEASONS = [
    season(1, "2026/27", 30, 20, 5, ovr=70, value=5_000_000, age=20),
    season(1, "2027/28", 10, 9, 1, ovr=76, value=12_000_000, age=21),
    season(2, "2026/27", 30, 2, 6, ovr=68, value=3_000_000, age=22),
    season(2, "2027/28", 20, 1, 1, ovr=69, position="CDM", club=2),
    season(3, "2026/27", 30, 12, 0, ovr=75),
]


def by_key(rankings):
    return {r.key: r for r in rankings}


def values(ranking):
    return [(row.player["shown_name"], row.value_text) for row in ranking.rows]


def test_player_rankings():
    rankings = by_key(svc.build_rankings(PLAYERS, SEASONS))
    assert values(rankings["scorers"]) == [("Napastnik", "29"), ("Obrońca", "3")]
    assert rankings["scorers"].rows[0].detail_text == "40 meczów"
    assert values(rankings["clean_sheets"]) == [("Bramkarz", "12")]
    assert values(rankings["clean_sheets_rate"]) == [("Bramkarz", "40%")]
    assert values(rankings["assists"])[0] == ("Obrońca", "7")
    assert values(rankings["value"])[0] == ("Napastnik", "12.000.000 €")
    assert rankings["value"].rows[0].detail_text == "sezon 2027/28, wiek 21, OVR 76"
    assert values(rankings["growth"]) == [("Napastnik", "+6"), ("Obrońca", "+1")]
    goals_rate = rankings["goals_rate"].rows[0]
    assert goals_rate.value_text == "0,72"
    assert goals_rate.detail_text == "29 goli · 40 meczów"


def test_rate_rankings_respect_minimum_matches():
    rankings = by_key(svc.build_rankings(PLAYERS, SEASONS, min_matches=60))
    assert rankings["goals_rate"].rows == []


def test_position_filter_uses_current_and_season_position():
    rankings = by_key(svc.build_rankings(PLAYERS, SEASONS, position="DEF"))
    assert "clean_sheets" not in rankings
    # obrońca liczony tylko za sezon na pozycji CB (drugi grał jako CDM)
    assert values(rankings["assists"]) == [("Obrońca", "6")]


def test_goalkeeper_filter_shows_only_keeper_rankings():
    keys = [r.key for r in svc.build_rankings(PLAYERS, SEASONS, position="GK")]
    assert "scorers" not in keys and "clean_sheets" in keys


def test_season_rankings():
    rankings = by_key(svc.build_rankings(PLAYERS, SEASONS, mode="seasons"))
    assert values(rankings["ga"])[0] == ("Napastnik", "25")
    assert rankings["ga"].rows[0].detail_text == "2026/27 · 20 G + 5 A · 30 meczów"
    assert values(rankings["jump"]) == [("Napastnik", "+6"), ("Obrońca", "+1")]
    assert rankings["clean_sheets_rate"].rows[0].detail_text == (
        "2026/27 · 12 czystych kont · 30 meczów"
    )


def test_empty_data_gives_no_rankings():
    assert svc.build_rankings([], []) == []
    assert svc.build_rankings(PLAYERS, [], mode="seasons") == []


def test_position_choices():
    assert svc.positions_for("") is None
    assert svc.positions_for("ATT") == {"LW", "RW", "CF", "ST"}
    assert svc.positions_for("CB") == {"CB"}
    assert svc.positions_for("bzdura") is None


def test_club_and_league_filters_work_per_season():
    leagues = svc.LeagueIndex(
        [
            {"club_id": 1, "league_id": 10, "from_season": "2026/27"},
            {"club_id": 1, "league_id": 20, "from_season": "2027/28"},  # spadek
        ]
    )
    by_club = svc.SeasonFilter(club_id=2)
    assert values(
        by_key(svc.build_rankings(PLAYERS, SEASONS, season_filter=by_club))["assists"]
    ) == [("Obrońca", "1")]
    in_top = svc.SeasonFilter(league_id=10, leagues=leagues)
    rankings = by_key(svc.build_rankings(PLAYERS, SEASONS, season_filter=in_top))
    # tylko sezon 2026/27 (klub 1 w lidze 10); 2027/28 klub 1 grał już w lidze 20
    assert values(rankings["scorers"]) == [("Napastnik", "20"), ("Obrońca", "2")]


def test_most_decorated_ranking():
    results = [
        {
            "career_id": 1,
            "season": "2026/27",
            "club_id": 1,
            "competition_id": 5,
            "competition_name": "Ekstraklasa",
            "competition_type": "league",
            "league_position": 1,
            "stage": None,
        }
    ]
    rankings = by_key(svc.build_rankings(PLAYERS, SEASONS, results=results))
    assert values(rankings["trophies"]) == [
        ("Bramkarz", "1"),
        ("Napastnik", "1"),
        ("Obrońca", "1"),
    ]
    assert rankings["trophies"].rows[0].detail_text == "1× Ekstraklasa"
    assert by_key(svc.build_rankings(PLAYERS, SEASONS))["trophies"].rows == []


def test_academy_ranking():
    players = [dict(p, is_academy=p["id"] != 3) for p in PLAYERS]
    rankings = by_key(svc.build_rankings(players, SEASONS))
    assert values(rankings["academy"]) == [("Napastnik", "76"), ("Obrońca", "69")]
    assert (
        rankings["academy"].rows[0].detail_text == "sezon 2027/28, wiek 21, 40 meczów"
    )

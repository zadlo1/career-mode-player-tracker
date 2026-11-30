from careertracker.services import competition_stats as svc

RESULTS = [
    {
        "competition_id": 3,
        "competition_name": "Liga Mistrzów",
        "competition_type": "continental",
    },
    {
        "competition_id": 1,
        "competition_name": "Ekstraklasa",
        "competition_type": "league",
    },
]
STATS = [
    {
        "season_id": 10,
        "competition_id": 2,
        "competition_name": "Puchar Polski",
        "competition_type": "cup",
        "matches": 4,
        "goals": 3,
        "assists": 1,
    },
    {
        "season_id": 10,
        "competition_id": 1,
        "competition_name": "Ekstraklasa",
        "competition_type": "league",
        "matches": 30,
        "goals": 12,
        "assists": 5,
    },
    {
        "season_id": 11,
        "competition_id": 1,
        "competition_name": "Ekstraklasa",
        "competition_type": "league",
        "matches": 28,
        "goals": 15,
        "assists": 2,
    },
]


def test_season_competitions_from_results_and_saved_stats():
    competitions = svc.season_competitions(RESULTS, STATS[:2])
    assert [c["name"] for c in competitions] == [
        "Ekstraklasa",
        "Puchar Polski",
        "Liga Mistrzów",
    ]


def test_parse_breakdown():
    competitions = svc.season_competitions(RESULTS)
    form = {"m_7_1": "30", "g_7_1": "12", "a_7_1": "", "m_7_3": "0"}
    breakdown, errors = svc.parse_breakdown(form, "7", competitions)
    assert errors == []
    assert breakdown == {1: (30, 12, 0)}  # Liga Mistrzów z samymi zerami pominięta
    assert svc.totals(breakdown) == (30, 12, 0)
    _, errors = svc.parse_breakdown({"g_7_3": "-1"}, "7", competitions, "Jan")
    assert errors == ["Jan: Liga Mistrzów: wpisz liczby od 0 do 999."]
    assert svc.has_breakdown_fields(form, "7", competitions)
    assert not svc.has_breakdown_fields({}, "7", competitions)


def test_current_values_and_career_breakdown():
    assert svc.current_values(STATS[:2]) == {2: (4, 3, 1), 1: (30, 12, 5)}
    summary = svc.career_breakdown({10: STATS[:2], 11: STATS[2:]})
    assert [(c["name"], c["seasons"], c["matches"], c["goals"]) for c in summary] == [
        ("Ekstraklasa", 2, 58, 27),
        ("Puchar Polski", 1, 4, 3),
    ]


def test_competition_seasons_for_rankings():
    seasons = [
        {"id": 10, "player_id": 1, "matches": 34, "goals": 15, "assists": 6},
        {"id": 11, "player_id": 1, "matches": 28, "goals": 15, "assists": 2},
        {"id": 12, "player_id": 2, "matches": 20, "goals": 9, "assists": 1},
    ]
    cup = svc.competition_seasons(seasons, STATS, 2)
    assert cup == [{"id": 10, "player_id": 1, "matches": 4, "goals": 3, "assists": 1}]

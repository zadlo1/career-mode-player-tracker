from careertracker.services import squad


def player(pid, name, position):
    return {"id": pid, "shown_name": name, "start_position": position}


PLAYERS = [
    player(1, "Bramkarz", "GK"),
    player(2, "Napastnik", "ST"),
    player(3, "Stary", "CB"),
]
SEASONS = [
    {
        "player_id": 1,
        "season": "2026/27",
        "position": None,
        "age": 30,
        "ovr": 80,
        "value_eur": 5_000_000,
        "matches": 34,
        "goals": 14,
        "assists": 0,
    },
    {
        "player_id": 2,
        "season": "2025/26",
        "position": "ST",
        "age": 18,
        "ovr": 62,
        "value_eur": 900_000,
        "matches": 10,
        "goals": 3,
        "assists": 1,
    },
    {
        "player_id": 2,
        "season": "2026/27",
        "position": "ST",
        "age": 19,
        "ovr": 68,
        "value_eur": 3_000_000,
        "matches": 30,
        "goals": 18,
        "assists": 6,
    },
    {
        "player_id": 3,
        "season": "2025/26",
        "position": "CB",
        "age": 33,
        "ovr": 75,
        "value_eur": 1_000_000,
        "matches": 30,
        "goals": 2,
        "assists": 1,
    },
]


def test_squad_contains_players_with_that_season_only():
    rows = squad.build_squad(PLAYERS, SEASONS, "2026/27")
    assert [r["player"]["shown_name"] for r in rows] == ["Bramkarz", "Napastnik"]
    assert rows[0]["position"] == "GK"  # brak pozycji w sezonie: pozycja zawodnika
    assert rows[1]["pot"] >= 68


def test_summary():
    rows = squad.build_squad(PLAYERS, SEASONS, "2026/27")
    summary = squad.summarize(rows)
    assert summary.players == 2
    assert summary.average_age == 24.5
    assert summary.total_value == 8_000_000
    # bramkarz (czyste konta w kolumnie goli) nie trafia do strzelców
    assert [r["player"]["shown_name"] for r in summary.top_scorers] == ["Napastnik"]
    assert [r["ovr"] for r in summary.top_ovr] == [80, 68]
    assert squad.summarize([]).average_age is None

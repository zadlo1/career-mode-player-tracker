import pytest

from careertracker.services import players as svc


def player(pid, name, **extra):
    base = {
        "id": pid,
        "name": name,
        "shown_name": extra.pop("shown", name),
        "career_id": 1,
        "nationality_id": 1,
        "origin_club_id": None,
        "is_favorite": 0,
        "is_generated": 0,
        "is_academy": 0,
        "squad_status": None,
        "max_ovr": 70,
    }
    return base | extra


PLAYERS = [
    player(1, "Jan Kowalski", shown="Kowal", max_ovr=80),
    player(2, "Adam Nowak", career_id=2, is_favorite=1, max_ovr=None),
    player(3, "Piotr Zieliński", nationality_id=2, is_generated=1, max_ovr=75),
    player(4, "Marek Wiśniewski", squad_status="left", max_ovr=75, origin_club_id=9),
    player(5, "Ola Lis", squad_status="retired", max_ovr=60, is_academy=1),
]


def ids(players):
    return [p["id"] for p in players]


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (svc.PlayerFilters(), [1, 4, 3, 5, 2]),  # remis: po nazwie
        (svc.PlayerFilters(search="kowal"), [1]),
        (svc.PlayerFilters(search="jan k"), [1]),  # pełne nazwisko też działa
        (svc.PlayerFilters(career_id=2), [2]),
        (svc.PlayerFilters(nationality_id=2), [3]),
        (svc.PlayerFilters(origin_club_id=9), [4]),
        (svc.PlayerFilters(favorites=True), [2]),
        (svc.PlayerFilters(type="generated"), [3]),
        (svc.PlayerFilters(type="academy"), [5]),
        (svc.PlayerFilters(type="real"), [1, 4, 5, 2]),
        (svc.PlayerFilters(status="active"), [1, 3, 2]),
        (svc.PlayerFilters(status="left"), [4]),
        (svc.PlayerFilters(status="retired"), [5]),
        (svc.PlayerFilters(desc=False), [5, 4, 3, 1, 2]),
        (svc.PlayerFilters(sort="shown_name", desc=False), [2, 1, 4, 5, 3]),
    ],
)
def test_filter_and_sort(filters, expected):
    assert ids(svc.filter_players(PLAYERS, filters)) == expected


def test_unknown_sort_falls_back_to_max_ovr():
    assert ids(svc.sort_players(PLAYERS, "drop table", True))[0] == 1


def test_status_text():
    assert svc.status_text({"squad_status": None}) == ""
    assert svc.status_text({"squad_status": "retired", "left_season": "2030"}) == (
        "zakończył karierę (2030)"
    )
    left = {"squad_status": "left", "left_to_club": "Legia", "left_season": "2030/31"}
    assert svc.status_text(left) == "odszedł do Legia (2030/31)"
    assert svc.status_text({"squad_status": "left"}) == "odszedł"


def test_season_positions_keep_goalkeepers_apart():
    assert svc.season_position_options("GK") == ["GK"]
    assert "GK" not in svc.season_position_options("ST")


def test_suggest_next_season():
    assert svc.suggest_next_season([], "CB")["position"] == "CB"
    last = {
        "season": "2026/27",
        "position": "CM",
        "age": 20,
        "ovr": 71,
        "value_eur": 3e6,
    }
    assert svc.suggest_next_season([last], "CB") == {
        "season": "2027/28",
        "position": "CM",
        "age": 21,
        "ovr": 71,
        "potential": None,
        "value": "3.000.000",
    }


PLAYER_FORM = {
    "name": " Jan Kowalski ",
    "display_name": "",
    "position": "st",
    "career_id": "1",
    "nationality_id": "3",
    "origin_club_id": "",
    "is_generated": "1",
}
CHOICES = svc.Choices(countries={3}, clubs={5}, careers={1})


def test_player_form_is_cleaned():
    data, errors = svc.parse_player_form(PLAYER_FORM, CHOICES)
    assert errors == []
    assert (data.name, data.position, data.nationality_id, data.career_id) == (
        "Jan Kowalski",
        "ST",
        3,
        1,
    )
    assert data.display_name is None and data.origin_club_id is None
    assert data.is_generated is True


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": ""}, "wymagane"),
        ({"career_id": ""}, "Kariera: pole jest wymagane"),
        ({"career_id": "7"}, "Kariera: wybierz z listy"),
        ({"position": "XX"}, "pozycję"),
        ({"nationality_id": "99"}, "Narodowość"),
        ({"origin_club_id": "abc"}, "Klub początkowy"),
    ],
)
def test_player_form_errors(change, message):
    data, errors = svc.parse_player_form(PLAYER_FORM | change, CHOICES)
    assert data is None
    assert message in " ".join(errors)


def test_status_form():
    assert svc.parse_status_form({"squad_status": ""}, {5}) == ((None, None, None), [])
    form = {"squad_status": "left", "left_to_club_id": "5", "left_season": "2030/31"}
    assert svc.parse_status_form(form, {5}) == (("left", 5, "2030/31"), [])
    retired = form | {"squad_status": "retired"}
    assert svc.parse_status_form(retired, {5})[0] == ("retired", None, "2030/31")
    assert svc.parse_status_form(form, {6})[1]
    _, errors = svc.parse_status_form(form | {"left_season": "30/31"}, {5})
    assert "Sezon odejścia" in errors[0]


SEASON_FORM = {
    "season": "2026/27",
    "position": "ST",
    "age": "19",
    "ovr": "70",
    "value_eur": "3.000.000 €",
    "matches": "",
    "goals": "4",
    "assists": "2",
}


def test_season_form_is_parsed():
    data, errors = svc.parse_season_form(SEASON_FORM, ["ST", "CB"])
    assert errors == []
    assert (data.age, data.ovr, data.value_eur) == (19, 70, 3_000_000)
    assert (data.matches, data.goals, data.assists) == (0, 4, 2)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"season": "26/27"}, "2026/27"),
        ({"position": "GK"}, "pozycję"),
        ({"age": "12"}, "14-50"),
        ({"ovr": "abc"}, "liczbę"),
        ({"ovr": ""}, "wymagane"),
        ({"value_eur": "3 mln"}, "samymi cyframi"),
        ({"goals": "-1"}, "0-999"),
    ],
)
def test_season_form_errors(change, message):
    data, errors = svc.parse_season_form(SEASON_FORM | change, ["ST"])
    assert data is None
    assert message in " ".join(errors)


def test_season_form_with_game_potential():
    data, errors = svc.parse_season_form(SEASON_FORM | {"potential": "84"}, ["ST"])
    assert errors == [] and data.potential == 84
    assert svc.parse_season_form(SEASON_FORM, ["ST"])[0].potential is None
    for bad, message in (
        ("65", "niższy niż OVR"),
        ("120", "od 1 do 99"),
        ("x", "od 1 do 99"),
    ):
        _, errors = svc.parse_season_form(SEASON_FORM | {"potential": bad}, ["ST"])
        assert message in errors[0], bad


def test_suggestion_keeps_last_potential():
    last = {
        "season": "2026/27",
        "position": "CM",
        "age": 20,
        "ovr": 71,
        "value_eur": None,
        "potential": 85,
    }
    assert svc.suggest_next_season([last], "CB")["potential"] == 85

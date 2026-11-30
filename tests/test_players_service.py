import pytest

from careertracker.services import players as svc


def player(pid, name, **extra):
    base = {
        "id": pid,
        "name": name,
        "shown_name": extra.pop("shown", name),
        "game": 26,
        "managed_club": "Lech",
        "is_favorite": 0,
        "is_generated": 0,
        "squad_status": None,
        "max_ovr": 70,
    }
    return base | extra


PLAYERS = [
    player(1, "Jan Kowalski", shown="Kowal", max_ovr=80),
    player(2, "Adam Nowak", game=25, is_favorite=1, max_ovr=None),
    player(3, "Piotr Zieliński", managed_club="Arka", is_generated=1, max_ovr=75),
    player(4, "Marek Wiśniewski", squad_status="left", max_ovr=75),
    player(5, "Ola Lis", squad_status="retired", max_ovr=60),
]


def ids(players):
    return [p["id"] for p in players]


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (svc.PlayerFilters(), [1, 4, 3, 5, 2]),  # remis: po nazwie
        (svc.PlayerFilters(search="kowal"), [1]),
        (svc.PlayerFilters(search="jan k"), [1]),  # pełne nazwisko też działa
        (svc.PlayerFilters(game=25), [2]),
        (svc.PlayerFilters(club="Arka"), [3]),
        (svc.PlayerFilters(favorites=True), [2]),
        (svc.PlayerFilters(type="generated"), [3]),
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
    left = {"squad_status": "left", "left_to": "Legia", "left_season": "2030/31"}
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
        "value": "3.000.000",
    }


PLAYER_FORM = {
    "name": " Jan Kowalski ",
    "display_name": "",
    "position": "st",
    "nationality": "pl",
    "game": "26",
    "managed_club": "Lech",
    "original_club": "",
    "is_generated": "1",
}


def test_player_form_is_cleaned():
    data, errors = svc.parse_player_form(PLAYER_FORM)
    assert errors == []
    assert (data.name, data.position, data.nationality, data.game) == (
        "Jan Kowalski",
        "ST",
        "PL",
        26,
    )
    assert data.display_name is None and data.original_club is None
    assert data.is_generated is True


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"name": ""}, "wymagane"),
        ({"game": "FC26"}, "samą liczbę"),
        ({"position": "XX"}, "pozycję"),
        ({"nationality": "Narnia"}, "narodowość"),
    ],
)
def test_player_form_errors(change, message):
    data, errors = svc.parse_player_form(PLAYER_FORM | change)
    assert data is None
    assert message in " ".join(errors)


def test_status_form():
    assert svc.parse_status_form({"squad_status": ""}) == ((None, None, None), [])
    form = {"squad_status": "left", "left_to": "Legia", "left_season": "2030/31"}
    assert svc.parse_status_form(form) == (("left", "Legia", "2030/31"), [])
    retired = form | {"squad_status": "retired"}
    assert svc.parse_status_form(retired)[0] == ("retired", None, "2030/31")
    _, errors = svc.parse_status_form(form | {"left_season": "30/31"})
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

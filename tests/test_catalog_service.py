import pytest

from careertracker.services import catalog as svc

COUNTRIES = {1, 2}


def test_country_form():
    assert svc.parse_country_form({"name": "Szkocja", "code": "gb-sct"}) == (
        ("Szkocja", "GB-SCT"),
        [],
    )
    assert svc.parse_country_form({"name": ""})[1]
    assert svc.parse_country_form({"name": "X", "code": "<b>"})[1]


@pytest.mark.parametrize(
    ("form", "expected"),
    [
        (
            {"name": "Ekstraklasa", "type": "league", "country_id": "1", "tier": "1"},
            ("league", 1, 1),
        ),
        (
            {"name": "FA Cup", "type": "cup", "country_id": "2", "tier": "3"},
            ("cup", 2, None),
        ),
        (
            {"name": "Liga Mistrzów", "type": "continental", "country_id": "1"},
            ("continental", None, None),
        ),
    ],
)
def test_competition_form(form, expected):
    data, errors = svc.parse_competition_form(form, COUNTRIES)
    assert errors == []
    assert (data.type, data.country_id, data.tier) == expected


@pytest.mark.parametrize(
    ("form", "message"),
    [
        ({"name": "", "type": "league", "country_id": "1"}, "Nazwa"),
        ({"name": "X", "type": "bzdura", "country_id": "1"}, "rodzaj"),
        ({"name": "X", "type": "cup"}, "muszą mieć państwo"),
        ({"name": "X", "type": "league", "country_id": "9"}, "wybierz z listy"),
        ({"name": "X", "type": "league", "country_id": "1", "tier": "0"}, "od 1 do 20"),
    ],
)
def test_competition_form_errors(form, message):
    assert message in " ".join(svc.parse_competition_form(form, COUNTRIES)[1])


def test_club_and_from_season_forms():
    data, errors = svc.parse_club_form({"name": "Lech", "country_id": "1"}, COUNTRIES)
    assert errors == [] and data.short_name is None
    assert "wymagane" in svc.parse_club_form({"name": "Lech"}, COUNTRIES)[1][0]
    form = {"league_id": "5", "from_season": "2027/28"}
    assert svc.parse_club_league_form(form, {5}) == ((5, "2027/28"), [])
    assert svc.parse_club_league_form(form | {"from_season": "27"}, {5})[1]


def test_career_form():
    form = {"game": "26", "manager_name": "Jan", "manager_nationality_id": "1"}
    data, errors = svc.parse_career_form(form, COUNTRIES)
    assert errors == [] and (data.game, data.manager_name, data.name) == (
        26,
        "Jan",
        None,
    )
    assert len(svc.parse_career_form({"game": "x"}, COUNTRIES)[1]) == 2


COMPETITIONS = {1: {"type": "league"}, 2: {"type": "cup"}}


def test_result_form_league_needs_position():
    form = {
        "season": "2026/27",
        "competition_id": "1",
        "league_position": "2",
        "wins": "20",
    }
    data, errors = svc.parse_result_form(form, COMPETITIONS, club_id=7)
    assert errors == []
    assert (data.club_id, data.league_position, data.stage, data.wins) == (
        7,
        2,
        None,
        20,
    )
    _, errors = svc.parse_result_form(form | {"league_position": ""}, COMPETITIONS, 7)
    assert "Miejsce w tabeli" in errors[0]


def test_result_form_cup_needs_stage():
    form = {"season": "2026/27", "competition_id": "2", "stage": "winner"}
    data, errors = svc.parse_result_form(form, COMPETITIONS, 7)
    assert errors == [] and data.stage == "winner" and data.league_position is None
    assert svc.parse_result_form(form | {"stage": "x"}, COMPETITIONS, 7)[1]


def test_result_form_needs_career_club_in_that_season():
    form = {"season": "2020/21", "competition_id": "2", "stage": "final"}
    _, errors = svc.parse_result_form(form, COMPETITIONS, None)
    assert "nie ma klubu" in errors[0]


def test_transfer_form():
    form = {
        "season": "2027/28",
        "kind": "transfer",
        "from_club_id": "1",
        "fee_eur": "2.000.000",
    }
    data, errors = svc.parse_transfer_form(form, {1, 2})
    assert errors == [] and (data.from_club_id, data.to_club_id, data.fee_eur) == (
        1,
        None,
        2_000_000,
    )
    assert (
        "przynajmniej jeden"
        in svc.parse_transfer_form({"season": "2027/28", "kind": "loan"}, {1})[1][0]
    )
    same = form | {"to_club_id": "1"}
    assert "różne" in svc.parse_transfer_form(same, {1})[1][0]
    assert svc.parse_transfer_form(form | {"fee_eur": "dużo"}, {1})[1]


def test_career_label_and_country_sort():
    career = {"game": 26, "manager_name": "Jan", "name": None, "club_name": "Lech"}
    assert svc.career_label(career) == "FC 26 · Jan (Lech)"
    names = [
        c["name"]
        for c in svc.sort_countries(
            [{"name": "Łotwa"}, {"name": "Malta"}, {"name": "Litwa"}]
        )
    ]
    assert names == ["Litwa", "Łotwa", "Malta"]


def test_competition_form_with_tournaments_and_playoffs():
    form = {
        "name": "Liga MX",
        "type": "league",
        "country_id": "1",
        "split_names": "Apertura,  Clausura",
        "has_playoffs": "1",
    }
    data, errors = svc.parse_competition_form(form, COUNTRIES)
    assert errors == []
    assert (data.split_names, data.has_playoffs) == ("Apertura, Clausura", True)
    one = svc.parse_competition_form(form | {"split_names": "Apertura"}, COUNTRIES)
    assert "co najmniej dwa" in one[1][0]
    same = svc.parse_competition_form(form | {"split_names": "A, a"}, COUNTRIES)
    assert "różne nazwy" in same[1][0]
    cup = svc.parse_competition_form(form | {"type": "cup"}, COUNTRIES)[0]
    assert (cup.split_names, cup.has_playoffs) == (None, False)  # tylko dla lig


LIGA_MX = {
    5: {"type": "league", "split_names": "Apertura, Clausura", "has_playoffs": 1}
}


def test_result_form_for_tournament_league_with_playoffs():
    form = {
        "season": "2026/27",
        "competition_id": "5",
        "phase": "Clausura",
        "league_position": "4",
        "stage": "winner",
    }
    data, errors = svc.parse_result_form(form, LIGA_MX, 7)
    assert errors == []
    assert (data.phase, data.league_position, data.stage) == ("Clausura", 4, "winner")
    no_playoff = svc.parse_result_form(form | {"stage": ""}, LIGA_MX, 7)[0]
    assert no_playoff.stage is None  # bez awansu do liguilli
    _, errors = svc.parse_result_form(form | {"phase": ""}, LIGA_MX, 7)
    assert "Wybierz turniej: Apertura, Clausura." in errors
    _, errors = svc.parse_result_form(form | {"stage": "x"}, LIGA_MX, 7)
    assert "etap fazy play-off" in errors[0]


def test_regular_league_ignores_phase_and_stage():
    form = {
        "season": "2026/27",
        "competition_id": "1",
        "league_position": "1",
        "phase": "Apertura",
        "stage": "winner",
    }
    data, errors = svc.parse_result_form(form, COMPETITIONS, 7)
    assert errors == [] and (data.phase, data.stage) == ("", None)

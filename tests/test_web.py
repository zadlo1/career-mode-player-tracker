import io
import re
import zipfile

import pytest
from PIL import Image

import careertracker


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (300, 300), "blue").save(buffer, "PNG")
    return buffer.getvalue()


def flash(response) -> str:
    return " ".join(
        re.findall(r'class="(?:flash|errors)"[^>]*>(.*?)</div>', response.text, re.S)
    )


@pytest.fixture
def setup(client, world):
    """Dane z fixture world (Polska, ligi, Lech, Wisła, kariera) plus zawodnik."""
    data = {
        "name": "Jan Kowalski",
        "position": "ST",
        "career_id": world["career"],
        "nationality_id": world["pl"],
        "origin_club_id": world["wisla"],
    }
    response = client.post("/players", data=data, follow_redirects=False)
    assert response.status_code == 303, flash(response)
    return world | {"player_url": response.headers["location"], "player_form": data}


def season_form(label, age, ovr, value="", **extra):
    return {
        "season": label,
        "position": "ST",
        "age": age,
        "ovr": ovr,
        "value_eur": value,
    } | extra


# ---------- podstawy ----------

PAGES = [
    "/",
    "/careers",
    "/season-update",
    "/rankings",
    "/clubs",
    "/competitions",
    "/countries",
    "/countries?show=all",
    "/potential",
    "/backup",
]


@pytest.mark.parametrize("path", PAGES)
def test_pages_render_on_empty_database(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert f"v{careertracker.__version__}" in response.text


def test_empty_database_guides_to_creating_a_career(client):
    assert 'href="/careers"' in client.get("/").text
    assert "dodaj klub" in client.get("/careers").text.lower()


def test_static_files_status_and_health(client):
    assert "htmx" in client.get("/static/htmx.min.js").text[:200]
    assert "Aplikacja działa" in client.get("/status").text
    assert client.get("/health").json()["status"] == "ok"


def test_unknown_pages_return_404(client):
    for path in [
        "/nie-ma",
        "/players/9",
        "/clubs/9",
        "/careers/9",
        "/competitions/9",
        "/countries/99999",
        "/media/clubs/9",
        "/media/players/9",
    ]:
        assert client.get(path).status_code == 404, path


# ---------- słowniki ----------


def test_competitions_crud(client, world):
    response = client.post(
        "/competitions",
        data={"name": "Superpuchar", "type": "cup", "country_id": world["pl"]},
        follow_redirects=False,
    )
    url = response.headers["location"]
    assert "Superpuchar" in client.get(url).text
    no_country = client.post("/competitions", data={"name": "FA Cup", "type": "cup"})
    assert no_country.status_code == 422
    duplicate = client.post(
        "/competitions",
        data={"name": "Puchar Polski", "type": "cup", "country_id": world["pl"]},
    )
    assert duplicate.status_code == 422 and "już są w bazie" in duplicate.text
    page = client.get("/competitions").text
    assert "Puchar krajowy" in page and "Rozgrywki kontynentalne" in page
    client.post(f"{url}/delete", data={"confirm": "1"})
    assert client.get(url).status_code == 404


def test_league_page_shows_clubs_by_season(client, world):
    client.post(
        f"/clubs/{world['wisla']}/leagues",
        data={"league_id": world["first_league"], "from_season": "2026/27"},
    )
    client.post(
        f"/clubs/{world['wisla']}/leagues",
        data={"league_id": world["ekstraklasa"], "from_season": "2028/29"},
    )
    league = f"/competitions/{world['ekstraklasa']}"
    assert (
        "Wisła Kraków"
        not in client.get(f"{league}?season=2026/27").text.split("Grały")[0]
    )
    assert "Wisła Kraków" in client.get(f"{league}?season=2028/29").text
    club_page = client.get(f"/clubs/{world['wisla']}").text
    assert "I liga" in club_page and "nadal" in club_page


def test_add_club_with_initial_league(client, world):
    response = client.post(
        "/clubs",
        data={
            "name": "Legia Warszawa",
            "country_id": world["pl"],
            "league_id": world["ekstraklasa"],
            "from_season": "2026/27",
        },
        follow_redirects=False,
    )
    page = client.get(response.headers["location"]).text
    assert "Legia Warszawa" in page and "Ekstraklasa" in page
    duplicate = client.post(
        "/clubs", data={"name": "Legia Warszawa", "country_id": world["pl"]}
    )
    assert duplicate.status_code == 422


def test_club_in_career_cannot_be_deleted(client, world):
    response = client.post(f"/clubs/{world['lech']}/delete", data={"confirm": "1"})
    assert response.status_code == 422 and "prowadziłeś" in response.text
    client.post(f"/clubs/{world['wisla']}/delete", data={"confirm": "1"})
    assert client.get(f"/clubs/{world['wisla']}").status_code == 404


def test_club_logo(client, world):
    url = f"/clubs/{world['lech']}"
    client.post(f"{url}/logo", files={"logo": ("l.png", png(), "image/png")})
    logo = re.search(r'src="(/media/clubs/[^"]+)"', client.get(url).text).group(1)
    assert client.get(logo).headers["content-type"] == "image/png"
    assert (
        client.post(
            f"{url}/logo", files={"logo": ("l.gif", b"x", "image/gif")}
        ).status_code
        == 422
    )
    client.post(f"{url}/logo/delete")
    assert "/media/clubs/" not in client.get(url).text


def test_country_page(client, setup):
    page = client.get(f"/countries/{setup['pl']}").text
    assert "Ekstraklasa" in page and "Lech Poznań" in page and "Jan Kowalski" in page
    used = client.get("/countries").text
    assert "Polska" in used and "Albania" not in used


# ---------- kariery ----------


def test_create_career_and_change_club(client, world):
    response = client.post(
        "/careers",
        data={
            "manager_name": "Anna Menedżer",
            "manager_nationality_id": world["eng"],
            "game": "25",
            "club_id": world["wisla"],
            "from_season": "2024/25",
        },
        follow_redirects=False,
    )
    url = response.headers["location"]
    response = client.post(
        f"{url}/clubs", data={"club_id": world["lech"], "from_season": "2026/27"}
    )
    assert "prowadzi Lech Poznań" in flash(response)
    careers = client.get("/careers").text
    assert "Anna Menedżer" in careers and "od 2026/27" in careers
    missing_club = client.post("/careers", data={"manager_name": "X", "game": "26"})
    assert missing_club.status_code == 422


def test_results_trophies_and_auto_league_history(client, world):
    url = f"/careers/{world['career']}"
    league = client.post(
        f"{url}/results",
        data={
            "season": "2027/28",
            "competition_id": world["first_league"],
            "league_position": "1",
            "wins": "20",
            "draws": "5",
            "losses": "5",
            "goals_for": "60",
            "goals_against": "25",
        },
    )
    assert "1. miejsce" in flash(league)
    client.post(
        f"{url}/results",
        data={"season": "2027/28", "competition_id": world["cup"], "stage": "winner"},
    )
    client.post(
        f"{url}/results",
        data={"season": "2027/28", "competition_id": world["ucl"], "stage": "sf"},
    )
    page = client.get(url).text
    assert "Gablota trofeów" in page
    assert (
        page.count("🏆 × 1") == 2
    )  # I liga i Puchar Polski; półfinał LM to nie trofeum
    assert '<b class="w">20</b>' in page
    # miejsce w I lidze dopisało ligę klubu od tego sezonu (spadek Lecha)
    assert "I liga" in client.get(f"/clubs/{world['lech']}").text
    assert "2027/28" in client.get(f"/competitions/{world['first_league']}").text
    # bez klubu w sezonie przed karierą nie da się zapisać wyniku
    early = client.post(
        f"{url}/results",
        data={"season": "2020/21", "competition_id": world["cup"], "stage": "final"},
    )
    assert early.status_code == 422


def test_result_with_same_competition_and_season_is_replaced(client, world):
    url = f"/careers/{world['career']}"
    for position in ("4", "2"):
        client.post(
            f"{url}/results",
            data={
                "season": "2026/27",
                "competition_id": world["ekstraklasa"],
                "league_position": position,
            },
        )
    page = client.get(url).text
    assert "2. miejsce" in page and "4. miejsce" not in page


def test_delete_career(client, setup):
    url = f"/careers/{setup['career']}"
    assert client.post(f"{url}/delete", data={}).status_code == 422
    client.post(f"{url}/delete", data={"confirm": "1"})
    assert client.get(setup["player_url"]).status_code == 404


# ---------- zawodnicy ----------


def test_player_page_shows_career_club_and_league(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, "800.000"))
    client.post(f"{url}/seasons", data=season_form("2027/28", 19, 68, "2 500 000"))
    page = client.get(url).text
    assert "Lech Poznań" in page and "Ekstraklasa" in page
    assert "klub początkowy:" in page and "Wisła Kraków" in page
    assert page.count('class="chart"') == 2
    assert "Szacowany potencjał" in page


def test_player_form_validation(client, setup):
    response = client.post("/players", data=setup["player_form"] | {"career_id": "999"})
    assert response.status_code == 422 and "Kariera" in response.text


def test_players_table_filters(client, setup):
    html = client.get(
        f"/players/table?career={setup['career']}&country={setup['pl']}"
    ).text
    assert "Jan Kowalski" in html and "<html" not in html
    assert "Brak zawodników" in client.get("/players/table?career=999").text
    assert "Jan Kowalski" in client.get(f"/players/table?origin={setup['wisla']}").text


def test_seasons_edit_and_duplicates(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    duplicate = client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    assert duplicate.status_code == 422
    sid = re.search(r"\?season=(\d+)", client.get(url).text).group(1)
    client.post(f"{url}/seasons/{sid}", data=season_form("2026/27", 18, 64))
    assert client.post(f"{url}/seasons/{sid}/delete", data={}).status_code == 422
    client.post(f"{url}/seasons/{sid}/delete", data={"confirm": "1"})
    assert "nie ma jeszcze żadnych sezonów" in client.get(url).text


def test_transfers(client, setup):
    url = setup["player_url"]
    response = client.post(
        f"{url}/transfers",
        data={
            "season": "2027/28",
            "kind": "loan",
            "from_club_id": setup["lech"],
            "to_club_id": setup["wisla"],
        },
    )
    assert "wypożyczenie" in flash(response)
    page = client.get(url).text
    assert "Wypożyczenie" in page
    tid = re.search(r"/transfers/(\d+)/delete", page).group(1)
    bad = client.post(f"{url}/transfers", data={"season": "2027/28", "kind": "loan"})
    assert bad.status_code == 422
    client.post(f"{url}/transfers/{tid}/delete")
    assert "Brak zapisanych transferów" in client.get(url).text


def test_edit_player_status_with_destination_club(client, setup):
    url = setup["player_url"]
    data = setup["player_form"] | {
        "squad_status": "left",
        "left_to_club_id": setup["wisla"],
        "left_season": "2030/31",
    }
    assert client.post(url, data=data, follow_redirects=False).status_code == 303
    assert (
        "odszedł do Wisła Kraków (2030/31)" in client.get("/players?status=left").text
    )


def test_favorite_and_photo(client, setup):
    url = setup["player_url"]
    response = client.post(f"{url}/favorite", headers={"HX-Request": "true"})
    assert "★ Ulubiony" in response.text and "<html" not in response.text
    client.post(f"{url}/photo", files={"photo": ("me.png", png(), "image/png")})
    photo = re.search(r'src="(/media/players/[^"]+)"', client.get(url).text).group(1)
    assert client.get(photo).status_code == 200


# ---------- aktualizacja sezonu i rankingi ----------


def test_season_update_start_and_end(client, setup):
    url = setup["player_url"]
    pid = url.rsplit("/", 1)[1]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, "800.000"))
    query = f"career={setup['career']}"
    page = client.get(f"/season-update?{query}").text
    assert 'value="2027/28"' in page and f'name="age_{pid}" value="19"' in page
    assert f'name="left_to_{pid}"' not in page and f'name="fee_{pid}"' not in page
    assert "Wypożyczony" not in page

    start = {
        "label": "2027/28",
        f"status_{pid}": "active",
        f"position_{pid}": "ST",
        f"age_{pid}": "19",
        f"ovr_{pid}": "66",
    }
    client.post(f"/season-update/start?{query}", data=start)
    end = client.get(f"/season-update?{query}&mode=end").text
    sid = re.search(r'name="matches_(\d+)"', end).group(1)
    response = client.post(
        f"/season-update/end?{query}&season=2027/28",
        data={f"matches_{sid}": "30", f"goals_{sid}": "12"},
    )
    assert "zmienione wiersze: 1" in flash(response)


def test_rankings_filter_by_league_in_season(client, setup):
    url = setup["player_url"]
    client.post(
        f"{url}/seasons", data=season_form("2026/27", 18, 62, matches=20, goals=9)
    )
    page = client.get(f"/rankings?league={setup['ekstraklasa']}").text
    assert "Strzelcy" in page and "Jan Kowalski" in page
    other = client.get(f"/rankings/results?league={setup['first_league']}").text
    assert "Brak danych" in other and "<html" not in other
    by_club = client.get(f"/rankings/results?club={setup['lech']}&mode=seasons").text
    assert "Jan Kowalski" in by_club


def test_potential_page(client, setup):
    page = client.get("/potential").text
    assert re.search(r"<strong>0</strong><span>zawodników", page)


def test_player_trophy_cabinet(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, matches=0))
    career = f"/careers/{setup['career']}"
    client.post(
        f"{career}/results",
        data={
            "season": "2026/27",
            "competition_id": setup["ekstraklasa"],
            "league_position": "1",
        },
    )
    client.post(
        f"{career}/results",
        data={"season": "2027/28", "competition_id": setup["cup"], "stage": "winner"},
    )
    page = client.get(url).text
    assert "Gablota trofeów" in page
    assert "🏆 × 1" in page and "Ekstraklasa" in page
    assert "Puchar Polski</a></strong>" not in page  # 2027/28 nie był w kadrze
    ranking = client.get("/rankings").text
    assert "Najbardziej utytułowani" in ranking and "1× Ekstraklasa" in ranking


def test_sale_in_transfers_removes_player_from_squad(client, setup):
    url = setup["player_url"]
    response = client.post(
        f"{url}/transfers",
        data={
            "season": "2027/28",
            "kind": "transfer",
            "from_club_id": setup["lech"],
            "to_club_id": setup["wisla"],
            "fee_eur": "4.000.000",
        },
    )
    assert "odszedł z kadry" in flash(response)
    assert (
        "odszedł do Wisła Kraków (2027/28)" in client.get("/players?status=left").text
    )


def test_departure_in_edit_form_records_transfer_once(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    data = setup["player_form"] | {
        "squad_status": "left",
        "left_to_club_id": setup["wisla"],
        "left_season": "2027/28",
    }
    response = client.post(url, data=data)
    assert "dopisano transfer" in flash(response)
    client.post(url, data=data)  # ponowny zapis nie dubluje transferu
    assert len(re.findall(r"/transfers/\d+/delete", client.get(url).text)) == 1


def test_season_update_departure_and_club_change(client, setup):
    url = setup["player_url"]
    pid = url.rsplit("/", 1)[1]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    query = f"career={setup['career']}"
    client.post(
        f"/careers/{setup['career']}/clubs",
        data={"club_id": setup["wisla"], "from_season": "2027/28"},
    )
    page = client.get(f"/season-update?{query}").text
    assert "menedżer prowadzi" in page and "zostaje w Lech Poznań" in page
    client.post(
        f"/season-update/start?{query}",
        data={"label": "2027/28", f"status_{pid}": "left"},
    )
    # odejście ustawia tylko status (zostaje w starym klubie), bez transferu
    assert "odszedł do Lech Poznań" in client.get("/players?status=left").text
    assert "Brak zapisanych transferów" in client.get(url).text


def test_backup_page_download_and_restore(client, setup):
    full = client.get("/backup/full.zip")
    assert full.headers["content-type"] == "application/zip"
    assert "attachment" in full.headers["content-disposition"]
    assert client.get("/backup/csv.zip").status_code == 200
    saved = client.post("/backup/now")
    assert "Zapisano kopię" in flash(saved)
    name = re.search(r"/backup/files/([^\"]+)", saved.text).group(1)
    assert client.get(f"/backup/files/{name}").status_code == 200
    assert client.get("/backup/files/..%2Fcareertracker.db").status_code == 404

    client.post(f"{setup['player_url']}/delete", data={"confirm": "1"})
    no_confirm = client.post("/backup/restore", files={"file": ("k.zip", full.content)})
    assert no_confirm.status_code == 422
    restored = client.post(
        "/backup/restore",
        data={"confirm": "1"},
        files={"file": ("k.zip", full.content)},
    )
    assert "Przywrócono dane" in flash(restored)
    assert client.get(setup["player_url"]).status_code == 200


def test_end_of_season_with_competition_breakdown(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    query = f"career={setup['career']}"
    end = client.get(f"/season-update?{query}&mode=end").text
    assert "zapisz najpierw" in end  # bez wyników zespołu: tylko sumy
    career = f"/careers/{setup['career']}"
    for competition, extra in (
        (setup["ekstraklasa"], {"league_position": "2"}),
        (setup["ucl"], {"stage": "qf"}),
    ):
        client.post(
            f"{career}/results",
            data={"season": "2026/27", "competition_id": competition} | extra,
        )
    end = client.get(f"/season-update?{query}&mode=end").text
    assert "Liga Mistrzów" in end and "Razem" in end
    sid = re.search(r'name="m_(\d+)_', end).group(1)
    response = client.post(
        f"/season-update/end?{query}&season=2026/27",
        data={
            f"m_{sid}_{setup['ekstraklasa']}": "30",
            f"g_{sid}_{setup['ekstraklasa']}": "10",
            f"m_{sid}_{setup['ucl']}": "8",
            f"g_{sid}_{setup['ucl']}": "6",
            f"a_{sid}_{setup['ucl']}": "2",
        },
    )
    assert "zmienione wiersze: 1" in flash(response)
    page = client.get(url).text
    assert "Liga Mistrzów: 8 M · 6 G · 2 A" in page
    assert "W rozgrywkach" in page
    assert ">38</td>" in page  # suma meczów sezonu

    # król strzelców Ligi Mistrzów
    ucl = client.get(f"/rankings/results?competition={setup['ucl']}").text
    assert "Jan Kowalski" in ucl and ">6<" in ucl
    cup = client.get(f"/rankings/results?competition={setup['cup']}").text
    assert "Brak danych" in cup


def test_edit_season_breakdown_overrides_totals(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, matches=5))
    client.post(
        f"/careers/{setup['career']}/results",
        data={"season": "2026/27", "competition_id": setup["cup"], "stage": "sf"},
    )
    page = client.get(url).text
    sid = re.search(r"\?season=(\d+)#edit-season", page).group(1)
    assert f"m_edit_{setup['cup']}" in page
    client.post(
        f"{url}/seasons/{sid}",
        data=season_form("2026/27", 18, 62, matches=99)
        | {f"m_edit_{setup['cup']}": "4", f"g_edit_{setup['cup']}": "3"},
    )
    page = client.get(url).text
    assert "Puchar Polski: 4 M · 3 G · 0 A" in page
    assert ">99<" not in page


def test_squad_page(client, setup):
    url = setup["player_url"]
    client.post(
        f"{url}/seasons", data=season_form("2026/27", 18, 62, "800.000", goals=7)
    )
    page = client.get(f"/careers/{setup['career']}/squad").text
    assert "Kadra 2026/27" in page and "Jan Kowalski" in page
    assert "Najlepsi strzelcy" in page and "800.000 €" in page
    assert "Napastnicy" in page
    empty = client.get(f"/careers/{setup['career']}/squad?season=2030/31").text
    assert "Kadra 2026/27" in empty  # nieznany sezon: ostatni
    assert "kadra sezonu" in client.get(f"/careers/{setup['career']}").text


def test_player_lists_have_sortable_columns(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, "800.000"))
    assert "/static/app.js" in client.get("/").text
    assert "sortable" in client.get("/static/app.js").text
    for page in (
        "/players/table",
        f"/careers/{setup['career']}/squad",
        f"/countries/{setup['pl']}",
    ):
        html = client.get(page).text
        assert 'class="table sortable"' in html, page
        assert 'data-sort="num"' in html, page
    squad = client.get(f"/careers/{setup['career']}/squad").text
    assert 'data-value="800000"' in squad and 'data-value="62"' in squad


def test_home_shows_onboarding_then_dashboard(client, world):
    # world ma rozgrywki, kluby i karierę, ale nie ma zawodników
    page = client.get("/").text
    assert "Jan Trener" in page and "Szybkie akcje" in page
    assert "Lech Poznań" in page and "Brak wyników zespołu" in page


def test_home_onboarding_on_empty_database(client):
    page = client.get("/").text
    assert "Witaj w Career Mode Tracker" in page
    assert page.count('class="step-mark"') == 4


def test_home_dashboard_content(client, setup):
    url = setup["player_url"]
    client.post(
        f"{url}/seasons", data=season_form("2026/27", 18, 62, "800.000", goals=9)
    )
    career = f"/careers/{setup['career']}"
    client.post(
        f"{career}/results",
        data={
            "season": "2026/27",
            "competition_id": setup["ekstraklasa"],
            "league_position": "1",
        },
    )
    client.post(
        f"{url}/transfers",
        data={
            "season": "2026/27",
            "kind": "transfer",
            "from_club_id": setup["wisla"],
            "to_club_id": setup["lech"],
            "fee_eur": "1.000.000",
        },
    )
    page = client.get("/").text
    assert "sezon 2026/27" in page
    assert "Początek sezonu 2027/28" in page
    assert "🏆 1" in page and "1. miejsce" in page
    assert "Wisła Kraków → Lech Poznań" in page and "1.000.000 €" in page
    assert "Liderzy kadry 2026/27" in page and "Jan Kowalski" in page
    # zawodnik w kadrze bez sezonu w bieżącym sezonie
    client.post(
        f"{career}/results",
        data={"season": "2027/28", "competition_id": setup["cup"], "stage": "qf"},
    )
    assert "nie ma jeszcze sezonu 2027/28" in client.get("/").text


def test_academy_players(client, setup):
    data = setup["player_form"] | {"name": "Młody Talent", "is_academy": "1"}
    url = client.post("/players", data=data, follow_redirects=False).headers["location"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 17, 70))
    assert "wychowanek" in client.get(url).text
    listing = client.get("/players?type=academy", headers={"HX-Request": "true"}).text
    assert "Młody Talent" in listing and "Jan Kowalski" not in listing
    rankings = client.get("/rankings").text
    assert "Najlepsi wychowankowie" in rankings
    assert "sezon 2026/27, wiek 17" in rankings


def test_htmx_filters_return_fragments_on_page_urls(client, setup):
    full = client.get("/players?career=1").text
    assert "<html" in full
    fragment = client.get("/players?career=1", headers={"HX-Request": "true"}).text
    assert "<html" not in fragment and "Jan Kowalski" in fragment
    ranking = client.get("/rankings?mode=seasons", headers={"HX-Request": "true"}).text
    assert "<html" not in ranking
    assert 'hx-get="/players"' in full


def test_game_potential_replaces_estimate(client, setup):
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, potential="88"))
    client.post(f"{url}/seasons", data=season_form("2027/28", 19, 66))
    page = client.get(url).text
    assert "Potencjał z gry" in page and ">88<" in page
    assert "Część sezonów ma potencjał wpisany z gry" in page
    assert '<div class="sub share">z gry</div>' not in page
    squad = client.get(f"/careers/{setup['career']}/squad?season=2026/27").text
    assert 'data-value="88"' in squad
    # FC 26: kolumna POT w aktualizacji sezonu, bo POT był już wpisany
    start = client.get(f"/season-update?career={setup['career']}").text
    assert 'name="potential_' in start


def test_season_update_shows_potential_column_from_fc27(client, world):
    response = client.post(
        "/careers",
        data={
            "manager_name": "Nowy",
            "game": "27",
            "club_id": world["wisla"],
            "from_season": "2026/27",
        },
        follow_redirects=False,
    )
    career = response.headers["location"].rsplit("/", 1)[1]
    client.post(
        "/players",
        data={"name": "Gracz", "position": "CM", "career_id": career},
    )
    page = client.get(f"/season-update?career={career}").text
    assert 'name="potential_' in page
    old = client.get(f"/season-update?career={world['career']}").text
    assert 'name="potential_' not in old


def test_versioned_assets_and_searchable_lists(client, setup):
    page = client.get("/players").text
    assert re.search(r"/static/app\.css\?v=\d+", page)
    assert re.search(r"/static/app\.js\?v=\d+", page)
    assert 'name="nationality_id" class="searchable"' in page
    assert 'name="origin_club_id" class="searchable"' in page
    assert "enhanceSelect" in client.get("/static/app.js").text


def test_add_player_form_defaults_origin_to_career_club(client, setup):
    page = client.get("/players").text
    assert f'data-origin-default="{setup["lech"]}"' in page
    assert re.search(rf'<option value="{setup["lech"]}" selected>Lech Poznań', page)


def test_season_update_message_for_career_without_players(client, world):
    page = client.get(f"/season-update?career={world['career']}").text
    assert "nie ma jeszcze zawodników" in page


def test_liga_mx_apertura_and_clausura(client, setup):
    response = client.post(
        "/competitions",
        data={
            "name": "Liga MX",
            "type": "league",
            "country_id": setup["pl"],
            "tier": "1",
            "split_names": "Apertura, Clausura",
            "has_playoffs": "1",
        },
        follow_redirects=False,
    )
    mx = response.headers["location"].rsplit("/", 1)[1]
    assert "turnieje: Apertura, Clausura" in client.get(f"/competitions/{mx}").text
    url = setup["player_url"]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    career = f"/careers/{setup['career']}"
    page = client.get(career).text
    assert (
        'data-splits="Apertura, Clausura"' in page and 'data-for="' + mx + '"' in page
    )

    apertura = client.post(
        f"{career}/results",
        data={
            "season": "2026/27",
            "competition_id": mx,
            "phase": "Apertura",
            "league_position": "1",
            "stage": "sf",
        },
    )
    assert "Liga MX · Apertura 2026/27 - 1. miejsce · play-off: Półfinał" in flash(
        apertura
    )
    client.post(
        f"{career}/results",
        data={
            "season": "2026/27",
            "competition_id": mx,
            "phase": "Clausura",
            "league_position": "6",
            "stage": "winner",
        },
    )
    page = client.get(career).text
    assert "Liga MX · Apertura" in page and "Liga MX · Clausura" in page
    # tytuł tylko za wygraną liguillę Clausury, nie za 1. miejsce w Aperturze
    assert page.count("🏆 × 1") == 1 and "Liga MX · Clausura</strong>" in page
    player = client.get(url).text
    assert "Liga MX · Clausura" in player and "Gablota trofeów" in player
    missing_phase = client.post(
        f"{career}/results",
        data={"season": "2026/27", "competition_id": mx, "league_position": "3"},
    )
    assert missing_phase.status_code == 422


def test_competition_logo(client, setup, settings):
    url = f"/competitions/{setup['ekstraklasa']}"
    response = client.post(f"{url}/logo", files={"logo": ("e.png", png(), "image/png")})
    assert "Zapisano logo: Ekstraklasa" in flash(response)
    page = client.get(url).text
    logo = re.search(r'src="(/media/competitions/\d+\?v=\d+)"', page).group(1)
    assert client.get(logo).headers["content-type"] == "image/png"
    assert logo.split("?")[0] in client.get("/competitions").text
    # logo przy wynikach i w gablocie trofeów kariery
    career = f"/careers/{setup['career']}"
    client.post(
        f"{career}/results",
        data={
            "season": "2026/27",
            "competition_id": setup["ekstraklasa"],
            "league_position": "1",
        },
    )
    career_page = client.get(career).text
    assert (
        'class="trophy-logo"' in career_page and 'class="logo comp-logo"' in career_page
    )
    # kopia zapasowa zawiera loga rozgrywek
    full = client.get("/backup/full.zip").content
    names = zipfile.ZipFile(io.BytesIO(full)).namelist()
    assert f"images/competitions/{setup['ekstraklasa']}.png" in names
    bad = client.post(f"{url}/logo", files={"logo": ("e.gif", b"x", "image/gif")})
    assert bad.status_code == 422
    client.post(f"{url}/logo/delete")
    assert "/media/competitions/" not in client.get(url).text
    assert client.get(logo).status_code == 404


def test_add_club_form_prefills_current_season(client, setup):
    client.post(f"{setup['player_url']}/seasons", data=season_form("2027/28", 19, 64))
    page = client.get("/clubs").text
    assert 'name="from_season" value="2027/28"' in page
    assert "combo-input" in client.get("/static/app.js").text
    assert "select-search" not in client.get("/static/app.css").text


def test_origin_is_called_initial_club(client, setup):
    client.post(
        f"{setup['player_url']}/seasons", data=season_form("2026/27", 18, 62, goals=5)
    )
    listing = client.get("/players").text
    assert "Klub początkowy" in listing and "Skąd przyszedł" not in listing
    assert "Klub początkowy (opcjonalnie)" in listing
    assert "Klub początkowy" in client.get("/rankings").text


def test_add_club_without_league_with_prefilled_season(client, setup):
    # formularz wysyła wypełnione "Od sezonu" nawet bez wybranej ligi
    response = client.post(
        "/clubs",
        data={
            "name": "Club Atlético Sarmiento",
            "country_id": setup["pl"],
            "league_id": "",
            "from_season": "2026/27",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert "Club Atlético Sarmiento" in page and "Brak zapisanej ligi" in page
    # z ligą sezon nadal jest wymagany
    bad = client.post(
        "/clubs",
        data={
            "name": "Inny",
            "country_id": setup["pl"],
            "league_id": setup["ekstraklasa"],
            "from_season": "",
        },
    )
    assert bad.status_code == 422 and "Sezon wpisz" in bad.text


def test_transfers_appear_in_seasons_table_with_dashes(client, setup):
    url = setup["player_url"]
    client.post(
        f"{url}/seasons", data=season_form("2026/27", 18, 62, matches=20, goals=4)
    )
    client.post(
        f"{url}/transfers",
        data={
            "season": "2027/28",
            "kind": "loan",
            "from_club_id": setup["lech"],
            "to_club_id": setup["wisla"],
        },
    )
    page = client.get(url).text
    row = re.search(r'<tr class="away-row".*?</tr>', page, re.S).group(0)
    assert (
        "2027/28" in row
        and "Wisła Kraków" in row
        and "wypożyczenie z Lech Poznań" in row
    )
    assert row.count("–") == 10
    assert ">20<" in page  # suma meczów bez wierszy transferów


def test_profile_switching_and_all_careers(client, setup):
    # druga kariera z własnym zawodnikiem
    response = client.post(
        "/careers",
        data={
            "manager_name": "Druga",
            "game": "27",
            "club_id": setup["wisla"],
            "from_season": "2026/27",
        },
        follow_redirects=False,
    )
    second = response.headers["location"].rsplit("/", 1)[1]
    client.post(
        "/players",
        data={"name": "Gracz Drugiej", "position": "CM", "career_id": second},
    )

    page = client.get("/").text
    assert 'class="profile-switch"' in page and "★ Wszystkie kariery" in page

    # profil drugiej kariery: pulpit i lista zawodników tylko z niej
    response = client.post(
        "/profile",
        data={"career": second, "next": "/players?career=1"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/players"  # bez starego filtra
    assert "Druga" in client.get("/").text
    listing = client.get("/players").text
    assert "Gracz Drugiej" in listing and "Jan Kowalski" not in listing
    # parametr w adresie ma pierwszeństwo, pusty = wszystkie
    assert "Jan Kowalski" in client.get("/players?career=").text
    assert f'value="{second}" selected' in client.get("/season-update").text

    # profil „Wszystkie kariery”: porównanie na stronie startowej
    client.post("/profile", data={"career": "all", "next": "/"})
    overview_page = client.get("/").text
    assert "Wszystkie kariery" in overview_page and "Porównanie" in overview_page
    assert "Jan Trener" in overview_page and "Druga" in overview_page
    both = client.get("/players").text
    assert "Gracz Drugiej" in both and "Jan Kowalski" in both
    # nieprawidłowy wybór wraca do istniejącej kariery
    client.post("/profile", data={"career": "999", "next": "https://zly.example"})
    assert "Porównanie" not in client.get("/").text


def test_player_page_has_prev_next_navigation(client, setup):
    page = client.get(setup["player_url"]).text
    player_id = setup["player_url"].rsplit("/", 1)[1]
    assert f'id="player-nav" data-player-id="{player_id}"' in page
    assert 'data-nav="next"' in page and 'data-nav="prev"' in page

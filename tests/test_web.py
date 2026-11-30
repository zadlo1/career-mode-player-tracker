import io
import re

from PIL import Image

import careertracker

PLAYER = {
    "name": "Jan Kowalski",
    "position": "ST",
    "nationality": "PL",
    "game": "26",
    "managed_club": "Lech",
    "original_club": "Wisła",
}


def season_form(label, age, ovr, value="", **extra):
    return {
        "season": label,
        "position": "ST",
        "age": age,
        "ovr": ovr,
        "value_eur": value,
    } | extra


def add_player(client, **changes) -> str:
    response = client.post("/players", data=PLAYER | changes, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"]


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (300, 300), "blue").save(buffer, "PNG")
    return buffer.getvalue()


# ---------- podstawy ----------


def test_pages_render_on_empty_database(client):
    for path in ["/", "/rankings", "/season-update", "/clubs", "/potential"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert f"v{careertracker.__version__}" in response.text
    assert "Baza jest jeszcze pusta" in client.get("/").text


def test_htmx_and_css_are_served_locally(client):
    html = client.get("/").text
    assert "/static/htmx.min.js" in html and "/static/app.css" in html
    assert "htmx" in client.get("/static/htmx.min.js").text[:200]
    assert client.get("/static/app.css").status_code == 200


def test_status_fragment_and_health(client):
    response = client.get("/status")
    assert "Aplikacja działa" in response.text and "<html" not in response.text
    assert re.search(r"\d\d:\d\d:\d\d", response.text)
    assert client.get("/health").json() == {
        "status": "ok",
        "version": careertracker.__version__,
    }


def test_unknown_pages_return_404(client):
    assert client.get("/nie-ma-takiej-strony").status_code == 404
    assert client.get("/players/999").status_code == 404
    assert client.get("/media/players/1").status_code == 404
    assert client.get("/media/clubs/brak").status_code == 404


def test_database_file_lives_in_data_dir(client, settings):
    client.get("/")
    assert settings.db_path.exists()


# ---------- zawodnicy i sezony ----------


def test_add_player_redirects_with_message(client):
    url = add_player(client)
    page = client.get(url)
    assert "Dodano: Jan Kowalski" in page.text
    assert "Dodano" not in client.get(url).text  # komunikat jest jednorazowy


def test_add_player_validation_keeps_form(client):
    response = client.post("/players", data=PLAYER | {"game": "FC26"})
    assert response.status_code == 422
    assert "samą liczbę" in response.text
    assert 'value="Jan Kowalski"' in response.text


def test_players_table_partial_filters(client):
    add_player(client)
    add_player(client, name="Adam Nowak", position="CB")
    html = client.get("/players/table?search=nowak").text
    assert "Adam Nowak" in html and "Jan Kowalski" not in html and "<html" not in html
    assert "Zawodników w widoku: 1 z 2" in html


def test_seasons_and_potential_estimate(client):
    url = add_player(client)
    for label, age, ovr, value in [
        ("2026/27", 18, 62, "800.000"),
        ("2027/28", 19, 68, "2 500 000"),
    ]:
        response = client.post(
            f"{url}/seasons",
            data=season_form(label, age, ovr, value),
            follow_redirects=False,
        )
        assert response.status_code == 303
    page = client.get(url).text
    assert "2.500.000 €" in page
    assert "Szacowany potencjał" in page
    assert page.count('class="chart"') == 2
    assert "samym wzorem z gry" in page


def test_duplicate_season_is_reported(client):
    url = add_player(client)
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    response = client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    assert response.status_code == 422
    assert "ma już zapisany sezon 2026/27" in response.text


def test_goalkeeper_cannot_get_outfield_season(client):
    url = add_player(client, position="GK")
    response = client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    assert response.status_code == 422


def test_edit_and_delete_season(client):
    url = add_player(client)
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62))
    sid = re.search(r"\?season=(\d+)", client.get(url).text).group(1)
    response = client.post(
        f"{url}/seasons/{sid}",
        data=season_form("2026/27", 18, 64),
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert client.post(f"{url}/seasons/{sid}/delete", data={}).status_code == 422
    client.post(f"{url}/seasons/{sid}/delete", data={"confirm": "1"})
    assert "nie ma jeszcze żadnych sezonów" in client.get(url).text
    assert (
        client.post(f"{url}/seasons/999/delete", data={"confirm": "1"}).status_code
        == 404
    )


def test_edit_player_status_and_delete(client):
    url = add_player(client)
    data = PLAYER | {
        "display_name": "Kowal",
        "squad_status": "left",
        "left_to": "Legia",
        "left_season": "2030/31",
    }
    assert client.post(url, data=data, follow_redirects=False).status_code == 303
    assert "odszedł do Legia (2030/31)" in client.get("/?status=left").text
    assert "Kowal" not in client.get("/?status=active").text
    assert client.post(url, data=data | {"left_season": "30"}).status_code == 422

    assert client.post(f"{url}/delete", data={}).status_code == 422
    response = client.post(
        f"{url}/delete", data={"confirm": "1"}, follow_redirects=False
    )
    assert response.headers["location"] == "/"
    assert client.get(url).status_code == 404


def test_favorite_toggle_returns_button_for_htmx(client):
    url = add_player(client)
    response = client.post(f"{url}/favorite", headers={"HX-Request": "true"})
    assert "★ Ulubiony" in response.text and "<html" not in response.text
    assert "★" in client.get("/players/table?fav=1").text


def test_photo_upload_and_delete(client):
    url = add_player(client)
    response = client.post(
        f"{url}/photo",
        files={"photo": ("me.png", png(), "image/png")},
        follow_redirects=False,
    )
    assert response.status_code == 303
    photo = re.search(r'src="(/media/players/[^"]+)"', client.get(url).text).group(1)
    assert client.get(photo).headers["content-type"] == "image/png"
    bad = client.post(f"{url}/photo", files={"photo": ("me.gif", b"GIF", "image/gif")})
    assert bad.status_code == 422
    client.post(f"{url}/photo/delete")
    assert "brak zdjęcia" in client.get(url).text


def test_club_logo_upload(client):
    add_player(client)
    response = client.post(
        "/clubs/logo",
        data={"club": "Wisła"},
        files={"logo": ("l.png", png(), "image/png")},
        follow_redirects=False,
    )
    assert response.status_code == 303
    logo = re.search(r'src="(/media/clubs/[^"]+)"', client.get("/").text).group(1)
    assert client.get(logo).status_code == 200
    unknown = client.post(
        "/clubs/logo",
        data={"club": "Inny"},
        files={"logo": ("l.png", png(), "image/png")},
    )
    assert unknown.status_code == 422
    client.post("/clubs/logo/delete", data={"club": "Wisła"})
    assert "/media/clubs/" not in client.get("/").text


# ---------- rankingi i aktualizacja sezonu ----------


def test_rankings_pages(client):
    url = add_player(client)
    client.post(
        f"{url}/seasons", data=season_form("2026/27", 18, 62, matches=20, goals=9)
    )
    page = client.get("/rankings").text
    assert "Strzelcy" in page and "Jan Kowalski" in page
    partial = client.get("/rankings/results?mode=seasons&position=GK").text
    assert "<html" not in partial and "Brak danych" in partial


def test_season_update_start_and_end(client):
    url = add_player(client)
    pid = url.rsplit("/", 1)[1]
    client.post(f"{url}/seasons", data=season_form("2026/27", 18, 62, "800.000"))

    page = client.get("/season-update").text
    assert 'value="2027/28"' in page and f'name="age_{pid}" value="19"' in page

    start = {
        "label": "2027/28",
        f"status_{pid}": "active",
        f"position_{pid}": "ST",
        f"age_{pid}": "19",
        f"ovr_{pid}": "66",
        f"value_{pid}": "1.500.000",
    }
    response = client.post(
        "/season-update/start?game=26&club=Lech", data=start, follow_redirects=False
    )
    assert response.status_code == 303
    again = client.post("/season-update/start?game=26&club=Lech", data=start)
    assert again.status_code == 422 and "ma już zapisany sezon" in again.text

    end = client.get("/season-update?game=26&club=Lech&mode=end").text
    sid = re.search(r'name="matches_(\d+)"', end).group(1)
    response = client.post(
        "/season-update/end?game=26&club=Lech&season=2027/28",
        data={f"matches_{sid}": "30", f"goals_{sid}": "12", f"assists_{sid}": "3"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "zmienione wiersze: 1" in client.get(response.headers["location"]).text
    assert ">12<" in client.get(url).text


def test_potential_page_reports_database_knowledge(client):
    url = add_player(client)
    for i, (age, ovr) in enumerate([(24, 70), (25, 72), (26, 73)]):
        label = f"{2026 + i}/{27 + i}"
        client.post(f"{url}/seasons", data=season_form(label, age, ovr, "5.000.000"))
    page = client.get("/potential").text
    assert re.search(r"<strong>1</strong><span>zawodników", page)
    assert "brak danych" in page  # pozycje bez sezonów

"""Słowniki: państwa, rozgrywki (ligi, puchary, kontynentalne) i kluby."""

import sqlite3

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.datastructures import UploadFile

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain import competitions as comp
from careertracker.domain.leagues import LeagueIndex, history_periods
from careertracker.domain.positions import position_sort_key
from careertracker.domain.seasons import season_key
from careertracker.services import catalog as svc
from careertracker.services.players import status_text
from careertracker.web.deps import Conn, Logos, form_data
from careertracker.web.templating import redirect, render

router = APIRouter()


def _ids(rows: list[dict]) -> set:
    return {r["id"] for r in rows}


def _or_404(row, what: str):
    if row is None:
        raise HTTPException(404, f"Nie ma takiego rekordu: {what}.")
    return row


# ---------- państwa ----------


@router.get("/countries", response_class=HTMLResponse)
def countries_page(request: Request, conn: Conn, show: str = "used"):
    countries = svc.sort_countries(cat.list_countries(conn))
    if show != "all":
        used = [c for c in countries if c["leagues"] or c["clubs"] or c["players"]]
        countries = used if used else countries
        show = "used" if used else "all"
    return render(request, "countries.html", {"countries": countries, "show": show})


@router.post("/countries", response_class=HTMLResponse)
async def add_country(request: Request, conn: Conn):
    form = await form_data(request)
    data, errors = svc.parse_country_form(form)
    if not errors:
        try:
            country_id = cat.add_country(conn, *data)
        except cat.DuplicateError:
            errors = ["Takie państwo (albo kod flagi) już jest w bazie."]
    if errors:
        context = {"countries": svc.sort_countries(cat.list_countries(conn))}
        context["show"] = "all"
        context |= {"errors": errors, "form": form}
        return render(request, "countries.html", context, status_code=422)
    return redirect(f"/countries/{country_id}", f"Dodano państwo: {data[0]}")


@router.get("/countries/{country_id}", response_class=HTMLResponse)
def country_page(request: Request, country_id: int, conn: Conn, logos_: Logos):
    country = _or_404(cat.get_country(conn, country_id), "państwo")
    context = {
        "country": country,
        "competitions": cat.list_competitions(conn, country_id),
        "types": comp.TYPES,
        "clubs": cat.list_clubs(conn, country_id),
        "players": repo.list_players(conn, "p.nationality_id = ?", (country_id,)),
        "logo_url": logos_.url,
        "status_text": status_text,
    }
    return render(request, "country.html", context)


# ---------- rozgrywki ----------


def _competitions_context(conn: sqlite3.Connection) -> dict:
    return {
        "competitions": cat.list_competitions(conn),
        "countries": svc.sort_countries(cat.list_countries(conn)),
        "types": comp.TYPES,
    }


@router.get("/competitions", response_class=HTMLResponse)
def competitions_page(request: Request, conn: Conn):
    return render(request, "competitions.html", _competitions_context(conn))


@router.post("/competitions", response_class=HTMLResponse)
async def add_competition(request: Request, conn: Conn):
    form = await form_data(request)
    countries = _ids(cat.list_countries(conn))
    data, errors = svc.parse_competition_form(form, countries)
    if not errors:
        try:
            competition_id = cat.add_competition(conn, data)
        except cat.DuplicateError:
            errors = ["Takie rozgrywki już są w bazie (ta sama nazwa i państwo)."]
    if errors:
        context = _competitions_context(conn) | {"errors": errors, "form": form}
        return render(request, "competitions.html", context, status_code=422)
    return redirect(f"/competitions/{competition_id}", f"Dodano: {data.name}")


def _competition_context(conn, competition: dict, logos_, season: str | None) -> dict:
    context = {
        "competition": competition,
        "countries": svc.sort_countries(cat.list_countries(conn)),
        "types": comp.TYPES,
        "logo_url": logos_.url,
        "results": cat.list_results(conn, "t.competition_id = ?", (competition["id"],)),
        "result_text": comp.result_text,
        "is_trophy": comp.is_trophy,
        "careers": {c["id"]: c for c in cat.list_careers(conn)},
        "career_label": svc.career_label,
    }
    if competition["type"] != "league":
        return context
    index = LeagueIndex(cat.all_club_leagues(conn))
    clubs = cat.league_clubs(conn, competition["id"])
    seasons = set()
    for club in clubs:
        for entry in cat.club_league_history(conn, club["id"]):
            seasons.add(entry["from_season"])
    for result in context["results"]:
        seasons.add(result["season"])
    seasons = sorted(seasons, key=season_key, reverse=True)
    season = season if season in seasons else (seasons[0] if seasons else "")
    members = [
        c for c in clubs if index.league_of(c["id"], season) == competition["id"]
    ]
    return context | {
        "seasons": seasons,
        "season": season,
        "members": members,
        "former": [c for c in clubs if c not in members],
    }


@router.get("/competitions/{competition_id}", response_class=HTMLResponse)
def competition_page(
    request: Request, competition_id: int, conn: Conn, logos_: Logos, season: str = ""
):
    competition = _or_404(cat.get_competition(conn, competition_id), "rozgrywki")
    context = _competition_context(conn, competition, logos_, season)
    return render(request, "competition.html", context)


@router.post("/competitions/{competition_id}", response_class=HTMLResponse)
async def update_competition(
    request: Request, competition_id: int, conn: Conn, logos_: Logos
):
    competition = _or_404(cat.get_competition(conn, competition_id), "rozgrywki")
    form = await form_data(request)
    data, errors = svc.parse_competition_form(form, _ids(cat.list_countries(conn)))
    if not errors and data.type != competition["type"]:
        used = cat.competition_usage(conn, competition_id)
        if used and "league" in (data.type, competition["type"]):
            errors = ["Nie można zmienić ligi na puchar (i odwrotnie), gdy są wyniki."]
    if not errors:
        try:
            cat.update_competition(conn, competition_id, data)
        except cat.DuplicateError:
            errors = ["Takie rozgrywki już są w bazie (ta sama nazwa i państwo)."]
    if errors:
        context = _competition_context(conn, competition, logos_, None)
        context |= {"errors": errors, "form": form}
        return render(request, "competition.html", context, status_code=422)
    return redirect(f"/competitions/{competition_id}", f"Zapisano: {data.name}")


@router.post("/competitions/{competition_id}/delete", response_class=HTMLResponse)
async def delete_competition(
    request: Request, competition_id: int, conn: Conn, logos_: Logos
):
    competition = _or_404(cat.get_competition(conn, competition_id), "rozgrywki")
    form = await form_data(request)
    errors = []
    if not form.get("confirm"):
        errors = ["Zaznacz potwierdzenie, aby usunąć rozgrywki."]
    elif cat.competition_usage(conn, competition_id):
        errors = ["Nie można usunąć rozgrywek, w których są zapisane wyniki."]
    if errors:
        context = _competition_context(conn, competition, logos_, None)
        context |= {"delete_errors": errors}
        return render(request, "competition.html", context, status_code=422)
    cat.delete_competition(conn, competition_id)
    request.app.state.competition_logos.delete(competition_id)
    return redirect("/competitions", f"Usunięto: {competition['name']}")


@router.post("/competitions/{competition_id}/logo", response_class=HTMLResponse)
async def save_competition_logo(
    request: Request, competition_id: int, conn: Conn, logos_: Logos
):
    competition = _or_404(cat.get_competition(conn, competition_id), "rozgrywki")
    form = await request.form()
    logo = form.get("logo")
    try:
        if not isinstance(logo, UploadFile):
            raise ValueError("Wybierz plik z logo.")
        request.app.state.competition_logos.save(
            competition_id, await logo.read(), logo.filename or ""
        )
    except ValueError as error:
        context = _competition_context(conn, competition, logos_, None)
        context |= {"logo_errors": [str(error)]}
        return render(request, "competition.html", context, status_code=422)
    return redirect(
        f"/competitions/{competition_id}", f"Zapisano logo: {competition['name']}"
    )


@router.post("/competitions/{competition_id}/logo/delete", response_class=HTMLResponse)
def delete_competition_logo(request: Request, competition_id: int, conn: Conn):
    competition = _or_404(cat.get_competition(conn, competition_id), "rozgrywki")
    removed = request.app.state.competition_logos.delete(competition_id)
    message = "Usunięto logo" if removed else "Te rozgrywki nie miały logo"
    return redirect(
        f"/competitions/{competition_id}", f"{message}: {competition['name']}"
    )


# ---------- kluby ----------


def _clubs_context(conn: sqlite3.Connection, logos_) -> dict:
    leagues = {lg["id"]: lg for lg in cat.list_leagues(conn)}
    clubs = cat.list_clubs(conn)
    for club in clubs:
        history = cat.club_league_history(conn, club["id"])
        last = history[-1] if history else None
        club["league"] = leagues.get(last["league_id"]) if last else None
        club["league_since"] = last["from_season"] if last else None
    return {
        "clubs": clubs,
        "countries": svc.sort_countries(cat.list_countries(conn)),
        "leagues": list(leagues.values()),
        "logo_url": logos_.url,
        "current_season": cat.latest_season(conn),
    }


@router.get("/clubs", response_class=HTMLResponse)
def clubs_page(request: Request, conn: Conn, logos_: Logos):
    return render(request, "clubs.html", _clubs_context(conn, logos_))


@router.post("/clubs", response_class=HTMLResponse)
async def add_club(request: Request, conn: Conn, logos_: Logos):
    form = await form_data(request)
    data, errors = svc.parse_club_form(form, _ids(cat.list_countries(conn)))
    league = None
    # liga jest opcjonalna; "Od sezonu" jest wypełnione z góry, więc liczy się
    # tylko wtedy, gdy wybrano ligę
    if form.get("league_id"):
        league, league_errors = svc.parse_club_league_form(
            form, _ids(cat.list_leagues(conn))
        )
        errors += league_errors
    if not errors:
        try:
            club_id = cat.add_club(conn, data)
        except cat.DuplicateError:
            errors = ["Ten klub już jest w bazie (ta sama nazwa i państwo)."]
    if errors:
        context = _clubs_context(conn, logos_) | {"errors": errors, "form": form}
        return render(request, "clubs.html", context, status_code=422)
    if league:
        cat.set_club_league(conn, club_id, *league)
    next_url = form.get("next") or f"/clubs/{club_id}"
    if not next_url.startswith("/"):
        next_url = f"/clubs/{club_id}"
    return redirect(next_url, f"Dodano klub: {data.name}")


def _club_context(conn, club: dict, logos_) -> dict:
    history = cat.club_league_history(conn, club["id"])
    stints = conn.execute(
        "SELECT DISTINCT career_id FROM career_clubs WHERE club_id = ?", (club["id"],)
    ).fetchall()
    stint_ids = {r[0] for r in stints}
    careers = [c for c in cat.list_careers(conn) if c["id"] in stint_ids]
    results = cat.list_results(conn, "t.club_id = ?", (club["id"],))
    return {
        "club": club,
        "periods": history_periods(history)[::-1],
        "leagues": cat.list_leagues(conn),
        "countries": svc.sort_countries(cat.list_countries(conn)),
        "careers": careers,
        "results": results,
        "trophies": [r for r in results if comp.result_trophy(r)],
        "result_text": comp.result_text,
        "origin_players": sorted(
            repo.list_players(conn, "p.origin_club_id = ?", (club["id"],)),
            key=lambda p: (position_sort_key(p["position"]), -(p["max_ovr"] or 0)),
        ),
        "group_of": position_sort_key,
        "group_labels": {0: "Bramkarze", 1: "Obrońcy", 2: "Pomocnicy", 3: "Napastnicy"},
        "usage": cat.club_usage(conn, club["id"]),
        "logo": logos_.url(club["id"]),
        "logo_url": logos_.url,
        "status_text": status_text,
        "career_label": svc.career_label,
    }


@router.get("/clubs/{club_id}", response_class=HTMLResponse)
def club_page(request: Request, club_id: int, conn: Conn, logos_: Logos):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    return render(request, "club.html", _club_context(conn, club, logos_))


def _club_errors(request, conn, club, logos_, **extra):
    context = _club_context(conn, club, logos_) | extra
    return render(request, "club.html", context, status_code=422)


@router.post("/clubs/{club_id}", response_class=HTMLResponse)
async def update_club(request: Request, club_id: int, conn: Conn, logos_: Logos):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    form = await form_data(request)
    data, errors = svc.parse_club_form(form, _ids(cat.list_countries(conn)))
    if not errors:
        try:
            cat.update_club(conn, club_id, data)
        except cat.DuplicateError:
            errors = ["Ten klub już jest w bazie (ta sama nazwa i państwo)."]
    if errors:
        return _club_errors(request, conn, club, logos_, errors=errors, form=form)
    return redirect(f"/clubs/{club_id}", f"Zapisano klub: {data.name}")


@router.post("/clubs/{club_id}/delete", response_class=HTMLResponse)
async def delete_club(request: Request, club_id: int, conn: Conn, logos_: Logos):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    form = await form_data(request)
    errors = []
    if not form.get("confirm"):
        errors = ["Zaznacz potwierdzenie, aby usunąć klub."]
    elif (
        cat.club_usage(conn, club_id)["careers"]
        or cat.club_usage(conn, club_id)["results"]
    ):
        errors = ["Tego klubu nie można usunąć, bo prowadziłeś nim karierę."]
    if errors:
        return _club_errors(request, conn, club, logos_, delete_errors=errors)
    cat.delete_club(conn, club_id)
    logos_.delete(club_id)
    return redirect("/clubs", f"Usunięto klub: {club['name']}")


@router.post("/clubs/{club_id}/leagues", response_class=HTMLResponse)
async def add_club_league(request: Request, club_id: int, conn: Conn, logos_: Logos):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    form = await form_data(request)
    entry, errors = svc.parse_club_league_form(form, _ids(cat.list_leagues(conn)))
    if errors:
        return _club_errors(
            request, conn, club, logos_, league_errors=errors, league_form=form
        )
    cat.set_club_league(conn, club_id, *entry)
    league = cat.get_competition(conn, entry[0])
    return redirect(
        f"/clubs/{club_id}", f"Od sezonu {entry[1]}: {club['name']} w {league['name']}"
    )


@router.post("/clubs/{club_id}/leagues/{entry_id}/delete", response_class=HTMLResponse)
def delete_club_league(club_id: int, entry_id: int, conn: Conn):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    cat.delete_club_league(conn, club_id, entry_id)
    return redirect(
        f"/clubs/{club_id}", f"Usunięto wpis z historii lig: {club['name']}"
    )


@router.post("/clubs/{club_id}/logo", response_class=HTMLResponse)
async def save_logo(request: Request, club_id: int, conn: Conn, logos_: Logos):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    form = await request.form()
    logo = form.get("logo")
    try:
        if not isinstance(logo, UploadFile):
            raise ValueError("Wybierz plik z logo.")
        logos_.save(club_id, await logo.read(), logo.filename or "")
    except ValueError as error:
        return _club_errors(request, conn, club, logos_, logo_errors=[str(error)])
    return redirect(f"/clubs/{club_id}", f"Zapisano logo: {club['name']}")


@router.post("/clubs/{club_id}/logo/delete", response_class=HTMLResponse)
def delete_logo(club_id: int, conn: Conn, logos_: Logos):
    club = _or_404(cat.get_club(conn, club_id), "klub")
    removed = logos_.delete(club_id)
    message = "Usunięto logo" if removed else "Ten klub nie miał logo"
    return redirect(f"/clubs/{club_id}", f"{message}: {club['name']}")

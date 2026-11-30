"""Kariery: menedżer, jego kluby w czasie, wyniki zespołu w rozgrywkach i trofea."""

import sqlite3

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain import competitions as comp
from careertracker.domain.leagues import LeagueIndex, history_periods, value_at
from careertracker.domain.seasons import next_season, season_key
from careertracker.services import catalog as svc
from careertracker.services import squad
from careertracker.services.potential import build_model
from careertracker.web.deps import Conn, Logos, form_data
from careertracker.web.templating import redirect, render

router = APIRouter(prefix="/careers")


def _career_or_404(conn, career_id: int) -> dict:
    career = cat.get_career(conn, career_id)
    if career is None:
        raise HTTPException(404, "Nie ma takiej kariery.")
    return career


def _countries(conn) -> list[dict]:
    return svc.sort_countries(cat.list_countries(conn))


def _trophy_count(conn, career_id: int) -> int:
    return sum(
        comp.is_trophy(r["competition_type"], r["league_position"], r["stage"])
        for r in cat.list_results(conn, "t.career_id = ?", (career_id,))
    )


# ---------- lista ----------


def _list_context(conn: sqlite3.Connection, logos_) -> dict:
    careers = cat.list_careers(conn)
    for career in careers:
        career["trophies"] = _trophy_count(conn, career["id"])
    return {
        "careers": careers,
        "clubs": cat.list_clubs(conn),
        "countries": _countries(conn),
        "career_label": svc.career_label,
        "logo_url": logos_.url,
    }


@router.get("", response_class=HTMLResponse)
def careers_page(request: Request, conn: Conn, logos_: Logos):
    return render(request, "careers.html", _list_context(conn, logos_))


@router.post("", response_class=HTMLResponse)
async def add_career(request: Request, conn: Conn, logos_: Logos):
    form = await form_data(request)
    data, errors = svc.parse_career_form(form, {c["id"] for c in _countries(conn)})
    start, start_errors = svc.parse_from_season_form(
        form, {c["id"] for c in cat.list_clubs(conn)}, "club_id", "Prowadzony klub"
    )
    errors += start_errors
    if errors:
        context = _list_context(conn, logos_) | {"errors": errors, "form": form}
        return render(request, "careers.html", context, status_code=422)
    career_id = cat.add_career(conn, data)
    cat.set_career_club(conn, career_id, *start)
    return redirect(f"/careers/{career_id}", f"Dodano karierę: {data.manager_name}")


# ---------- karta kariery ----------


def _season_blocks(results: list[dict], stints: list[dict], player_seasons: set):
    """Sezony kariery od najnowszego, każdy z klubem, wynikami i bilansem."""
    labels = {r["season"] for r in results} | player_seasons
    labels |= {s["from_season"] for s in stints}
    blocks = []
    for label in sorted(labels, key=season_key, reverse=True):
        rows = [r for r in results if r["season"] == label]
        totals = {}
        for key in ("wins", "draws", "losses", "goals_for", "goals_against"):
            values = [r[key] for r in rows if r[key] is not None]
            totals[key] = sum(values) if values else None
        blocks.append(
            {
                "season": label,
                "club_id": value_at(stints, label, "club_id"),
                "club_name": value_at(stints, label, "club_name"),
                "results": rows,
                "totals": totals,
                "trophies": [
                    r
                    for r in rows
                    if comp.is_trophy(
                        r["competition_type"], r["league_position"], r["stage"]
                    )
                ],
            }
        )
    return blocks


def _trophy_cabinet(results: list[dict]) -> list[dict]:
    cabinet = {}
    for r in results:
        if comp.is_trophy(r["competition_type"], r["league_position"], r["stage"]):
            entry = cabinet.setdefault(
                r["competition_id"],
                {
                    "name": r["competition_name"],
                    "type": r["competition_type"],
                    "seasons": [],
                },
            )
            entry["seasons"].append(r["season"])
    return sorted(cabinet.values(), key=lambda e: (-len(e["seasons"]), e["name"]))


def _career_context(conn, career: dict, logos_) -> dict:
    stints = cat.career_clubs(conn, career["id"])
    results = cat.list_results(conn, "t.career_id = ?", (career["id"],))
    players = repo.list_players(conn, "p.career_id = ?", (career["id"],))
    player_seasons = set(repo.career_seasons(conn, career["id"]))
    blocks = _season_blocks(results, stints, player_seasons)
    latest = blocks[0]["season"] if blocks else ""
    return {
        "career": career,
        "periods": history_periods(stints)[::-1],
        "blocks": blocks,
        "cabinet": _trophy_cabinet(results),
        "players_count": len(players),
        "active_players": sum(1 for p in players if not p["squad_status"]),
        "suggested_season": latest,
        "next_season": next_season(latest) if latest else "",
        "competitions": cat.list_competitions(conn),
        "types": comp.TYPES,
        "stages": comp.STAGES,
        "result_text": comp.result_text,
        "clubs": cat.list_clubs(conn),
        "countries": _countries(conn),
        "logo_url": logos_.url,
        "career_label": svc.career_label,
    }


@router.get("/{career_id}", response_class=HTMLResponse)
def career_page(request: Request, career_id: int, conn: Conn, logos_: Logos):
    career = _career_or_404(conn, career_id)
    return render(request, "career.html", _career_context(conn, career, logos_))


def _career_errors(request, conn, career, logos_, **extra):
    context = _career_context(conn, career, logos_) | extra
    return render(request, "career.html", context, status_code=422)


@router.post("/{career_id}", response_class=HTMLResponse)
async def update_career(request: Request, career_id: int, conn: Conn, logos_: Logos):
    career = _career_or_404(conn, career_id)
    form = await form_data(request)
    data, errors = svc.parse_career_form(form, {c["id"] for c in _countries(conn)})
    if errors:
        return _career_errors(
            request, conn, career, logos_, edit_errors=errors, edit_form=form
        )
    cat.update_career(conn, career_id, data)
    return redirect(f"/careers/{career_id}", "Zapisano karierę.")


@router.post("/{career_id}/delete", response_class=HTMLResponse)
async def delete_career(request: Request, career_id: int, conn: Conn, logos_: Logos):
    career = _career_or_404(conn, career_id)
    form = await form_data(request)
    if not form.get("confirm"):
        return _career_errors(
            request,
            conn,
            career,
            logos_,
            delete_errors=["Zaznacz potwierdzenie, aby usunąć karierę."],
        )
    cat.delete_career(conn, career_id)
    return redirect("/careers", f"Usunięto karierę {svc.career_label(career)}.")


# ---------- kadra sezonu ----------


@router.get("/{career_id}/squad", response_class=HTMLResponse)
def squad_page(
    request: Request, career_id: int, conn: Conn, logos_: Logos, season: str = ""
):
    career = _career_or_404(conn, career_id)
    labels = sorted(repo.career_seasons(conn, career_id), key=season_key, reverse=True)
    season = season if season in labels else (labels[0] if labels else "")
    players = repo.list_players(conn, "p.career_id = ?", (career_id,))
    ids = {p["id"] for p in players}
    seasons = [s for s in repo.all_seasons(conn) if s["player_id"] in ids]
    rows = squad.build_squad(players, seasons, season, build_model(conn))
    stints = cat.career_clubs(conn, career_id)
    club_id = value_at(stints, season, "club_id") if season else None
    results = cat.list_results(
        conn, "t.career_id = ? AND t.season = ?", (career_id, season)
    )
    context = {
        "career": career,
        "labels": labels,
        "season": season,
        "rows": rows,
        "summary": squad.summarize(rows),
        "club": cat.get_club(conn, club_id) if club_id else None,
        "results": results,
        "result_text": comp.result_text,
        "is_trophy": comp.is_trophy,
        "logo_url": logos_.url,
        "group_labels": {0: "Bramkarze", 1: "Obrońcy", 2: "Pomocnicy", 3: "Napastnicy"},
    }
    return render(request, "squad.html", context)


# ---------- kluby menedżera ----------


@router.post("/{career_id}/clubs", response_class=HTMLResponse)
async def add_career_club(request: Request, career_id: int, conn: Conn, logos_: Logos):
    career = _career_or_404(conn, career_id)
    form = await form_data(request)
    entry, errors = svc.parse_from_season_form(
        form, {c["id"] for c in cat.list_clubs(conn)}, "club_id", "Klub"
    )
    if errors:
        return _career_errors(
            request, conn, career, logos_, club_errors=errors, club_form=form
        )
    cat.set_career_club(conn, career_id, *entry)
    club = cat.get_club(conn, entry[0])
    return redirect(
        f"/careers/{career_id}",
        f"Od sezonu {entry[1]} {career['manager_name']} prowadzi {club['name']}.",
    )


@router.post("/{career_id}/clubs/{entry_id}/delete", response_class=HTMLResponse)
async def delete_career_club(
    request: Request, career_id: int, entry_id: int, conn: Conn, logos_: Logos
):
    career = _career_or_404(conn, career_id)
    if len(cat.career_clubs(conn, career_id)) <= 1:
        return _career_errors(
            request,
            conn,
            career,
            logos_,
            club_errors=["Kariera musi mieć przynajmniej jeden klub."],
        )
    cat.delete_career_club(conn, career_id, entry_id)
    return redirect(f"/careers/{career_id}", "Usunięto wpis z historii klubów.")


# ---------- wyniki zespołu ----------


@router.post("/{career_id}/results", response_class=HTMLResponse)
async def save_result(request: Request, career_id: int, conn: Conn, logos_: Logos):
    career = _career_or_404(conn, career_id)
    form = await form_data(request)
    competitions = {c["id"]: c for c in cat.list_competitions(conn)}
    stints = cat.career_clubs(conn, career_id)
    season = svc.text(form, "season")
    club_id = value_at(stints, season, "club_id") if season else None
    data, errors = svc.parse_result_form(form, competitions, club_id)
    if errors:
        return _career_errors(
            request, conn, career, logos_, result_errors=errors, result_form=form
        )
    cat.save_result(conn, career_id, data)

    # Miejsce w lidze oznacza, że klub w tym sezonie w niej grał: dopisz historię.
    competition = competitions[data.competition_id]
    if competition["type"] == "league":
        index = LeagueIndex(cat.all_club_leagues(conn))
        if index.league_of(club_id, data.season) != competition["id"]:
            cat.set_club_league(conn, club_id, competition["id"], data.season)

    text = comp.result_text(competition["type"], data.league_position, data.stage)
    return redirect(
        f"/careers/{career_id}#season-{data.season}",
        f"Zapisano: {competition['name']} {data.season} - {text}.",
    )


@router.post("/{career_id}/results/{result_id}/delete", response_class=HTMLResponse)
def delete_result(career_id: int, result_id: int, conn: Conn):
    _career_or_404(conn, career_id)
    cat.delete_result(conn, career_id, result_id)
    return redirect(f"/careers/{career_id}", "Usunięto wynik.")

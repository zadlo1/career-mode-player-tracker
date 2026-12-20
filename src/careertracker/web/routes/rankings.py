"""Rankingi z filtrami (gra, klub, ulubieni, typ, pozycja, minimum meczów)."""

import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain.leagues import CareerClubIndex, LeagueIndex
from careertracker.services import competition_stats as cstats
from careertracker.services import players as player_svc
from careertracker.services import rankings as svc
from careertracker.services.catalog import career_label
from careertracker.services.images import ClubLogos
from careertracker.web.deps import Conn, Logos
from careertracker.web.profile import career_filter
from careertracker.web.templating import render, templates

router = APIRouter()


def _context(request: Request, conn: sqlite3.Connection, logos_: ClubLogos) -> dict:
    q = request.query_params

    def number(key):
        return int(q[key]) if q.get(key, "").isdigit() else None

    filters = player_svc.PlayerFilters(
        career_id=career_filter(request),
        favorites=q.get("fav") == "1",
        type=q.get("type", ""),
    )
    season_filter = svc.SeasonFilter(
        club_id=number("club"),
        league_id=number("league"),
        leagues=LeagueIndex(cat.all_club_leagues(conn)),
    )
    mode = q.get("mode") if q.get("mode") in svc.MODES else "players"
    position = q.get("position", "")
    min_text = q.get("min_matches", "")
    min_matches = int(min_text) if min_text.isdigit() else svc.DEFAULT_MIN_MATCHES
    players = player_svc.filter_players(repo.list_players(conn), filters)
    club_index = CareerClubIndex(cat.all_career_clubs(conn))
    seasons = [
        s | {"club_id": club_index.club_of(s["career_id"], s["season"])}
        for s in repo.all_seasons(conn)
    ]
    competition_id = number("competition")
    if competition_id is not None:
        seasons = cstats.competition_seasons(
            seasons, repo.all_season_stats(conn), competition_id
        )
    rankings = svc.build_rankings(
        players,
        seasons,
        mode,
        position,
        min_matches,
        season_filter,
        results=cat.list_results(conn),
    )
    selected = q.get("ranking", "")
    keys = [r.key for r in rankings]
    return {
        "filters": filters,
        "mode": mode,
        "modes": svc.MODES,
        "position": position,
        "position_options": svc.position_options(),
        "min_matches": max(1, min_matches),
        "rankings": rankings,
        "selected": selected if selected in keys else (keys[0] if keys else ""),
        "top_n": svc.TOP_N,
        "season_filter": season_filter,
        "competition_id": competition_id,
        "competition_options": [
            (
                c["id"],
                c["name"] + (f" ({c['country_name']})" if c["country_name"] else ""),
            )
            for c in cat.list_competitions(conn)
        ],
        "career_options": [(c["id"], career_label(c)) for c in cat.list_careers(conn)],
        "club_options": [(c["id"], c["name"]) for c in cat.list_clubs(conn)],
        "league_options": [
            (lg["id"], f"{lg['name']} ({lg['country_name']})")
            for lg in cat.list_leagues(conn)
        ],
        "type_options": player_svc.TYPE_OPTIONS,
        "logo_url": logos_.url,
    }


@router.get("/rankings", response_class=HTMLResponse)
def rankings_page(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    context = _context(request, conn, logos_)
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(request, "partials/rankings.html", context)
    return render(request, "rankings.html", context)


@router.get("/rankings/results", response_class=HTMLResponse)
def rankings_results(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    context = _context(request, conn, logos_)
    return templates.TemplateResponse(request, "partials/rankings.html", context)

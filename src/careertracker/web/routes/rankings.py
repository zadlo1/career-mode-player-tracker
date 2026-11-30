"""Rankingi z filtrami (gra, klub, ulubieni, typ, pozycja, minimum meczów)."""

import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from careertracker.db import repository as repo
from careertracker.services import players as player_svc
from careertracker.services import rankings as svc
from careertracker.services.images import ClubLogos
from careertracker.web.deps import Conn, Logos
from careertracker.web.templating import render, templates

router = APIRouter()


def _context(request: Request, conn: sqlite3.Connection, logos_: ClubLogos) -> dict:
    q = request.query_params
    game = q.get("game", "")
    filters = player_svc.PlayerFilters(
        game=int(game) if game.isdigit() else None,
        club=q.get("club", ""),
        favorites=q.get("fav") == "1",
        type=q.get("type", ""),
    )
    mode = q.get("mode") if q.get("mode") in svc.MODES else "players"
    position = q.get("position", "")
    min_text = q.get("min_matches", "")
    min_matches = int(min_text) if min_text.isdigit() else svc.DEFAULT_MIN_MATCHES
    players = player_svc.filter_players(repo.list_players(conn), filters)
    rankings = svc.build_rankings(
        players, repo.all_seasons(conn), mode, position, min_matches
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
        "games": repo.games(conn),
        "clubs": repo.managed_clubs(conn),
        "type_options": player_svc.TYPE_OPTIONS,
        "logo_url": logos_.url,
    }


@router.get("/rankings", response_class=HTMLResponse)
def rankings_page(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    return render(request, "rankings.html", _context(request, conn, logos_))


@router.get("/rankings/results", response_class=HTMLResponse)
def rankings_results(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    context = _context(request, conn, logos_)
    return templates.TemplateResponse(request, "partials/rankings.html", context)

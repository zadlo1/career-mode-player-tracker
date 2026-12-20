"""Strona startowa: pulpit bieżącej kariery albo pierwsze kroki przy pustej bazie."""

import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain import competitions as comp
from careertracker.domain.leagues import value_at
from careertracker.domain.seasons import next_season, season_key
from careertracker.services import overview, squad
from careertracker.services.catalog import TRANSFER_KINDS, career_label
from careertracker.services.potential import build_model
from careertracker.services.trophies import cabinet as trophy_cabinet
from careertracker.web.deps import Conn, Logos
from careertracker.web.profile import is_all_careers, profile_career_id
from careertracker.web.templating import render

router = APIRouter()


def _onboarding(conn: sqlite3.Connection) -> list[dict]:
    counts = {
        table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("competitions", "clubs", "careers", "players")
    }
    return [
        {
            "done": counts["competitions"] > 0,
            "title": "Dodaj rozgrywki",
            "text": "ligę, w której grasz, puchary krajowe i rozgrywki europejskie",
            "href": "/competitions#add-competition",
        },
        {
            "done": counts["clubs"] > 0,
            "title": "Dodaj klub",
            "text": "klub, który poprowadzisz (z ligą od pierwszego sezonu)",
            "href": "/clubs#add-club",
        },
        {
            "done": counts["careers"] > 0,
            "title": "Utwórz karierę",
            "text": "menedżer, jego narodowość, gra i pierwszy klub",
            "href": "/careers",
        },
        {
            "done": counts["players"] > 0,
            "title": "Dodaj zawodników",
            "text": "kadrę, a potem sezony w aktualizacji sezonu",
            "href": "/players",
        },
    ]


def _dashboard(conn: sqlite3.Connection, career: dict, logos_) -> dict:
    career_id = career["id"]
    stints = cat.career_clubs(conn, career_id)
    results = cat.list_results(conn, "t.career_id = ?", (career_id,))
    player_seasons = repo.career_seasons(conn, career_id)
    labels = sorted(
        set(player_seasons)
        | {r["season"] for r in results}
        | {s["from_season"] for s in stints},
        key=season_key,
    )
    current = labels[-1] if labels else ""
    results_seasons = sorted({r["season"] for r in results}, key=season_key)
    results_season = results_seasons[-1] if results_seasons else ""
    season_results = [r for r in results if r["season"] == results_season]

    players = repo.list_players(conn, "p.career_id = ?", (career_id,))
    ids = {p["id"] for p in players}
    seasons = [s for s in repo.all_seasons(conn) if s["player_id"] in ids]
    squad_season = player_seasons[-1] if player_seasons else ""
    rows = squad.build_squad(players, seasons, squad_season, build_model(conn))
    active = [p for p in players if not p["squad_status"]]
    with_current = {s["player_id"] for s in seasons if s["season"] == current}
    missing = [p for p in active if p["id"] not in with_current]

    trophies = [r for r in results if comp.result_trophy(r)]
    club_id = value_at(stints, current, "club_id") if current else career["club_id"]
    return {
        "career": career,
        "current_season": current,
        "next_season": next_season(current) if current else "",
        "club": cat.get_club(conn, club_id) if club_id else None,
        "results_season": results_season,
        "season_results": season_results,
        "squad_season": squad_season,
        "summary": squad.summarize(rows),
        "active_count": len(active),
        "missing": missing,
        "trophies": trophies,
        "transfers": repo.career_transfers(conn, career_id),
        "transfer_kinds": TRANSFER_KINDS,
        "result_text": comp.result_text,
        "is_trophy": comp.is_trophy,
        "logo_url": logos_.url,
    }


@router.get("/", response_class=HTMLResponse)
def home(request: Request, conn: Conn, logos_: Logos):
    careers = cat.list_careers(conn)
    if not careers:
        return render(request, "home.html", {"steps": _onboarding(conn)})
    raw = request.query_params.get("career")
    if raw is None and is_all_careers(request):
        return render(request, "overview.html", _overview(conn, careers, logos_))
    wanted = raw or str(profile_career_id(request) or "")
    career = next((c for c in careers if str(c["id"]) == wanted), careers[0])
    return render(request, "home.html", _dashboard(conn, career, logos_))


def _overview(conn: sqlite3.Connection, careers: list[dict], logos_) -> dict:
    """Profil "Wszystkie kariery": porównanie karier i wspólna gablota."""
    summaries = overview.summarize_careers(
        careers,
        cat.list_results(conn),
        cat.all_career_clubs(conn),
        repo.list_players(conn),
        repo.all_seasons(conn),
    )
    all_trophies = [t for s in summaries for t in s.trophies]
    return {
        "summaries": summaries,
        "leaders": overview.leaders(summaries),
        "trophy_types": overview.TROPHY_TYPES,
        "cabinet": trophy_cabinet(all_trophies),
        "trophy_total": len(all_trophies),
        "career_label": career_label,
        "logo_url": logos_.url,
    }

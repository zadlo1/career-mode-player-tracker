"""Aktualizacja sezonu całej kadry jednej kariery."""

from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from careertracker.db import repository as repo
from careertracker.domain.positions import POSITIONS
from careertracker.services import season_update as svc
from careertracker.web.deps import Conn, form_data
from careertracker.web.templating import redirect, render

router = APIRouter(prefix="/season-update")


def _career(request: Request, players: list[dict]) -> tuple[int, str] | None:
    options = svc.careers(players)
    q = request.query_params
    game = q.get("game", "")
    chosen = (int(game), q.get("club", "")) if game.isdigit() else None
    if chosen in options:
        return chosen
    return options[0] if options else None


def _base(request: Request, conn, mode: str) -> dict:
    players = repo.list_players(conn)
    career = _career(request, players)
    return {
        "careers": svc.careers(players),
        "career": career,
        "mode": mode,
        "players": players,
    }


def _start_context(conn, context: dict) -> dict:
    game, club = context["career"]
    squad = [
        p for p in context["players"] if p["game"] == game and p["managed_club"] == club
    ]
    table = svc.build_start_table(squad, repo.all_seasons(conn))
    return context | {
        "table": table,
        "statuses": svc.STATUSES,
        "positions": POSITIONS,
    }


def _end_context(request: Request, conn, context: dict) -> dict:
    game, club = context["career"]
    labels = repo.career_seasons(conn, game, club)[::-1]
    label = request.query_params.get("season", "")
    if label not in labels:
        label = labels[0] if labels else ""
    rows = svc.sort_stats_rows(repo.career_season_rows(conn, game, club, label))
    return context | {"labels": labels, "label": label, "rows": rows}


@router.get("", response_class=HTMLResponse)
def season_update_page(
    request: Request,
    conn: Conn,
    mode: str = "start",
):
    mode = "end" if mode == "end" else "start"
    context = _base(request, conn, mode)
    if context["career"] is not None:
        if mode == "start":
            context = _start_context(conn, context)
        else:
            context = _end_context(request, conn, context)
    return render(request, "season_update.html", context)


def _career_url(game: int, club: str, mode: str, **extra) -> str:
    return "/season-update?" + urlencode(
        {"game": game, "club": club, "mode": mode, **extra}
    )


@router.post("/start", response_class=HTMLResponse)
async def save_start(request: Request, conn: Conn):
    form = await form_data(request)
    context = _base(request, conn, "start")
    if context["career"] is None:
        return redirect("/season-update")
    context = _start_context(conn, context)
    new_seasons, status_updates, errors = svc.process_start_form(form, context["table"])
    if errors:
        context |= {"errors": errors, "form": form}
        return render(request, "season_update.html", context, status_code=422)

    for pid, label, position, age, ovr, value in new_seasons:
        repo.add_season(conn, pid, repo.SeasonData(label, position, age, ovr, value))
    for pid, status, left_to, left_season in status_updates:
        repo.set_player_status(conn, pid, status, left_to, left_season)

    parts = []
    if new_seasons:
        parts.append(
            f"nowy sezon {form['label'].strip()} dla {len(new_seasons)} zawodników"
        )
    if status_updates:
        parts.append(f"odejścia: {len(status_updates)}")
    game, club = context["career"]
    return redirect(
        _career_url(game, club, "start"), "Zapisano: " + ", ".join(parts) + "."
    )


@router.post("/end", response_class=HTMLResponse)
async def save_end(request: Request, conn: Conn):
    form = await form_data(request)
    context = _base(request, conn, "end")
    if context["career"] is None:
        return redirect("/season-update")
    context = _end_context(request, conn, context)
    game, club = context["career"]
    url = _career_url(game, club, "end", season=context["label"])
    changes, errors = svc.process_stats_form(form, context["rows"])
    if errors:
        context |= {"errors": errors, "form": form}
        return render(request, "season_update.html", context, status_code=422)
    if not changes:
        return redirect(url, "Nic się nie zmieniło, więc nic nie zapisano.")
    repo.update_season_stats(conn, changes)
    return redirect(
        url,
        f"Zapisano statystyki sezonu {context['label']}: "
        f"zmienione wiersze: {len(changes)}.",
    )

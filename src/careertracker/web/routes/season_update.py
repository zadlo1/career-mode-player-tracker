"""Aktualizacja sezonu całej kadry jednej kariery."""

from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain.leagues import value_at
from careertracker.domain.positions import POSITIONS
from careertracker.services import competition_stats as cstats
from careertracker.services import season_update as svc
from careertracker.services.catalog import career_label
from careertracker.services.transfers import record_departure
from careertracker.web.deps import Conn, form_data
from careertracker.web.templating import redirect, render

router = APIRouter(prefix="/season-update")


def _base(request: Request, conn, mode: str) -> dict:
    careers = cat.list_careers(conn)
    raw = request.query_params.get("career", "")
    chosen = next((c for c in careers if str(c["id"]) == raw), None)
    career = chosen or (careers[0] if careers else None)
    return {
        "careers": [(c["id"], career_label(c)) for c in careers],
        "career": career,
        "mode": mode,
    }


def _start_context(conn, context: dict) -> dict:
    career = context["career"]
    squad = repo.list_players(conn, "p.career_id = ?", (career["id"],))
    stints = cat.career_clubs(conn, career["id"])
    clubs = cat.list_clubs(conn)
    table = svc.build_start_table(
        squad,
        repo.all_seasons(conn),
        club_of=lambda season: value_at(stints, season, "club_id"),
        club_names={c["id"]: c["name"] for c in clubs},
    )
    career_seasons = [
        s for s in repo.all_seasons(conn) if s["career_id"] == career["id"]
    ]
    show_potential = career["game"] >= svc.VISIBLE_POTENTIAL_GAME or any(
        s["potential"] is not None for s in career_seasons
    )
    return context | {
        "table": table,
        "show_potential": show_potential,
        "squad_size": len(squad),
        "statuses": svc.STATUSES,
        "positions": POSITIONS,
        "clubs": clubs,
        "club_names": {c["id"]: c["name"] for c in clubs},
    }


def _end_context(request: Request, conn, context: dict) -> dict:
    career_id = context["career"]["id"]
    labels = repo.career_seasons(conn, career_id)[::-1]
    label = request.query_params.get("season", "")
    if label not in labels:
        label = labels[0] if labels else ""
    rows = svc.sort_stats_rows(repo.career_season_rows(conn, career_id, label))
    stats = repo.season_stats(conn, [r["season_id"] for r in rows])
    for r in rows:
        r["breakdown"] = cstats.current_values(stats.get(r["season_id"], []))
    results = cat.list_results(
        conn, "t.career_id = ? AND t.season = ?", (career_id, label)
    )
    competitions = cstats.season_competitions(
        results, [s for items in stats.values() for s in items]
    )
    return context | {
        "labels": labels,
        "label": label,
        "rows": rows,
        "competitions": competitions,
        "field_name": cstats.field_name,
    }


@router.get("", response_class=HTMLResponse)
def season_update_page(request: Request, conn: Conn, mode: str = "start"):
    mode = "end" if mode == "end" else "start"
    context = _base(request, conn, mode)
    if context["career"] is not None:
        if mode == "start":
            context = _start_context(conn, context)
        else:
            context = _end_context(request, conn, context)
    return render(request, "season_update.html", context)


def _career_url(career_id: int, mode: str, **extra) -> str:
    return "/season-update?" + urlencode({"career": career_id, "mode": mode, **extra})


@router.post("/start", response_class=HTMLResponse)
async def save_start(request: Request, conn: Conn):
    form = await form_data(request)
    context = _base(request, conn, "start")
    if context["career"] is None:
        return redirect("/season-update")
    context = _start_context(conn, context)
    clubs = {c["id"] for c in context["clubs"]}
    new_seasons, status_updates, errors = svc.process_start_form(
        form, context["table"], clubs
    )
    if errors:
        context |= {"errors": errors, "form": form}
        return render(request, "season_update.html", context, status_code=422)

    career = context["career"]
    stints = cat.career_clubs(conn, career["id"])
    label = form["label"].strip()
    club_id = value_at(stints, label, "club_id")
    for pid, label, position, age, ovr, value, potential in new_seasons:
        data = repo.SeasonData(label, position, age, ovr, value, potential=potential)
        repo.add_season(conn, pid, data)
    for pid, status, left_to, left_season, fee in status_updates:
        if status == svc.STATUS_LOAN:
            transfer = repo.TransferData(left_season, "loan", club_id, left_to)
            repo.add_transfer(conn, pid, transfer)
            continue
        repo.set_player_status(conn, pid, status, left_to, left_season)
        if status == svc.STATUS_LEFT:
            last = context["table"].last_by_player.get(pid)
            from_club = value_at(stints, last, "club_id") if last else club_id
            record_departure(conn, pid, left_season, from_club, left_to, fee)

    parts = []
    if new_seasons:
        parts.append(
            f"nowy sezon {form['label'].strip()} dla {len(new_seasons)} zawodników"
        )
    loans = sum(1 for u in status_updates if u[1] == svc.STATUS_LOAN)
    if loans:
        parts.append(f"wypożyczenia: {loans}")
    if len(status_updates) > loans:
        parts.append(f"odejścia: {len(status_updates) - loans}")
    return redirect(
        _career_url(career["id"], "start"), "Zapisano: " + ", ".join(parts) + "."
    )


@router.post("/end", response_class=HTMLResponse)
async def save_end(request: Request, conn: Conn):
    form = await form_data(request)
    context = _base(request, conn, "end")
    if context["career"] is None:
        return redirect("/season-update")
    context = _end_context(request, conn, context)
    url = _career_url(context["career"]["id"], "end", season=context["label"])
    competitions = context["competitions"]
    if competitions:
        changes, errors = [], []
        for r in context["rows"]:
            breakdown, row_errors = cstats.parse_breakdown(
                form, str(r["season_id"]), competitions, r["shown_name"]
            )
            errors += row_errors
            if not row_errors and breakdown != r["breakdown"]:
                changes.append((r["season_id"], breakdown))
    else:
        changes, errors = svc.process_stats_form(form, context["rows"])
    if errors:
        context |= {"errors": errors, "form": form}
        return render(request, "season_update.html", context, status_code=422)
    if not changes:
        return redirect(url, "Nic się nie zmieniło, więc nic nie zapisano.")
    if competitions:
        for season_id, breakdown in changes:
            repo.set_season_stats(conn, season_id, breakdown)
            if not breakdown:
                repo.update_season_stats(conn, [(0, 0, 0, season_id)])
    else:
        repo.update_season_stats(conn, changes)
    return redirect(
        url,
        f"Zapisano statystyki sezonu {context['label']}: "
        f"zmienione wiersze: {len(changes)}.",
    )

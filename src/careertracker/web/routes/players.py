"""Lista zawodników, karta zawodnika, sezony, ulubieni i zdjęcia."""

import sqlite3

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain.leagues import CareerClubIndex, LeagueIndex
from careertracker.domain.seasons import next_season
from careertracker.services import competition_stats as cstats
from careertracker.services import players as svc
from careertracker.services.catalog import (
    TRANSFER_KINDS,
    career_label,
    parse_transfer_form,
    sort_countries,
)
from careertracker.services.images import ClubLogos, PlayerPhotos
from careertracker.services.potential import (
    build_model,
    model_summary,
    player_potentials,
)
from careertracker.services.transfers import (
    apply_transfer,
    away_rows,
    career_club_at,
    record_departure,
    season_timeline,
)
from careertracker.services.trophies import cabinet, trophies_by_player
from careertracker.web.charts import ovr_chart, value_chart
from careertracker.web.deps import Conn, Logos, Photos, form_data
from careertracker.web.profile import career_filter
from careertracker.web.templating import redirect, render, templates

router = APIRouter()


def _int_param(request: Request, key: str) -> int | None:
    value = request.query_params.get(key, "")
    return int(value) if value.isdigit() else None


def _filters(request: Request) -> svc.PlayerFilters:
    q = request.query_params
    return svc.PlayerFilters(
        search=q.get("search", ""),
        career_id=career_filter(request),
        nationality_id=_int_param(request, "country"),
        origin_club_id=_int_param(request, "origin"),
        favorites=q.get("fav") == "1",
        type=q.get("type", ""),
        status=q.get("status", ""),
        sort=q.get("sort", "max_ovr"),
        desc=q.get("order", "desc") != "asc",
    )


def _form_options(conn: sqlite3.Connection) -> dict:
    careers = cat.list_careers(conn)
    return {
        "careers": careers,
        "career_options": [(c["id"], career_label(c)) for c in careers],
        # obecny klub każdej kariery: domyślny klub początkowy nowego zawodnika
        "career_clubs": {c["id"]: c["club_id"] for c in careers},
        "countries": sort_countries(cat.list_countries(conn)),
        "clubs": cat.list_clubs(conn),
    }


def _choices(conn: sqlite3.Connection) -> svc.Choices:
    options = _form_options(conn)
    return svc.Choices(
        countries={c["id"] for c in options["countries"]},
        clubs={c["id"] for c in options["clubs"]},
        careers={c["id"] for c in options["careers"]},
    )


def _list_context(conn, request: Request, logos_: ClubLogos) -> dict:
    filters = _filters(request)
    everyone = repo.list_players(conn)
    shown = svc.filter_players(everyone, filters)
    return {
        "filters": filters,
        "players": shown,
        "total": len(everyone),
        "logo_url": logos_.url,
        "status_text": svc.status_text,
        "sort_options": svc.SORT_OPTIONS,
        "type_options": svc.TYPE_OPTIONS,
        "status_options": svc.STATUS_OPTIONS,
        "used_countries": sorted(
            {
                (p["nationality_id"], p["nationality_name"])
                for p in everyone
                if p["nationality_id"]
            },
            key=lambda c: c[1],
        ),
        "used_origins": sorted(
            {
                (p["origin_club_id"], p["origin_club"])
                for p in everyone
                if p["origin_club_id"]
            },
            key=lambda c: c[1].lower(),
        ),
    }


@router.get("/players", response_class=HTMLResponse)
def players_page(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    if request.headers.get("HX-Request"):
        # filtry odświeżają samą tabelę, a adres strony w pasku zostaje pełny
        context = _list_context(conn, request, logos_)
        return templates.TemplateResponse(
            request, "partials/players_table.html", context
        )
    context = _list_context(conn, request, logos_) | _form_options(conn)
    return render(request, "players.html", context)


@router.get("/players/table", response_class=HTMLResponse)
def players_table(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    """Sama tabela (HTMX odświeża ją po zmianie filtrów)."""
    context = _list_context(conn, request, logos_)
    return templates.TemplateResponse(request, "partials/players_table.html", context)


@router.post("/players", response_class=HTMLResponse)
async def add_player(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    form = await form_data(request)
    data, errors = svc.parse_player_form(form, _choices(conn))
    if errors:
        context = _list_context(conn, request, logos_) | _form_options(conn)
        context |= {"add_errors": errors, "add_form": form}
        return render(request, "players.html", context, status_code=422)
    player_id = repo.add_player(conn, data)
    return redirect(
        f"/players/{player_id}", f"Dodano: {data.display_name or data.name}"
    )


# ---------- karta zawodnika ----------


def _player_or_404(conn, player_id: int) -> dict:
    player = repo.get_player(conn, player_id)
    if player is None:
        raise HTTPException(404, "Nie ma takiego zawodnika.")
    return player


def _player_context(
    conn: sqlite3.Connection,
    player: dict,
    logos_: ClubLogos,
    photos_: PlayerPhotos,
    edit_season_id: int | None = None,
) -> dict:
    seasons = repo.player_seasons(conn, player["id"])
    transfers = repo.player_transfers(conn, player["id"])
    leagues = {lg["id"]: lg for lg in cat.list_leagues(conn)}
    clubs = {c["id"]: c for c in cat.list_clubs(conn)}
    league_index = LeagueIndex(cat.all_club_leagues(conn))
    club_index = CareerClubIndex(cat.all_career_clubs(conn))
    for s in seasons:
        s["position"] = s["position"] or player["start_position"]
        s["club_id"] = club_index.club_of(player["career_id"], s["season"])
        s["club"] = clubs.get(s["club_id"])
        s["league"] = leagues.get(league_index.league_of(s["club_id"], s["season"]))
    model = build_model(conn)
    for s, estimate in zip(
        seasons, player_potentials(player, seasons, model), strict=True
    ):
        s["estimate"] = estimate
        s["pot"] = estimate["pot"] if estimate else None
        if s.get("potential") is not None:
            s["pot"] = s["potential"]  # POT z gry ma pierwszeństwo przed szacunkiem

    edit_season = next((s for s in seasons if s["id"] == edit_season_id), None)
    if edit_season is None and seasons:
        edit_season = seasons[-1]

    totals = {
        "matches": sum(s["matches"] or 0 for s in seasons),
        "goals": sum(s["goals"] or 0 for s in seasons),
        "assists": sum(s["assists"] or 0 for s in seasons),
        "max_ovr": max(
            (s["ovr"] for s in seasons if s["ovr"] is not None), default=None
        ),
    }
    results = cat.list_results(conn, "t.career_id = ?", (player["career_id"],))
    trophies = trophies_by_player(seasons, results).get(player["id"], [])
    stats = repo.season_stats(conn, [s["id"] for s in seasons])
    for s in seasons:
        s["trophies"] = [t for t in trophies if t["season"] == s["season"]]
        s["stats"] = stats.get(s["id"], [])
    edit_competitions = []
    if edit_season:
        edit_competitions = cstats.season_competitions(
            [r for r in results if r["season"] == edit_season["season"]],
            edit_season["stats"],
        )
    return {
        "player": player,
        "seasons": seasons,
        "career_breakdown": cstats.career_breakdown(stats),
        "edit_competitions": edit_competitions,
        "edit_breakdown": cstats.current_values(edit_season["stats"])
        if edit_season
        else {},
        "field_name": cstats.field_name,
        "trophies": trophies,
        "cabinet": cabinet(trophies),
        "totals": totals,
        "is_goalkeeper": player["position"] == "GK",
        "goals_label": svc.goals_label(player["position"]),
        "status_text": svc.status_text(player),
        "season_positions": svc.season_position_options(player["position"]),
        "suggestion": svc.suggest_next_season(seasons, player["position"]),
        "transfers": transfers,
        "rows": season_timeline(
            seasons,
            away_rows(
                transfers,
                lambda label: club_index.club_of(player["career_id"], label),
            ),
        ),
        "transfer_kinds": TRANSFER_KINDS,
        "career": cat.get_career(conn, player["career_id"]),
        "edit_season": edit_season,
        "model": model_summary(model),
        "ovr_chart": ovr_chart(seasons),
        "value_chart": value_chart(seasons),
        "logo_url": logos_.url,
        "photo_url": photos_.url(player["id"]),
        "squad_statuses": svc.SQUAD_STATUSES,
    } | _form_options(conn)


@router.get("/players/{player_id}", response_class=HTMLResponse)
def player_page(
    request: Request,
    player_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
    season: int | None = None,
):
    player = _player_or_404(conn, player_id)
    context = _player_context(conn, player, logos_, photos_, season)
    return render(request, "player.html", context)


def _player_errors(request, conn, player, logos_, photos_, **extra):
    context = _player_context(
        conn, player, logos_, photos_, extra.pop("season_id", None)
    )
    return render(request, "player.html", context | extra, status_code=422)


@router.post("/players/{player_id}", response_class=HTMLResponse)
async def update_player(
    request: Request,
    player_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
):
    player = _player_or_404(conn, player_id)
    form = await form_data(request)
    choices = _choices(conn)
    data, errors = svc.parse_player_form(form, choices)
    status, status_errors = svc.parse_status_form(form, choices.clubs)
    errors += status_errors
    if errors:
        return _player_errors(
            request, conn, player, logos_, photos_, edit_errors=errors, edit_form=form
        )
    repo.update_player(conn, player_id, data)
    repo.set_player_status(conn, player_id, *status)
    message = f"Zapisano zmiany: {data.display_name or data.name}"
    new_status, left_to, left_season = status
    if new_status == "left" and player["squad_status"] != "left" and left_to:
        season = left_season or next_season(player["last_season"] or "")
        if season:
            from_club = career_club_at(
                conn, data.career_id, player["last_season"] or season
            )
            if record_departure(conn, player_id, season, from_club, left_to):
                message += " (dopisano transfer)"
    return redirect(f"/players/{player_id}", message)


@router.post("/players/{player_id}/delete", response_class=HTMLResponse)
async def delete_player(
    request: Request,
    player_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
):
    player = _player_or_404(conn, player_id)
    form = await form_data(request)
    if not form.get("confirm"):
        return _player_errors(
            request,
            conn,
            player,
            logos_,
            photos_,
            delete_errors=["Zaznacz potwierdzenie, aby usunąć zawodnika."],
        )
    repo.delete_player(conn, player_id)
    photos_.delete(player_id)
    return redirect("/players", f"Usunięto zawodnika: {player['shown_name']}")


@router.post("/players/{player_id}/favorite", response_class=HTMLResponse)
async def toggle_favorite(request: Request, player_id: int, conn: Conn):
    player = _player_or_404(conn, player_id)
    repo.set_favorite(conn, player_id, not player["is_favorite"])
    player["is_favorite"] = not player["is_favorite"]
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request, "partials/favorite.html", {"player": player}
        )
    return redirect(f"/players/{player_id}")


# ---------- sezony ----------


@router.post("/players/{player_id}/seasons", response_class=HTMLResponse)
async def add_season(
    request: Request,
    player_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
):
    player = _player_or_404(conn, player_id)
    form = await form_data(request)
    data, errors = svc.parse_season_form(
        form, svc.season_position_options(player["position"])
    )
    if not errors:
        try:
            repo.add_season(conn, player_id, data)
        except repo.DuplicateSeasonError:
            errors = [f"Ten zawodnik ma już zapisany sezon {data.season}."]
    if errors:
        return _player_errors(
            request,
            conn,
            player,
            logos_,
            photos_,
            season_errors=errors,
            season_form=form,
        )
    return redirect(f"/players/{player_id}", f"Dodano sezon: {data.season}")


def _season_or_404(conn, player_id: int, season_id: int) -> dict:
    season = repo.get_season(conn, season_id)
    if season is None or season["player_id"] != player_id:
        raise HTTPException(404, "Nie ma takiego sezonu.")
    return season


@router.post("/players/{player_id}/seasons/{season_id}", response_class=HTMLResponse)
async def update_season(
    request: Request,
    player_id: int,
    season_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
):
    player = _player_or_404(conn, player_id)
    current = _season_or_404(conn, player_id, season_id)
    form = await form_data(request)
    allowed = svc.season_position_options(player["position"])
    current_position = current["position"] or player["start_position"]
    if current_position not in allowed:
        allowed = [current_position, *allowed]
    data, errors = svc.parse_season_form(form, allowed)
    results = cat.list_results(
        conn,
        "t.career_id = ? AND t.season = ?",
        (player["career_id"], current["season"]),
    )
    saved = repo.season_stats(conn, [season_id]).get(season_id, [])
    competitions = cstats.season_competitions(results, saved)
    breakdown = None
    if cstats.has_breakdown_fields(form, "edit", competitions):
        breakdown, breakdown_errors = cstats.parse_breakdown(form, "edit", competitions)
        errors += breakdown_errors
    if not errors:
        try:
            repo.update_season(conn, season_id, data)
        except repo.DuplicateSeasonError:
            errors = [f"Ten zawodnik ma już zapisany sezon {data.season}."]
    if not errors and breakdown is not None:
        # rozbicie na rozgrywki ma pierwszeństwo: sumy sezonu liczą się z niego
        repo.set_season_stats(conn, season_id, breakdown)
    if errors:
        return _player_errors(
            request,
            conn,
            player,
            logos_,
            photos_,
            season_id=season_id,
            edit_season_errors=errors,
            edit_season_form=form,
        )
    return redirect(
        f"/players/{player_id}?season={season_id}",
        f"Zapisano zmiany w sezonie {data.season}",
    )


@router.post(
    "/players/{player_id}/seasons/{season_id}/delete", response_class=HTMLResponse
)
async def delete_season(
    request: Request,
    player_id: int,
    season_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
):
    player = _player_or_404(conn, player_id)
    season = _season_or_404(conn, player_id, season_id)
    form = await form_data(request)
    if not form.get("confirm"):
        return _player_errors(
            request,
            conn,
            player,
            logos_,
            photos_,
            season_id=season_id,
            edit_season_errors=["Zaznacz potwierdzenie, aby usunąć sezon."],
        )
    repo.delete_season(conn, season_id)
    return redirect(f"/players/{player_id}", f"Usunięto sezon {season['season']}")


# ---------- transfery ----------


@router.post("/players/{player_id}/transfers", response_class=HTMLResponse)
async def add_transfer(
    request: Request, player_id: int, conn: Conn, logos_: Logos, photos_: Photos
):
    player = _player_or_404(conn, player_id)
    form = await form_data(request)
    data, errors = parse_transfer_form(form, _choices(conn).clubs)
    if errors:
        return _player_errors(
            request,
            conn,
            player,
            logos_,
            photos_,
            transfer_errors=errors,
            transfer_form=form,
        )
    repo.add_transfer(conn, player_id, data)
    message = f"Zapisano: {TRANSFER_KINDS[data.kind].lower()} ({data.season})"
    change = apply_transfer(conn, player, data)
    if change:
        message += f", {change}"
    return redirect(f"/players/{player_id}#transfers", message)


@router.post("/players/{player_id}/transfers/{transfer_id}/delete")
def delete_transfer(player_id: int, transfer_id: int, conn: Conn):
    _player_or_404(conn, player_id)
    repo.delete_transfer(conn, player_id, transfer_id)
    return redirect(f"/players/{player_id}#transfers", "Usunięto transfer.")


# ---------- zdjęcie ----------


@router.post("/players/{player_id}/photo", response_class=HTMLResponse)
async def save_photo(
    request: Request,
    player_id: int,
    conn: Conn,
    logos_: Logos,
    photos_: Photos,
    photo: UploadFile | None = None,
):
    player = _player_or_404(conn, player_id)
    try:
        data = await photo.read() if photo else b""
        photos_.save(player_id, data, photo.filename if photo else "")
    except ValueError as error:
        return _player_errors(
            request, conn, player, logos_, photos_, photo_errors=[str(error)]
        )
    return redirect(
        f"/players/{player_id}", f"Zapisano zdjęcie: {player['shown_name']}"
    )


@router.post("/players/{player_id}/photo/delete", response_class=HTMLResponse)
def delete_photo(
    player_id: int,
    conn: Conn,
    photos_: Photos,
):
    player = _player_or_404(conn, player_id)
    removed = photos_.delete(player_id)
    message = "Usunięto zdjęcie" if removed else "Ten zawodnik nie miał zdjęcia"
    return redirect(f"/players/{player_id}", f"{message}: {player['shown_name']}")

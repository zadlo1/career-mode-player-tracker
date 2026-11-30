"""Loga klubów."""

import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from starlette.datastructures import UploadFile

from careertracker.db import repository as repo
from careertracker.services.images import ClubLogos
from careertracker.web.deps import Conn, Logos
from careertracker.web.templating import redirect, render

router = APIRouter(prefix="/clubs")


def _context(conn: sqlite3.Connection, logos_: ClubLogos) -> dict:
    return {"clubs": [(c, logos_.url(c)) for c in repo.all_clubs(conn)]}


@router.get("", response_class=HTMLResponse)
def clubs_page(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    return render(request, "clubs.html", _context(conn, logos_))


@router.post("/logo", response_class=HTMLResponse)
async def save_logo(
    request: Request,
    conn: Conn,
    logos_: Logos,
):
    form = await request.form()
    club = str(form.get("club") or "").strip()
    logo = form.get("logo")
    known = repo.all_clubs(conn)
    try:
        if club not in known:
            raise ValueError("Wybierz klub z listy.")
        if not isinstance(logo, UploadFile):
            raise ValueError("Wybierz plik z logo.")
        logos_.save(club, await logo.read(), logo.filename or "")
    except ValueError as error:
        context = _context(conn, logos_) | {"errors": [str(error)], "selected": club}
        return render(request, "clubs.html", context, status_code=422)
    return redirect("/clubs", f"Zapisano logo: {club}")


@router.post("/logo/delete", response_class=HTMLResponse)
async def delete_logo(request: Request, logos_: Logos):
    form = await request.form()
    club = str(form.get("club") or "").strip()
    if club and logos_.delete(club):
        return redirect("/clubs", f"Usunięto logo: {club}")
    return redirect("/clubs", "Ten klub nie ma zapisanego logo.")

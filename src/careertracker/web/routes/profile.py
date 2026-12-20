"""Przełączanie profilu (aktywnej kariery) z paska u góry."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from careertracker.db import catalog as cat
from careertracker.web.deps import Conn, form_data
from careertracker.web.profile import ALL_CAREERS, PROFILE_COOKIE

router = APIRouter()

# Strony, na których parametr career w adresie zasłoniłby nowy profil.
_FILTERED = ("/players", "/rankings", "/season-update")


@router.post("/profile")
async def switch_profile(request: Request, conn: Conn):
    form = await form_data(request)
    value = str(form.get("career") or "")
    careers = {str(c["id"]) for c in cat.list_careers(conn)}
    if value != ALL_CAREERS and value not in careers:
        value = ALL_CAREERS if not careers else sorted(careers)[0]
    target = str(form.get("next") or "/")
    if not target.startswith("/") or target.startswith("//"):
        target = "/"
    path = target.split("?", 1)[0]
    if path == "/" or path in _FILTERED:
        target = path  # bez starych filtrów, żeby było widać nowy profil
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        PROFILE_COOKIE, value, max_age=365 * 24 * 3600, httponly=True, samesite="lax"
    )
    return response

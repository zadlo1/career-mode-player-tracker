"""Szablony Jinja: filtry do wyświetlania, komunikaty po zapisie (flash)."""

from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from careertracker import __version__
from careertracker.domain.competitions import (
    competition_label,
    describe_result,
    result_trophy,
    split_names,
)
from careertracker.domain.countries import CODES, COUNTRIES, country_name
from careertracker.domain.money import format_money, format_plain_money
from careertracker.domain.positions import POSITIONS, position_color
from careertracker.domain.ratings import rating_color
from careertracker.domain.stats import format_rate, per_match

WEB_DIR = Path(__file__).parent
FLAGS_DIR = WEB_DIR / "static" / "flags"
FLASH_COOKIE = "flash"

templates = Jinja2Templates(directory=WEB_DIR / "templates")


STATIC_DIR = WEB_DIR / "static"


def asset_url(path: str) -> str:
    """Adres pliku statycznego z wersją (czas zmiany), żeby po aktualizacji aplikacji
    przeglądarka nie używała starego CSS/JS z pamięci podręcznej."""
    file = STATIC_DIR / path
    version = file.stat().st_mtime_ns if file.exists() else 0
    return f"/static/{path}?v={version}"


@pass_context
def profile_switcher(context) -> dict | None:
    """Kariery do przełącznika w pasku i aktualny wybór (None bez karier)."""
    from careertracker.db import catalog as cat
    from careertracker.services.catalog import career_label
    from careertracker.web.profile import ALL_CAREERS, profile

    request = context.get("request")
    if request is None:
        return None
    with request.app.state.db.connect() as conn:
        careers = cat.list_careers(conn)
    if not careers:
        return None
    current = profile(request)
    ids = {str(c["id"]) for c in careers}
    if current != ALL_CAREERS and current not in ids:
        current = str(careers[0]["id"])  # domyślnie najnowsza kariera
    return {
        "options": [(str(c["id"]), career_label(c)) for c in careers],
        "current": current,
        "all": ALL_CAREERS,
        "next": request.url.path
        + (f"?{request.url.query}" if request.url.query else ""),
    }


@pass_context
def competition_logo_url(context, competition_id) -> str | None:
    """Adres logo rozgrywek (z katalogu danych bieżącej aplikacji) albo None."""
    request = context.get("request")
    if request is None or competition_id is None:
        return None
    return request.app.state.competition_logos.url(competition_id)


def flag_url(code) -> str | None:
    if not code or code not in COUNTRIES:
        return None
    name = f"{code.lower()}.svg"
    return f"/static/flags/{name}" if (FLAGS_DIR / name).exists() else None


def _zip_self(items) -> list[tuple]:
    return [(item, item) for item in items]


def _options(items, value_key: str, label_key: str) -> list[tuple]:
    return [(item[value_key], item[label_key]) for item in items]


def _percent(value) -> str:
    return f"{value * 100:.0f}%"


env = templates.env
env.filters.update(
    money=format_money,
    plain_money=format_plain_money,
    rate=format_rate,
    rating_color=rating_color,
    position_color=position_color,
    country_name=country_name,
    flag_url=flag_url,
    percent=_percent,
    zip_self=_zip_self,
    position_order=lambda p: POSITIONS.index(p) if p in POSITIONS else len(POSITIONS),
    options=_options,
)
env.globals.update(
    asset_url=asset_url,
    competition_logo_url=competition_logo_url,
    profile_switcher=profile_switcher,
    result_trophy=result_trophy,
    describe_result=describe_result,
    competition_label=competition_label,
    split_names=split_names,
    version=__version__,
    POSITIONS=POSITIONS,
    COUNTRY_CODES=CODES,
    per_match=per_match,
)


def render(request: Request, name: str, context: dict | None = None, status_code=200):
    """Renderuje szablon i dokleja jednorazowy komunikat z poprzedniego zapisu."""
    context = dict(context or {})
    flash = request.cookies.get(FLASH_COOKIE)
    context.setdefault("flash", unquote(flash) if flash else None)
    response = templates.TemplateResponse(
        request, name, context, status_code=status_code
    )
    if flash:
        response.delete_cookie(FLASH_COOKIE)
    return response


def redirect(url: str, message: str | None = None) -> RedirectResponse:
    """Przekierowanie po zapisie (POST -> GET) z komunikatem na następnej stronie."""
    response = RedirectResponse(url, status_code=303)
    if message:
        response.set_cookie(FLASH_COOKIE, quote(message), max_age=60, httponly=True)
    return response

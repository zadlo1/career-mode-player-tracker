"""Profil: wybrana kariera (albo "wszystkie kariery") zapamiętana w ciasteczku.

Profil ustawia domyślną karierę na stronach z listami (zawodnicy, rankingi,
aktualizacja sezonu, pulpit). Parametr ``career`` w adresie ma pierwszeństwo,
także pusty (wtedy oznacza "wszystkie").
"""

from fastapi import Request

PROFILE_COOKIE = "career_profile"
ALL_CAREERS = "all"


def profile(request: Request) -> str | None:
    """Wartość profilu: id kariery jako tekst, "all" albo None (brak wyboru)."""
    value = request.cookies.get(PROFILE_COOKIE, "")
    if value == ALL_CAREERS or value.isdigit():
        return value
    return None


def is_all_careers(request: Request) -> bool:
    return profile(request) == ALL_CAREERS


def profile_career_id(request: Request) -> int | None:
    value = profile(request)
    return int(value) if value and value.isdigit() else None


def career_filter(request: Request, key: str = "career") -> int | None:
    """Kariera do filtrowania: z adresu, a gdy go nie ma, z profilu."""
    if key in request.query_params:
        raw = request.query_params[key]
        return int(raw) if raw.isdigit() else None
    return profile_career_id(request)

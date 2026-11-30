"""Formaty sezonów: przełom lat (2026/27) albo pojedynczy rok (2026)."""

import re

TWO_YEAR = re.compile(r"^(\d{4})/(\d{2})$")
ONE_YEAR = re.compile(r"^(\d{4})$")


def is_valid_season(text: str) -> bool:
    text = text.strip()
    match = TWO_YEAR.match(text)
    if match:
        return int(match.group(2)) == (int(match.group(1)) + 1) % 100
    return bool(ONE_YEAR.match(text))


def next_season(text: str | None) -> str:
    """Kolejny sezon w tym samym formacie albo pusty napis, gdy wejście jest błędne."""
    text = (text or "").strip()
    match = TWO_YEAR.match(text)
    if match and is_valid_season(text):
        start = int(match.group(1)) + 1
        return f"{start}/{(start + 1) % 100:02d}"
    if ONE_YEAR.match(text):
        return str(int(text) + 1)
    return ""


def season_key(text: str) -> tuple[int, int]:
    """Klucz sortowania: rok początku; przy tym samym roku najpierw format 2026."""
    text = (text or "").strip()
    year = int(text[:4]) if text[:4].isdigit() else 0
    return year, int(bool(TWO_YEAR.match(text)))

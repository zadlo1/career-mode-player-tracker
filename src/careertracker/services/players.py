"""Lista zawodników (filtry, sortowanie) i sprawdzanie formularzy zawodnika i sezonu."""

from dataclasses import dataclass

from careertracker.db.repository import PlayerData, SeasonData
from careertracker.domain.countries import COUNTRIES
from careertracker.domain.money import format_plain_money, parse_money
from careertracker.domain.positions import POSITIONS
from careertracker.domain.seasons import is_valid_season, next_season

SORT_OPTIONS = {
    "max_ovr": "Max OVR",
    "shown_name": "Zawodnik",
    "peak_age": "Wiek peaku",
    "max_value": "Max wartość",
    "matches": "Mecze",
    "goals": "Gole / czyste konta",
    "assists": "Asysty",
}
TYPE_OPTIONS = {
    "": "Wszyscy",
    "real": "Prawdziwi",
    "generated": "Wygenerowani przez grę",
}
STATUS_OPTIONS = {
    "": "Wszyscy",
    "active": "Obecna kadra",
    "left": "Odeszli",
    "retired": "Zakończyli karierę",
}
SQUAD_STATUSES = {"": "W kadrze", "left": "Odszedł", "retired": "Zakończył karierę"}

SEASON_ERROR = "Sezon wpisz jako 2026/27 (przełom lat) albo 2026 (jeden rok)."
MONEY_ERROR = "Wartość wpisz samymi cyframi, np. 3.000.000 lub 4000000."


@dataclass
class PlayerFilters:
    search: str = ""
    game: int | None = None
    club: str = ""
    favorites: bool = False
    type: str = ""
    status: str = ""
    sort: str = "max_ovr"
    desc: bool = True


def filter_players(players: list[dict], f: PlayerFilters) -> list[dict]:
    query = f.search.strip().lower()
    result = []
    for p in players:
        if (
            query
            and query not in p["shown_name"].lower()
            and query not in p["name"].lower()
        ):
            continue
        if f.game is not None and p["game"] != f.game:
            continue
        if f.club and p["managed_club"] != f.club:
            continue
        if f.favorites and not p["is_favorite"]:
            continue
        if f.type == "real" and p["is_generated"]:
            continue
        if f.type == "generated" and not p["is_generated"]:
            continue
        if f.status == "active" and p["squad_status"]:
            continue
        if f.status in ("left", "retired") and p["squad_status"] != f.status:
            continue
        result.append(p)
    return sort_players(result, f.sort, f.desc)


def sort_players(players: list[dict], key: str, desc: bool) -> list[dict]:
    """Sortuje po kolumnie; zawodnicy bez wartości zawsze lądują na końcu."""
    key = key if key in SORT_OPTIONS else "max_ovr"

    def value(p):
        v = p.get(key)
        return v.lower() if isinstance(v, str) else v

    present = [p for p in players if p.get(key) is not None]
    missing = [p for p in players if p.get(key) is None]
    present.sort(key=lambda p: p["shown_name"].lower())
    present.sort(key=value, reverse=desc)
    return present + missing


def status_text(player: dict) -> str:
    """Opis odejścia zawodnika albo pusty napis, gdy jest w kadrze."""
    status = player.get("squad_status")
    season = (player.get("left_season") or "").strip()
    if status == "retired":
        return "zakończył karierę" + (f" ({season})" if season else "")
    if status == "left":
        text = "odszedł"
        destination = (player.get("left_to") or "").strip()
        if destination:
            text += f" do {destination}"
        return text + (f" ({season})" if season else "")
    return ""


def goals_label(position) -> str:
    return "Czyste konta" if position == "GK" else "Gole"


def season_position_options(player_position: str) -> list[str]:
    """Bramkarz zostaje bramkarzem, a zawodnik z pola gra na pozycjach z pola."""
    if player_position == "GK":
        return ["GK"]
    return [p for p in POSITIONS if p != "GK"]


def suggest_next_season(seasons: list[dict], default_position: str) -> dict:
    """Propozycja kolejnego sezonu na podstawie ostatniego (wiek +1)."""
    if not seasons:
        return {
            "season": "",
            "position": default_position,
            "age": 18,
            "ovr": 60,
            "value": "",
        }
    last = seasons[-1]
    return {
        "season": next_season(last["season"]),
        "position": last["position"] or default_position,
        "age": min(last["age"] + 1, 50) if last["age"] is not None else 18,
        "ovr": last["ovr"] if last["ovr"] is not None else 60,
        "value": format_plain_money(last["value_eur"]),
    }


# ---------- formularze ----------


def _text(form: dict, key: str) -> str:
    return str(form.get(key) or "").strip()


def _int(form: dict, key: str, label: str, low: int, high: int, errors: list):
    text = _text(form, key)
    if not text:
        errors.append(f"{label}: pole jest wymagane.")
        return None
    try:
        value = int(text)
    except ValueError:
        errors.append(f"{label}: wpisz liczbę całkowitą.")
        return None
    if not low <= value <= high:
        errors.append(f"{label}: wartość musi być z zakresu {low}-{high}.")
        return None
    return value


def parse_player_form(form: dict) -> tuple[PlayerData | None, list[str]]:
    errors = []
    name = _text(form, "name")
    game = _text(form, "game")
    club = _text(form, "managed_club")
    position = _text(form, "position").upper()
    nationality = _text(form, "nationality").upper()
    if not name or not game or not club:
        errors.append("Imię i nazwisko, numer gry oraz klub są wymagane.")
    elif not game.isdigit():
        errors.append("Numer gry - wpisz samą liczbę, np. 26.")
    if position not in POSITIONS:
        errors.append("Wybierz pozycję z listy.")
    if nationality and nationality not in COUNTRIES:
        errors.append("Wybierz narodowość z listy.")
    if errors:
        return None, errors
    return (
        PlayerData(
            name=name,
            display_name=_text(form, "display_name") or None,
            position=position,
            nationality=nationality or None,
            game=int(game),
            managed_club=club,
            original_club=_text(form, "original_club") or None,
            is_generated=bool(form.get("is_generated")),
        ),
        [],
    )


def parse_status_form(form: dict) -> tuple[tuple | None, list[str]]:
    """Zwraca (status, dokąd, sezon odejścia) z formularza edycji zawodnika."""
    status = _text(form, "squad_status")
    if status not in SQUAD_STATUSES:
        return None, ["Nieznany status w klubie."]
    if not status:
        return (None, None, None), []
    left_season = _text(form, "left_season")
    if left_season and not is_valid_season(left_season):
        return None, [SEASON_ERROR.replace("Sezon", "Sezon odejścia", 1)]
    left_to = _text(form, "left_to") if status == "left" else ""
    return (status, left_to or None, left_season or None), []


def parse_season_form(
    form: dict, allowed_positions: list[str]
) -> tuple[SeasonData | None, list[str]]:
    errors = []
    season = _text(form, "season")
    if not is_valid_season(season):
        errors.append(SEASON_ERROR)
    position = _text(form, "position").upper()
    if position not in allowed_positions:
        errors.append("Wybierz pozycję z listy.")
    age = _int(form, "age", "Wiek", 14, 50, errors)
    ovr = _int(form, "ovr", "OVR", 0, 99, errors)
    stats = [
        _int({k: form.get(k) or "0"}, k, label, 0, 999, errors)
        for k, label in (("matches", "Mecze"), ("goals", "Gole"), ("assists", "Asysty"))
    ]
    try:
        value = parse_money(form.get("value_eur"))
    except ValueError:
        errors.append(MONEY_ERROR)
        value = None
    if errors:
        return None, errors
    return SeasonData(season, position, age, ovr, value, *stats), []

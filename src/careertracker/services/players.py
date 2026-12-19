"""Lista zawodników (filtry, sortowanie) i sprawdzanie formularzy zawodnika i sezonu."""

from dataclasses import dataclass

from careertracker.db.repository import PlayerData, SeasonData
from careertracker.domain.money import format_plain_money, parse_money
from careertracker.domain.positions import POSITIONS
from careertracker.domain.seasons import is_valid_season, next_season
from careertracker.services.catalog import optional_id, required_id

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
    career_id: int | None = None
    nationality_id: int | None = None
    origin_club_id: int | None = None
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
        if f.career_id is not None and p["career_id"] != f.career_id:
            continue
        if f.nationality_id is not None and p["nationality_id"] != f.nationality_id:
            continue
        if f.origin_club_id is not None and p["origin_club_id"] != f.origin_club_id:
            continue
        if f.favorites and not p["is_favorite"]:
            continue
        if f.type == "real" and p["is_generated"]:
            continue
        if f.type == "generated" and not p["is_generated"]:
            continue
        if f.type == "academy" and not p["is_academy"]:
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
        destination = (player.get("left_to_club") or "").strip()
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
            "potential": None,
            "value": "",
        }
    last = seasons[-1]
    return {
        "season": next_season(last["season"]),
        "position": last["position"] or default_position,
        "age": min(last["age"] + 1, 50) if last["age"] is not None else 18,
        "ovr": last["ovr"] if last["ovr"] is not None else 60,
        "potential": last.get("potential"),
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


@dataclass
class Choices:
    """Dozwolone id z list wyboru (państwa, kluby, kariery)."""

    countries: set
    clubs: set
    careers: set = None


def parse_player_form(
    form: dict, choices: Choices
) -> tuple[PlayerData | None, list[str]]:
    errors = []
    name = _text(form, "name")
    position = _text(form, "position").upper()
    if not name:
        errors.append("Imię i nazwisko jest wymagane.")
    career_id = required_id(form, "career_id", choices.careers, "Kariera", errors)
    if position not in POSITIONS:
        errors.append("Wybierz pozycję z listy.")
    nationality = optional_id(
        form, "nationality_id", choices.countries, "Narodowość", errors
    )
    origin = optional_id(
        form, "origin_club_id", choices.clubs, "Klub początkowy", errors
    )
    if errors:
        return None, errors
    return (
        PlayerData(
            career_id=career_id,
            name=name,
            display_name=_text(form, "display_name") or None,
            position=position,
            nationality_id=nationality,
            origin_club_id=origin,
            is_generated=bool(form.get("is_generated")),
            is_academy=bool(form.get("is_academy")),
        ),
        [],
    )


def parse_status_form(form: dict, clubs: set) -> tuple[tuple | None, list[str]]:
    """Zwraca (status, id klubu docelowego, sezon odejścia) z formularza zawodnika."""
    status = _text(form, "squad_status")
    if status not in SQUAD_STATUSES:
        return None, ["Nieznany status w klubie."]
    if not status:
        return (None, None, None), []
    left_season = _text(form, "left_season")
    if left_season and not is_valid_season(left_season):
        return None, [SEASON_ERROR.replace("Sezon", "Sezon odejścia", 1)]
    errors = []
    left_to = optional_id(form, "left_to_club_id", clubs, "Klub docelowy", errors)
    if errors:
        return None, errors
    return (status, left_to if status == "left" else None, left_season or None), []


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
    potential = parse_potential(_text(form, "potential"), ovr, errors)
    try:
        value = parse_money(form.get("value_eur"))
    except ValueError:
        errors.append(MONEY_ERROR)
        value = None
    if errors:
        return None, errors
    return SeasonData(season, position, age, ovr, value, *stats, potential), []


def parse_potential(text: str, ovr: int | None, errors: list, prefix: str = ""):
    """POT z gry (opcjonalny): liczba 1-99, nie mniejsza niż OVR."""
    if not text:
        return None
    if not text.isdigit() or not 1 <= int(text) <= 99:
        errors.append(f"{prefix}POT: liczba od 1 do 99 (albo puste pole).")
        return None
    if ovr is not None and int(text) < ovr:
        errors.append(f"{prefix}POT nie może być niższy niż OVR.")
        return None
    return int(text)

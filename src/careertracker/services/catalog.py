"""Sprawdzanie formularzy: państwa, rozgrywki, kluby, kariery, wyniki zespołu."""

from careertracker.db.catalog import CareerData, ClubData, CompetitionData, ResultData
from careertracker.db.repository import TransferData
from careertracker.domain import competitions as comp
from careertracker.domain.countries import PL_SORT
from careertracker.domain.money import parse_money
from careertracker.domain.seasons import is_valid_season

SEASON_ERROR = "Sezon wpisz jako 2026/27 (przełom lat) albo 2026 (jeden rok)."


def text(form: dict, key: str) -> str:
    return str(form.get(key) or "").strip()


def optional_id(form: dict, key: str, valid: set, label: str, errors: list):
    """Id z listy wyboru: None dla pustego pola, błąd dla nieznanego."""
    raw = text(form, key)
    if not raw:
        return None
    if not raw.isdigit() or int(raw) not in valid:
        errors.append(f"{label}: wybierz z listy.")
        return None
    return int(raw)


def required_id(form: dict, key: str, valid: set, label: str, errors: list):
    value = optional_id(form, key, valid, label, errors)
    if value is None and not text(form, key):
        errors.append(f"{label}: pole jest wymagane.")
    return value


def parse_country_form(form: dict) -> tuple[tuple | None, list[str]]:
    name = text(form, "name")
    code = text(form, "code").upper()
    errors = []
    if not name:
        errors.append("Nazwa państwa jest wymagana.")
    if code and not all(c.isalnum() or c == "-" for c in code):
        errors.append("Kod flagi to litery, np. PL albo GB-ENG.")
    return (None, errors) if errors else ((name, code or None), [])


def _number(form, key, label, low, high, errors, required=False):
    raw = text(form, key)
    if not raw:
        if required:
            errors.append(f"{label}: pole jest wymagane.")
        return None
    if not raw.isdigit() or not low <= int(raw) <= high:
        errors.append(f"{label}: liczba od {low} do {high}.")
        return None
    return int(raw)


def parse_competition_form(
    form: dict, countries: set
) -> tuple[CompetitionData | None, list]:
    errors = []
    name = text(form, "name")
    if not name:
        errors.append("Nazwa rozgrywek jest wymagana.")
    kind = text(form, "type")
    if kind not in comp.TYPES:
        errors.append("Wybierz rodzaj rozgrywek.")
    country_id = optional_id(form, "country_id", countries, "Państwo", errors)
    if kind in comp.NATIONAL_TYPES and country_id is None and not errors:
        errors.append("Liga i puchar krajowy muszą mieć państwo.")
    tier = _number(form, "tier", "Poziom ligi", 1, 20, errors)
    splits = comp.split_names(text(form, "split_names"))
    if kind == "league" and len(splits) == 1:
        errors.append(
            "Turnieje w sezonie: podaj co najmniej dwa (np. Apertura, Clausura)."
        )
    if len({name.lower() for name in splits}) != len(splits):
        errors.append("Turnieje w sezonie muszą mieć różne nazwy.")
    if errors:
        return None, errors
    is_league = kind == "league"
    return (
        CompetitionData(
            name,
            kind,
            None if kind == "continental" else country_id,
            tier if is_league else None,
            text(form, "region") or None,
            ", ".join(splits) if is_league and splits else None,
            is_league and bool(form.get("has_playoffs")),
        ),
        [],
    )


def parse_club_form(form: dict, countries: set) -> tuple[ClubData | None, list]:
    errors = []
    name = text(form, "name")
    if not name:
        errors.append("Nazwa klubu jest wymagana.")
    country_id = required_id(form, "country_id", countries, "Państwo", errors)
    if errors:
        return None, errors
    return ClubData(name, country_id, text(form, "short_name") or None), []


def parse_from_season_form(
    form: dict, valid: set, key: str, label: str
) -> tuple[tuple | None, list]:
    """(id wybranego rekordu, sezon od którego obowiązuje)."""
    errors = []
    chosen = required_id(form, key, valid, label, errors)
    season = text(form, "from_season")
    if not is_valid_season(season):
        errors.append(SEASON_ERROR)
    if errors:
        return None, errors
    return (chosen, season), []


def parse_club_league_form(form: dict, leagues: set) -> tuple[tuple | None, list]:
    """(id ligi, sezon od którego klub w niej gra)."""
    return parse_from_season_form(form, leagues, "league_id", "Liga")


def parse_career_form(form: dict, countries: set) -> tuple[CareerData | None, list]:
    errors = []
    game = text(form, "game")
    if not game.isdigit():
        errors.append("Numer gry - wpisz samą liczbę, np. 26.")
    manager = text(form, "manager_name")
    if not manager:
        errors.append("Nazwa menedżera jest wymagana.")
    nationality = optional_id(
        form, "manager_nationality_id", countries, "Narodowość menedżera", errors
    )
    if errors:
        return None, errors
    return CareerData(int(game), manager, nationality, text(form, "name") or None), []


def parse_result_form(
    form: dict, competitions: dict, club_id: int | None
) -> tuple[ResultData | None, list]:
    """Wynik zespołu: liga ma miejsce w tabeli, pozostałe rozgrywki osiągnięty etap."""
    errors = []
    season = text(form, "season")
    if not is_valid_season(season):
        errors.append(SEASON_ERROR)
    competition_id = required_id(
        form, "competition_id", set(competitions), "Rozgrywki", errors
    )
    if club_id is None and not errors:
        errors.append(
            f"W sezonie {season} kariera nie ma klubu. Dodaj klub menedżera "
            "od tego sezonu (albo wcześniejszego)."
        )
    position = stage = None
    phase = ""
    if competition_id is not None:
        competition = competitions[competition_id]
        phases = comp.split_names(competition.get("split_names"))
        if phases:
            phase = text(form, "phase")
            if phase not in phases:
                errors.append(f"Wybierz turniej: {', '.join(phases)}.")
        if competition["type"] == "league":
            position = _number(
                form, "league_position", "Miejsce w tabeli", 1, 40, errors, True
            )
            if competition.get("has_playoffs"):
                # etap fazy play-off; puste = zespół nie awansował do play-off
                stage = text(form, "stage") or None
                if stage is not None and stage not in comp.STAGES:
                    errors.append("Wybierz etap fazy play-off z listy.")
        else:
            stage = text(form, "stage")
            if stage not in comp.STAGES:
                errors.append("Wybierz osiągnięty etap rozgrywek.")
    numbers = [
        _number(form, key, label, 0, 200, errors)
        for key, label in (
            ("wins", "Zwycięstwa"),
            ("draws", "Remisy"),
            ("losses", "Porażki"),
            ("goals_for", "Bramki zdobyte"),
            ("goals_against", "Bramki stracone"),
        )
    ]
    if errors:
        return None, errors
    return (
        ResultData(season, club_id, competition_id, position, stage, *numbers, phase),
        [],
    )


TRANSFER_KINDS = {
    "transfer": "Transfer",
    "free": "Wolny transfer",
    "loan": "Wypożyczenie",
    "loan_return": "Powrót z wypożyczenia",
}


def parse_transfer_form(form: dict, clubs: set) -> tuple[TransferData | None, list]:
    errors = []
    season = text(form, "season")
    if not is_valid_season(season):
        errors.append(SEASON_ERROR)
    kind = text(form, "kind")
    if kind not in TRANSFER_KINDS:
        errors.append("Wybierz rodzaj transferu.")
    from_club = optional_id(form, "from_club_id", clubs, "Z klubu", errors)
    to_club = optional_id(form, "to_club_id", clubs, "Do klubu", errors)
    if from_club is None and to_club is None and not errors:
        errors.append("Podaj przynajmniej jeden klub (skąd albo dokąd).")
    if from_club is not None and from_club == to_club:
        errors.append("Klub źródłowy i docelowy muszą być różne.")
    try:
        fee = parse_money(form.get("fee_eur"))
    except ValueError:
        errors.append("Kwotę wpisz samymi cyframi, np. 3.000.000.")
        fee = None
    if errors:
        return None, errors
    return TransferData(season, kind, from_club, to_club, fee), []


def career_label(career: dict) -> str:
    """Np. "FC 26 · Jan Trener (Lech Poznań)"."""
    label = f"FC {career['game']} · {career['manager_name']}"
    if career.get("name"):
        label += f" · {career['name']}"
    if career.get("club_name"):
        label += f" ({career['club_name']})"
    return label


def sort_countries(countries: list[dict]) -> list[dict]:
    """Alfabetycznie po polsku (Ł po L, Ś po S itd.)."""
    return sorted(countries, key=lambda c: c["name"].lower().translate(PL_SORT))

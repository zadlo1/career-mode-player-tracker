"""Aktualizacja sezonu całej kadry: początek (nowy sezon) i koniec (statystyki)."""

from collections.abc import Callable
from dataclasses import dataclass

from careertracker.domain.money import format_plain_money, parse_money
from careertracker.domain.positions import POSITIONS, position_sort_key
from careertracker.domain.seasons import is_valid_season, next_season
from careertracker.services.players import parse_potential

# Od tej części gry potencjał jest widoczny w grze, więc wpisuje się go ręcznie.
VISIBLE_POTENTIAL_GAME = 27

STATUS_ACTIVE = "active"
STATUS_LEFT = "left"
STATUS_RETIRED = "retired"
STATUS_LOAN = "loan"
STATUS_SKIP = "skip"
STATUSES = {
    STATUS_ACTIVE: "W kadrze",
    STATUS_LOAN: "Wypożyczony",
    STATUS_LEFT: "Odszedł",
    STATUS_RETIRED: "Emerytura",
    STATUS_SKIP: "Pomiń",
}


@dataclass
class StartRow:
    player_id: int
    name: str
    status: str
    position: str
    age: int | None
    ovr: int | None
    value: str
    note: str
    left_to_club_id: int | None = None
    fee: str = ""
    potential: int | None = None


@dataclass
class StartTable:
    rows: list[StartRow]
    career_latest: str | None
    last_by_player: dict
    labels_by_player: dict
    positions: dict  # aktualna pozycja zawodnika
    new_club_id: int | None = None  # klub kariery w proponowanym nowym sezonie
    previous_club_id: int | None = None  # klub kariery w ostatnim sezonie kariery

    @property
    def club_changed(self) -> bool:
        return (
            self.previous_club_id is not None
            and self.new_club_id is not None
            and self.previous_club_id != self.new_club_id
        )

    @property
    def suggested_label(self) -> str:
        return next_season(self.career_latest) if self.career_latest else ""


def _sort_key(position: str, name: str):
    return position_sort_key(position), name.lower()


def build_start_table(
    squad: list[dict],
    seasons: list[dict],
    club_of: Callable[[str], int | None] | None = None,
    club_names: dict | None = None,
) -> StartTable:
    """Tabela początku sezonu dla zawodników kariery bez statusu odejścia.

    Zawodnicy z sezonami dostają propozycję na bazie ostatniego sezonu (wiek +1);
    ci, którzy nie grali w ostatnim sezonie kariery, domyślnie "odeszli". Nowi
    zawodnicy (bez sezonów) muszą mieć uzupełniony wiek i OVR.

    ``club_of(sezon)`` zwraca klub kariery w sezonie. Jeśli menedżer od nowego
    sezonu prowadzi inny klub, zawodnicy starego klubu domyślnie w nim zostają
    (status "Odszedł" z klubem docelowym = stary klub).
    """
    club_of = club_of or (lambda season: None)
    club_names = club_names or {}
    ids = {p["id"] for p in squad}
    last_by_player, labels_by_player = {}, {}
    for s in seasons:
        if s["player_id"] not in ids:
            continue
        labels_by_player.setdefault(s["player_id"], set()).add(s["season"])
        if s["season"] > last_by_player.get(s["player_id"], ""):
            last_by_player[s["player_id"]] = s["season"]

    active = [p for p in squad if not p["squad_status"]]
    career_latest = max(
        (last_by_player[p["id"]] for p in active if p["id"] in last_by_player),
        default=None,
    )

    suggested = next_season(career_latest) if career_latest else ""
    new_club = club_of(suggested) if suggested else None

    continuing, new = [], []
    for p in active:
        last = last_by_player.get(p["id"])
        if last is None:
            new.append(
                StartRow(
                    p["id"],
                    p["shown_name"],
                    STATUS_ACTIVE,
                    p["position"],
                    None,
                    None,
                    "",
                    "nowy zawodnik: uzupełnij wiek i OVR (albo ustaw „Pomiń”)",
                )
            )
            continue
        stayed = last == career_latest
        old_club = club_of(last)
        moved = stayed and new_club is not None and old_club not in (None, new_club)
        note = "" if stayed else f"ostatni sezon: {last}, więc domyślnie odszedł"
        if moved:
            note = (
                f"menedżer zmienił klub, więc zostaje w "
                f"{club_names.get(old_club, 'starym klubie')}"
            )
        continuing.append(
            StartRow(
                p["id"],
                p["shown_name"],
                STATUS_ACTIVE if stayed and not moved else STATUS_LEFT,
                p["position"],
                None if p["age"] is None else min(p["age"] + 1, 50),
                p["ovr"],
                format_plain_money(p["value_eur"]),
                note,
                old_club if moved else None,
                potential=p.get("potential"),
            )
        )

    rows = sorted(continuing, key=lambda r: _sort_key(r.position, r.name)) + sorted(
        new, key=lambda r: _sort_key(r.position, r.name)
    )
    positions = {p["id"]: p["position"] for p in squad}
    return StartTable(
        rows,
        career_latest,
        last_by_player,
        labels_by_player,
        positions,
        new_club_id=new_club,
        previous_club_id=club_of(career_latest) if career_latest else None,
    )


def _field(form: dict, name: str, player_id: int) -> str:
    return str(form.get(f"{name}_{player_id}") or "").strip()


def process_start_form(form: dict, table: StartTable, clubs: set = frozenset()):
    """Sprawdza formularz i zwraca (nowe_sezony, zmiany_statusu, błędy).

    nowe_sezony: krotki (id, sezon, pozycja, wiek, OVR, wartość, POT z gry albo None);
    klub to klub kariery
    zmiany_statusu: krotki (id, status, id klubu docelowego, sezon odejścia, kwota);
    status "loan" to wypożyczenie na nowy sezon (bez sezonu z wynikami)
    """
    errors, new_seasons, status_updates = [], [], []
    label = str(form.get("label") or "").strip()
    if not is_valid_season(label):
        return (
            [],
            [],
            ["Nowy sezon wpisz jako 2026/27 (przełom lat) albo 2026 (jeden rok)."],
        )

    for row in table.rows:
        pid, name = row.player_id, row.name
        status = _field(form, "status", pid) or STATUS_SKIP
        if status not in STATUSES:
            errors.append(f"{name}: nieznany status.")
            continue
        if status == STATUS_SKIP:
            continue

        if status in (STATUS_LEFT, STATUS_RETIRED, STATUS_LOAN):
            last = table.last_by_player.get(pid)
            left_season = (next_season(last) if last else "") or label
            if status == STATUS_LOAN:
                left_season = label
            left_to = _field(form, "left_to", pid) if status != STATUS_RETIRED else ""
            if left_to and (not left_to.isdigit() or int(left_to) not in clubs):
                errors.append(f"{name}: wybierz klub docelowy z listy.")
                continue
            fee = None
            if status == STATUS_LEFT:
                try:
                    fee = parse_money(_field(form, "fee", pid))
                except ValueError:
                    errors.append(f"{name}: kwotę transferu wpisz samymi cyframi.")
                    continue
            status_updates.append(
                (pid, status, int(left_to) if left_to else None, left_season, fee)
            )
            continue

        age_text, ovr_text = _field(form, "age", pid), _field(form, "ovr", pid)
        if not age_text or not ovr_text:
            errors.append(f"{name}: uzupełnij wiek i OVR (albo ustaw status „Pomiń”).")
            continue
        try:
            age, ovr = int(age_text), int(ovr_text)
        except ValueError:
            errors.append(f"{name}: wiek i OVR wpisz liczbami.")
            continue
        if not 14 <= age <= 50:
            errors.append(f"{name}: wiek musi być z zakresu 14-50.")
            continue
        if not 0 <= ovr <= 99:
            errors.append(f"{name}: OVR musi być z zakresu 0-99.")
            continue

        position = _field(form, "position", pid).upper()
        if position not in POSITIONS:
            errors.append(f"{name}: wybierz pozycję.")
            continue
        if (position == "GK") != (table.positions.get(pid) == "GK"):
            errors.append(
                f"{name}: bramkarz musi zostać bramkarzem "
                "(a zawodnik z pola zawodnikiem z pola)."
            )
            continue

        try:
            value = parse_money(_field(form, "value", pid))
        except ValueError:
            errors.append(f"{name}: wartość wpisz samymi cyframi, np. 3.000.000.")
            continue

        if label in table.labels_by_player.get(pid, set()):
            errors.append(f"{name}: ma już zapisany sezon {label}.")
            continue

        pot_errors = []
        potential = parse_potential(_field(form, "potential", pid), ovr, pot_errors)
        if pot_errors:
            errors.extend(f"{name}: {e}" for e in pot_errors)
            continue

        new_seasons.append((pid, label, position, age, ovr, value, potential))

    if not errors and not new_seasons and not status_updates:
        errors.append(
            "Nie ma nic do zapisania (wszystkie wiersze mają status „Pomiń”)."
        )
    return new_seasons, status_updates, errors


# ---------- koniec sezonu ----------


def sort_stats_rows(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: _sort_key(r["position"], r["shown_name"]))


def process_stats_form(form: dict, rows: list[dict]) -> tuple[list[tuple], list[str]]:
    """Zwraca (zmiany, błędy); zmiana to (mecze, gole, asysty, id_sezonu)."""
    changes, errors = [], []
    for r in rows:
        sid = r["season_id"]
        values = []
        for column in ("matches", "goals", "assists"):
            text = str(form.get(f"{column}_{sid}") or "").strip() or "0"
            try:
                value = int(text)
            except ValueError:
                errors.append(f"{r['shown_name']}: statystyki wpisz liczbami.")
                break
            values.append(max(0, value))
        else:
            if values != [r["matches"] or 0, r["goals"] or 0, r["assists"] or 0]:
                changes.append((*values, sid))
    return changes, errors

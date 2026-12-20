"""Transfery i status zawodnika w kadrze trzymane w zgodzie.

- transfer (albo wolny transfer) z klubu kariery: zawodnik odchodzi z kadry,
- transfer do klubu kariery zawodnika, który odszedł: wraca do kadry,
- odejście zapisane w statusie (aktualizacja sezonu, edycja zawodnika) dopisuje
  transfer, chyba że taki już jest.
"""

import sqlite3

from careertracker.db import catalog as cat
from careertracker.db import repository as repo
from careertracker.domain.leagues import value_at
from careertracker.domain.seasons import season_key

MOVES = ("transfer", "free")


def career_club_at(conn: sqlite3.Connection, career_id: int, season: str):
    return value_at(cat.career_clubs(conn, career_id), season, "club_id")


def record_departure(
    conn: sqlite3.Connection,
    player_id: int,
    season: str,
    from_club_id,
    to_club_id,
    fee=None,
    kind: str = "transfer",
) -> bool:
    """Dopisuje transfer odejścia, jeśli nie ma już takiego (sezon, klub docelowy)."""
    if to_club_id is None or from_club_id == to_club_id:
        return False
    for t in repo.player_transfers(conn, player_id):
        if (
            t["season"] == season
            and t["kind"] in MOVES
            and t["to_club_id"] == to_club_id
        ):
            return False
    data = repo.TransferData(season, kind, from_club_id, to_club_id, fee)
    repo.add_transfer(conn, player_id, data)
    return True


def apply_transfer(
    conn: sqlite3.Connection, player: dict, transfer: repo.TransferData
) -> str | None:
    """Zmienia status zawodnika po transferze; zwraca opis zmiany albo None."""
    if transfer.kind not in MOVES:
        return None
    club = career_club_at(conn, player["career_id"], transfer.season)
    if club is None:
        return None
    if transfer.from_club_id == club and not player["squad_status"]:
        repo.set_player_status(
            conn, player["id"], "left", transfer.to_club_id, transfer.season
        )
        return "zawodnik odszedł z kadry"
    if transfer.to_club_id == club and player["squad_status"] == "left":
        repo.set_player_status(conn, player["id"], None, None, None)
        return "zawodnik wrócił do kadry"
    return None


def away_rows(transfers: list[dict], career_club_at_season) -> list[dict]:
    """Transfery, po których zawodnik gra poza klubem kariery (do tabeli sezonów).

    Wypożyczenie, sprzedaż, wolny transfer i przejścia między innymi klubami.
    Przyjście do klubu kariery i powrót z wypożyczenia pomijamy: ten czas widać
    w zwykłych sezonach. ``career_club_at_season(sezon)`` zwraca klub kariery.
    """
    rows = []
    for t in transfers:
        if t["kind"] == "loan_return":
            continue
        if t["to_club_id"] is not None and t["to_club_id"] == career_club_at_season(
            t["season"]
        ):
            continue
        rows.append(t | {"row_kind": "away"})
    return rows


def season_timeline(seasons: list[dict], away: list[dict]) -> list[dict]:
    """Sezony w klubie kariery i wiersze transferów razem, od najstarszego.

    W tym samym sezonie najpierw sezon w klubie kariery, potem transfer
    (np. sprzedaż po sezonie).
    """
    rows = [s | {"row_kind": "season"} for s in seasons] + away
    order = {"season": 0, "away": 1}
    return sorted(rows, key=lambda r: (season_key(r["season"]), order[r["row_kind"]]))

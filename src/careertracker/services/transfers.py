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

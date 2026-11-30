"""Szacowanie potencjału na danych z bazy."""

import math
import sqlite3
from dataclasses import dataclass

from careertracker.db import repository as repo
from careertracker.domain import potential as pot
from careertracker.domain.positions import POSITIONS


def build_model(conn: sqlite3.Connection) -> pot.PotentialModel:
    """Model uczony na wszystkich zawodnikach i sezonach z bazy."""
    starts = {
        r["id"]: r["position"] for r in conn.execute("SELECT id, position FROM players")
    }
    return pot.train_from_rows(repo.all_seasons(conn), starts)


def player_potentials(
    player: dict, seasons: list[dict], model: pot.PotentialModel
) -> list[dict | None]:
    return pot.estimate_potentials(
        seasons, player["start_position"], model, player_id=player["id"]
    )


@dataclass
class PositionValue:
    position: str
    seasons: int
    factor: float  # typowa wartość względem średniej z bazy (1.0 = średnio)


def position_values(value_model: pot.ValueModel) -> list[PositionValue]:
    """Typowa wartość każdej pozycji względem średniej ze wszystkich sezonów."""
    counts = value_model.samples_by_position
    offsets = {p: value_model.position_offset(p) for p in POSITIONS}
    total = sum(counts.values())
    mean = sum(offsets[p] * n for p, n in counts.items()) / total if total else 0.0
    return [
        PositionValue(p, counts.get(p, 0), math.exp(offsets[p] - mean))
        for p in POSITIONS
    ]


def model_summary(model: pot.PotentialModel) -> dict:
    return {
        "mature_players": model.mature_players,
        "samples": model.samples,
        "value_samples": model.value_model.samples,
        "positions": position_values(model.value_model),
        "mature_age": pot.MATURE_AGE,
        "prior_strength": pot.PRIOR_STRENGTH,
    }

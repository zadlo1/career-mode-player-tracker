"""Kadra prowadzonego zespołu w sezonie i jej podsumowanie."""

from dataclasses import dataclass, field

from careertracker.domain.positions import position_sort_key
from careertracker.domain.potential import PotentialModel, estimate_potentials

TOP_N = 5


@dataclass
class SquadSummary:
    players: int = 0
    average_age: float | None = None
    average_ovr: float | None = None
    total_value: int = 0
    by_group: dict = field(default_factory=dict)
    top_scorers: list = field(default_factory=list)
    top_assists: list = field(default_factory=list)
    top_ovr: list = field(default_factory=list)


def _average(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def build_squad(
    players: list[dict],
    seasons: list[dict],
    season: str,
    model: PotentialModel | None = None,
) -> list[dict]:
    """Wiersze kadry: zawodnicy kariery z sezonem ``season`` (z POT w tym sezonie).

    ``seasons`` to wszystkie sezony tych zawodników (POT liczy się z całej historii
    do danego sezonu, tak jak na karcie zawodnika).
    """
    by_player = {}
    for s in seasons:
        by_player.setdefault(s["player_id"], []).append(s)
    rows = []
    for p in players:
        history = sorted(by_player.get(p["id"], []), key=lambda s: s["season"])
        index = next((i for i, s in enumerate(history) if s["season"] == season), None)
        if index is None:
            continue
        current = dict(history[index])
        current["position"] = current["position"] or p["start_position"]
        estimates = estimate_potentials(
            history[: index + 1], p["start_position"], model, player_id=p["id"]
        )
        estimate = estimates[-1]
        rows.append(
            current
            | {
                "player": p,
                "pot": current.get("potential")
                if current.get("potential") is not None
                else (estimate["pot"] if estimate else None),
                "pot_from_game": current.get("potential") is not None,
                "group_order": position_sort_key(current["position"]),
            }
        )
    rows.sort(
        key=lambda r: (r["group_order"], -(r["ovr"] or 0), r["player"]["shown_name"])
    )
    return rows


def summarize(rows: list[dict], is_goalkeeper=lambda r: r["position"] == "GK"):
    summary = SquadSummary(players=len(rows))
    if not rows:
        return summary
    summary.average_age = _average([r["age"] for r in rows])
    summary.average_ovr = _average([r["ovr"] for r in rows])
    summary.total_value = sum(r["value_eur"] or 0 for r in rows)
    for r in rows:
        summary.by_group[r["group_order"]] = (
            summary.by_group.get(r["group_order"], 0) + 1
        )

    def top(key, candidates):
        chosen = [r for r in candidates if (r[key] or 0) > 0]
        chosen.sort(key=lambda r: (-(r[key] or 0), r["matches"] or 0))
        return chosen[:TOP_N]

    outfield = [r for r in rows if not is_goalkeeper(r)]
    summary.top_scorers = top("goals", outfield)
    summary.top_assists = top("assists", rows)
    summary.top_ovr = sorted(
        [r for r in rows if r["ovr"] is not None], key=lambda r: -r["ovr"]
    )[:TOP_N]
    return summary

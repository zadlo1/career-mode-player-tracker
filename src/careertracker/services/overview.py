"""Profil "Wszystkie kariery": porównanie wyników karier obok siebie."""

from dataclasses import dataclass, field

from careertracker.domain.competitions import result_trophy
from careertracker.domain.seasons import season_key

TROPHY_TYPES = {"league": "Ligi", "cup": "Puchary", "continental": "Kontynentalne"}


@dataclass
class CareerSummary:
    career: dict
    clubs: list = field(default_factory=list)  # nazwy klubów w kolejności
    seasons: int = 0
    first_season: str | None = None
    last_season: str | None = None
    wins: int = 0
    draws: int = 0
    losses: int = 0
    goals_for: int = 0
    goals_against: int = 0
    trophies: list = field(default_factory=list)
    players: int = 0
    best_player: dict | None = None

    @property
    def matches(self) -> int:
        return self.wins + self.draws + self.losses

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.matches if self.matches else None

    @property
    def points_per_match(self) -> float | None:
        return (3 * self.wins + self.draws) / self.matches if self.matches else None

    def trophies_of(self, kind: str) -> int:
        if kind == "other":
            return sum(
                1 for t in self.trophies if t["competition_type"] not in TROPHY_TYPES
            )
        return sum(1 for t in self.trophies if t["competition_type"] == kind)


def summarize_careers(
    careers: list[dict],
    results: list[dict],
    stints: list[dict],
    players: list[dict],
    player_seasons: list[dict],
) -> list[CareerSummary]:
    """Podsumowanie każdej kariery: kluby, sezony, bilans, trofea, zawodnicy."""
    summaries = {c["id"]: CareerSummary(c) for c in careers}
    labels = {c["id"]: set() for c in careers}

    for stint in sorted(stints, key=lambda s: season_key(s["from_season"])):
        summary = summaries.get(stint["career_id"])
        if summary is None:
            continue
        labels[stint["career_id"]].add(stint["from_season"])
        if stint["club_name"] not in summary.clubs:
            summary.clubs.append(stint["club_name"])

    for r in results:
        summary = summaries.get(r["career_id"])
        if summary is None:
            continue
        labels[r["career_id"]].add(r["season"])
        for key in ("wins", "draws", "losses", "goals_for", "goals_against"):
            setattr(summary, key, getattr(summary, key) + (r[key] or 0))
        if result_trophy(r):
            summary.trophies.append(r)

    for s in player_seasons:
        if s["career_id"] in labels:
            labels[s["career_id"]].add(s["season"])

    for p in players:
        summary = summaries.get(p["career_id"])
        if summary is None:
            continue
        summary.players += 1
        best = summary.best_player
        if p["max_ovr"] is not None and (
            best is None or p["max_ovr"] > best["max_ovr"]
        ):
            summary.best_player = p

    for career_id, summary in summaries.items():
        ordered = sorted(labels[career_id], key=season_key)
        summary.seasons = len(ordered)
        summary.first_season = ordered[0] if ordered else None
        summary.last_season = ordered[-1] if ordered else None
    return list(summaries.values())


def leaders(summaries: list[CareerSummary]) -> dict:
    """Najlepsza kariera w każdej kategorii (do wyróżnienia w tabeli)."""

    def best(value):
        scored = [(value(s), s.career["id"]) for s in summaries if value(s)]
        return max(scored)[1] if scored else None

    return {
        "trophies": best(lambda s: len(s.trophies)),
        "win_rate": best(lambda s: s.win_rate),
        "points": best(lambda s: s.points_per_match),
        "goals": best(lambda s: s.goals_for),
        "seasons": best(lambda s: s.seasons),
    }

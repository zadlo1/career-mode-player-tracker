"""Trofea zawodników: trofea zespołu z sezonów, w których zawodnik był w kadrze.

Zawodnik ma trofeum, jeśli ma sezon w klubie kariery, a w tym samym sezonie
zespół (ta sama kariera i klub) wygrał ligę albo puchar. Liczba meczów nie ma
znaczenia: wystarczy, że był w kadrze.
"""

from careertracker.domain.competitions import competition_label, result_trophy
from careertracker.domain.seasons import season_key


def team_trophies(results: list[dict]) -> dict:
    """{(id kariery, sezon, id klubu): [wyniki z trofeum]}."""
    trophies = {}
    for r in results:
        if result_trophy(r):
            key = (r["career_id"], r["season"], r["club_id"])
            trophies.setdefault(key, []).append(r)
    return trophies


def trophies_by_player(seasons: list[dict], results: list[dict]) -> dict:
    """{id zawodnika: [trofea]} dla sezonów z ``career_id`` i ``club_id``."""
    team = team_trophies(results)
    by_player = {}
    for s in seasons:
        won = team.get((s["career_id"], s["season"], s.get("club_id")), [])
        if won:
            by_player.setdefault(s["player_id"], []).extend(won)
    for won in by_player.values():
        won.sort(key=lambda r: season_key(r["season"]))
    return by_player


def cabinet(trophies: list[dict]) -> list[dict]:
    """Trofea pogrupowane po rozgrywkach (i turnieju, np. Apertura i Clausura
    to osobne tytuły): najwięcej zdobytych na górze."""
    groups = {}
    for r in trophies:
        entry = groups.setdefault(
            (r["competition_id"], r.get("phase") or ""),
            {
                "competition_id": r["competition_id"],
                "name": competition_label(r),
                "type": r["competition_type"],
                "seasons": [],
            },
        )
        entry["seasons"].append(r["season"])
    return sorted(groups.values(), key=lambda e: (-len(e["seasons"]), e["name"]))


def summary(trophies: list[dict]) -> str:
    """Np. "2× Ekstraklasa, 1× Puchar Polski"."""
    return ", ".join(f"{len(e['seasons'])}× {e['name']}" for e in cabinet(trophies))

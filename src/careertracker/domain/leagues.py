"""Wartości zmieniające się w czasie: liga klubu (awanse, spadki), klub menedżera.

Historia to wpisy "od sezonu X obowiązuje Y". Wartość w danym sezonie to ostatni
wpis z sezonem nie późniejszym niż ten sezon; przed pierwszym wpisem jest nieznana.
"""

from careertracker.domain.seasons import season_key


def value_at(history: list[dict], season: str, field: str):
    key = season_key(season)
    current = None
    for entry in sorted(history, key=lambda e: season_key(e["from_season"])):
        if season_key(entry["from_season"]) <= key:
            current = entry[field]
    return current


def league_at(history: list[dict], season: str):
    """``league_id`` z historii klubu (wpisy z ``from_season`` i ``league_id``)."""
    return value_at(history, season, "league_id")


class Timeline:
    """Szybkie sprawdzanie wartości w sezonie dla wielu właścicieli naraz."""

    def __init__(self, entries: list[dict], owner: str, field: str):
        self.field = field
        self._by_owner: dict = {}
        for entry in entries:
            self._by_owner.setdefault(entry[owner], []).append(entry)

    def at(self, owner_id, season: str):
        if owner_id is None or not season:
            return None
        return value_at(self._by_owner.get(owner_id, []), season, self.field)


class LeagueIndex(Timeline):
    """Liga klubu w sezonie."""

    def __init__(self, entries: list[dict]):
        super().__init__(entries, "club_id", "league_id")

    def league_of(self, club_id, season: str):
        return self.at(club_id, season)


class CareerClubIndex(Timeline):
    """Klub prowadzony przez menedżera kariery w sezonie."""

    def __init__(self, entries: list[dict]):
        super().__init__(entries, "career_id", "club_id")

    def club_of(self, career_id, season: str):
        return self.at(career_id, season)


def history_periods(history: list[dict]) -> list[dict]:
    """Okresy z historii: wpis z dodanym ``until`` (sezon następnej zmiany)."""
    ordered = sorted(history, key=lambda e: season_key(e["from_season"]))
    periods = []
    for entry, following in zip(ordered, [*ordered[1:], None], strict=False):
        periods.append(
            entry | {"until": following["from_season"] if following else None}
        )
    return periods

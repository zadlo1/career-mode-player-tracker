"""Statystyki zawodnika w sezonie w podziale na rozgrywki.

Rozbicie jest opcjonalne. Rozgrywki do wyboru w sezonie to te, w których zespół
kariery ma zapisany wynik (plus te, które już są w rozbiciu). Sumy sezonu
(mecze, gole, asysty) są wtedy liczone z rozbicia.
"""

FIELDS = ("matches", "goals", "assists")
SHORT = {"matches": "m", "goals": "g", "assists": "a"}
TYPE_ORDER = {"league": 0, "cup": 1, "continental": 2, "other": 3}


def field_name(prefix: str, competition_id: int, field: str) -> str:
    """Nazwa pola formularza, np. ``m_12_3`` (prefiks, rozgrywki, rodzaj)."""
    return f"{SHORT[field]}_{prefix}_{competition_id}"


def season_competitions(results: list[dict], stats: list[dict] = ()) -> list[dict]:
    """Rozgrywki sezonu: z wyników zespołu i z istniejącego rozbicia, bez powtórek."""
    found = {}
    for row in [*results, *stats]:
        found.setdefault(
            row["competition_id"],
            {
                "id": row["competition_id"],
                "name": row["competition_name"],
                "type": row["competition_type"],
                "country_code": row.get("competition_country_code"),
            },
        )
    return sorted(
        found.values(), key=lambda c: (TYPE_ORDER.get(c["type"], 9), c["name"])
    )


def current_values(stats: list[dict]) -> dict:
    """{id rozgrywek: (mecze, gole, asysty)} z zapisanego rozbicia."""
    return {
        s["competition_id"]: (s["matches"], s["goals"], s["assists"]) for s in stats
    }


def parse_breakdown(
    form: dict, prefix: str, competitions: list[dict], label: str = ""
) -> tuple[dict, list[str]]:
    """Rozbicie z formularza: {id rozgrywek: (mecze, gole, asysty)} i błędy.

    Puste pola liczą się jako 0, a rozgrywki z samymi zerami są pomijane.
    """
    breakdown, errors = {}, []
    for competition in competitions:
        values = []
        for field in FIELDS:
            text = str(form.get(field_name(prefix, competition["id"], field)) or "")
            text = text.strip() or "0"
            if not text.isdigit() or int(text) > 999:
                where = f"{label}: " if label else ""
                errors.append(
                    f"{where}{competition['name']}: wpisz liczby od 0 do 999."
                )
                break
            values.append(int(text))
        else:
            if any(values):
                breakdown[competition["id"]] = tuple(values)
    return breakdown, errors


def has_breakdown_fields(form: dict, prefix: str, competitions: list[dict]) -> bool:
    return any(
        field_name(prefix, c["id"], f) in form for c in competitions for f in FIELDS
    )


def totals(breakdown: dict) -> tuple[int, int, int]:
    return tuple(sum(v[i] for v in breakdown.values()) for i in range(3))


def competition_seasons(seasons: list[dict], stats: list[dict], competition_id: int):
    """Sezony z liczbami tylko z jednych rozgrywek (do rankingów).

    Sezony bez rozbicia na te rozgrywki są pomijane.
    """
    by_season = {
        s["season_id"]: s for s in stats if s["competition_id"] == competition_id
    }
    result = []
    for season in seasons:
        row = by_season.get(season["id"])
        if row:
            result.append(season | {f: row[f] for f in FIELDS})
    return result


def career_breakdown(stats_by_season: dict) -> list[dict]:
    """Sumy zawodnika w każdych rozgrywkach ze wszystkich sezonów."""
    sums = {}
    for stats in stats_by_season.values():
        for s in stats:
            entry = sums.setdefault(
                s["competition_id"],
                {
                    "competition_id": s["competition_id"],
                    "name": s["competition_name"],
                    "type": s["competition_type"],
                    "country_code": s.get("competition_country_code"),
                    "seasons": 0,
                    "matches": 0,
                    "goals": 0,
                    "assists": 0,
                },
            )
            entry["seasons"] += 1
            for field in FIELDS:
                entry[field] += s[field]
    return sorted(
        sums.values(), key=lambda e: (TYPE_ORDER.get(e["type"], 9), e["name"])
    )

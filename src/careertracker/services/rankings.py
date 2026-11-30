"""Rankingi zawodników (sumy z kariery) i pojedynczych sezonów."""

from dataclasses import dataclass, field

from careertracker.domain.leagues import LeagueIndex
from careertracker.domain.money import format_money
from careertracker.domain.positions import POSITION_GROUPS
from careertracker.domain.stats import format_rate, per_match
from careertracker.domain.text import matches_text, plural
from careertracker.services.trophies import summary, trophies_by_player

TOP_N = 10
DEFAULT_MIN_MATCHES = 10

GROUP_LABELS = {
    "GK": "Bramkarze (GK)",
    "DEF": "Obrońcy (CB, LB, RB, LWB, RWB)",
    "MID": "Pomocnicy (CDM, CM, CAM, LM, RM)",
    "ATT": "Napastnicy i skrzydłowi (LW, RW, CF, ST)",
}
MODES = {"players": "Zawodnicy (łącznie)", "seasons": "Pojedyncze sezony"}

GOALS = ("gol", "gole", "goli")
ASSISTS = ("asysta", "asysty", "asyst")
CLEAN_SHEETS = ("czyste konto", "czyste konta", "czystych kont")


def position_options() -> list[tuple[str, str]]:
    """(wartość, etykieta): wszystkie, grupy pozycji, pojedyncze pozycje."""
    return (
        [("", "Wszystkie pozycje")]
        + list(GROUP_LABELS.items())
        + [(p, p) for p in POSITION_GROUPS]
    )


def positions_for(choice: str) -> set[str] | None:
    if not choice:
        return None
    if choice in GROUP_LABELS:
        return {p for p, g in POSITION_GROUPS.items() if g == choice}
    if choice in POSITION_GROUPS:
        return {choice}
    return None


@dataclass
class RankingRow:
    player: dict
    value_text: str
    detail_text: str


@dataclass
class Ranking:
    key: str
    title: str
    value_header: str
    detail_header: str
    rows: list[RankingRow] = field(default_factory=list)


def _season_position(season: dict, player: dict) -> str:
    return season.get("position") or player["start_position"]


@dataclass
class SeasonFilter:
    """Które sezony się liczą: klub i liga w tamtym sezonie (z awansami i spadkami)."""

    club_id: int | None = None
    league_id: int | None = None
    leagues: LeagueIndex | None = None

    def accepts(self, season: dict) -> bool:
        if self.club_id is not None and season["club_id"] != self.club_id:
            return False
        if self.league_id is not None:
            index = self.leagues or LeagueIndex([])
            if index.league_of(season["club_id"], season["season"]) != self.league_id:
                return False
        return True


def select(
    players: list[dict],
    seasons: list[dict],
    positions: set[str] | None,
    season_filter: SeasonFilter | None = None,
):
    """Zawodnicy i ich sezony po filtrach pozycji, klubu i ligi."""
    if positions is not None:
        players = [p for p in players if p["position"] in positions]
    by_id = {p["id"]: p for p in players}
    season_filter = season_filter or SeasonFilter()
    chosen = [
        s
        for s in seasons
        if s["player_id"] in by_id
        and (
            positions is None or _season_position(s, by_id[s["player_id"]]) in positions
        )
        and season_filter.accepts(s)
    ]
    return players, chosen


def _by_name(rows: list, name=lambda r: r[0]["shown_name"]) -> list:
    return sorted(rows, key=lambda r: name(r).lower())


# ---------- rankingi zawodników ----------


def _totals(players, seasons, column):
    by_id = {p["id"]: p for p in players}
    totals = {}
    for s in seasons:
        if s["player_id"] not in by_id:
            continue
        total, games = totals.get(s["player_id"], (0, 0))
        totals[s["player_id"]] = (total + (s[column] or 0), games + (s["matches"] or 0))
    return [(by_id[pid], total, games) for pid, (total, games) in totals.items()]


def _count(players, seasons, column):
    rows = [r for r in _totals(players, seasons, column) if r[1] > 0]
    rows = sorted(_by_name(rows), key=lambda r: -r[1])[:TOP_N]
    return [RankingRow(p, str(total), matches_text(games)) for p, total, games in rows]


def _rate(players, seasons, column, min_matches, nouns, percent=False):
    rows = [
        (p, total, games, per_match(total, games))
        for p, total, games in _totals(players, seasons, column)
        if games >= min_matches and total > 0
    ]
    rows = sorted(_by_name(rows), key=lambda r: (-r[3], -r[2]))[:TOP_N]
    return [
        RankingRow(
            p,
            format_rate(rate, percent),
            f"{plural(total, *nouns)} · {matches_text(games)}",
        )
        for p, total, games, rate in rows
    ]


def _most_valuable(players, seasons):
    by_id = {p["id"]: p for p in players}
    best = {}
    for s in seasons:
        if s["value_eur"] is None or s["player_id"] not in by_id:
            continue
        current = best.get(s["player_id"])
        if current is None or s["value_eur"] > current["value_eur"]:
            best[s["player_id"]] = s
    rows = _by_name([(by_id[pid], s) for pid, s in best.items()])
    rows = sorted(rows, key=lambda r: -r[1]["value_eur"])[:TOP_N]
    result = []
    for p, s in rows:
        parts = [f"sezon {s['season']}"]
        if s["age"] is not None:
            parts.append(f"wiek {s['age']}")
        if s["ovr"] is not None:
            parts.append(f"OVR {s['ovr']}")
        result.append(RankingRow(p, format_money(s["value_eur"]), ", ".join(parts)))
    return result


def _rated_by_player(players, seasons):
    by_id = {p["id"]: p for p in players}
    rated = {}
    for s in sorted(seasons, key=lambda s: s["season"]):
        if s["ovr"] is not None and s["player_id"] in by_id:
            rated.setdefault(s["player_id"], []).append(s)
    return by_id, rated


def _growth(players, seasons):
    by_id, rated = _rated_by_player(players, seasons)
    rows = []
    for pid, items in rated.items():
        first, last = items[0], items[-1]
        gain = last["ovr"] - first["ovr"]
        if len(items) >= 2 and gain > 0:
            rows.append((by_id[pid], gain, first, last))
    rows = sorted(_by_name(rows), key=lambda r: -r[1])[:TOP_N]
    return [
        RankingRow(
            p,
            f"+{gain}",
            f"{a['ovr']} → {b['ovr']} ({a['season']} → {b['season']})",
        )
        for p, gain, a, b in rows
    ]


def _most_decorated(players, seasons, results):
    by_id = {p["id"]: p for p in players}
    won = trophies_by_player(seasons, results)
    rows = [(by_id[pid], items) for pid, items in won.items() if pid in by_id]
    rows = sorted(_by_name(rows), key=lambda r: -len(r[1]))[:TOP_N]
    return [RankingRow(p, str(len(items)), summary(items)) for p, items in rows]


def _academy(players, seasons):
    """Wychowankowie według najwyższego osiągniętego OVR."""
    by_id = {p["id"]: p for p in players if p.get("is_academy")}
    best, games = {}, {}
    for s in seasons:
        pid = s["player_id"]
        if pid not in by_id:
            continue
        games[pid] = games.get(pid, 0) + (s["matches"] or 0)
        if s["ovr"] is not None and (pid not in best or s["ovr"] > best[pid]["ovr"]):
            best[pid] = s
    rows = _by_name([(by_id[pid], s) for pid, s in best.items()])
    rows = sorted(rows, key=lambda r: -r[1]["ovr"])[:TOP_N]
    result = []
    for p, s in rows:
        parts = [f"sezon {s['season']}"]
        if s["age"] is not None:
            parts.append(f"wiek {s['age']}")
        parts.append(matches_text(games[p["id"]]))
        result.append(RankingRow(p, str(s["ovr"]), ", ".join(parts)))
    return result


def player_rankings(
    players, seasons, min_matches, outfield, keepers, results=()
) -> list[Ranking]:
    field_players = [p for p in players if p["position"] != "GK"]
    goalkeepers = [p for p in players if p["position"] == "GK"]
    rankings = []
    if outfield:
        rankings += [
            Ranking(
                "scorers",
                "Strzelcy",
                "Gole",
                "Mecze",
                _count(field_players, seasons, "goals"),
            ),
            Ranking(
                "goals_rate",
                "Gole na mecz",
                "Gole / mecz",
                "Bilans",
                _rate(field_players, seasons, "goals", min_matches, GOALS),
            ),
        ]
    if keepers:
        rankings += [
            Ranking(
                "clean_sheets",
                "Czyste konta",
                "Czyste konta",
                "Mecze",
                _count(goalkeepers, seasons, "goals"),
            ),
            Ranking(
                "clean_sheets_rate",
                "Czyste konta %",
                "% meczów",
                "Bilans",
                _rate(goalkeepers, seasons, "goals", min_matches, CLEAN_SHEETS, True),
            ),
        ]
    rankings += [
        Ranking(
            "assists", "Asysty", "Asysty", "Mecze", _count(players, seasons, "assists")
        ),
        Ranking(
            "assists_rate",
            "Asysty na mecz",
            "Asysty / mecz",
            "Bilans",
            _rate(players, seasons, "assists", min_matches, ASSISTS),
        ),
        Ranking(
            "value",
            "Najdroższy",
            "Najwyższa wartość",
            "Kiedy",
            _most_valuable(players, seasons),
        ),
        Ranking(
            "growth",
            "Największy rozwój",
            "Zmiana OVR",
            "Przebieg",
            _growth(players, seasons),
        ),
        Ranking(
            "academy",
            "Najlepsi wychowankowie",
            "Max OVR",
            "Kiedy",
            _academy(players, seasons),
        ),
        Ranking(
            "trophies",
            "Najbardziej utytułowani",
            "Trofea",
            "Jakie",
            _most_decorated(players, seasons, results),
        ),
    ]
    return rankings


# ---------- rankingi pojedynczych sezonów ----------


def _season_rows(players, seasons) -> list[dict]:
    by_id = {p["id"]: p for p in players}
    rows = []
    for s in seasons:
        player = by_id.get(s["player_id"])
        if player is None:
            continue
        goals, assists, matches = s["goals"] or 0, s["assists"] or 0, s["matches"] or 0
        rows.append(
            {
                **s,
                "player": player,
                "position": _season_position(s, player),
                "goals": goals,
                "assists": assists,
                "matches": matches,
                "ga": goals + assists,
            }
        )
    return rows


def _season_name(r) -> str:
    return r["player"]["shown_name"]


def _season_count(rows, key, detail):
    chosen = [r for r in rows if r[key] > 0]
    chosen = sorted(
        _by_name(chosen, _season_name), key=lambda r: (-r[key], r["matches"])
    )
    return [RankingRow(r["player"], str(r[key]), detail(r)) for r in chosen[:TOP_N]]


def _season_rate(rows, key, min_matches, detail, percent=False):
    chosen = [
        {**r, "rate": per_match(r[key], r["matches"])}
        for r in rows
        if r["matches"] >= min_matches and r[key] > 0
    ]
    chosen = sorted(_by_name(chosen, _season_name), key=lambda r: (-r["rate"], -r[key]))
    return [
        RankingRow(r["player"], format_rate(r["rate"], percent), detail(r))
        for r in chosen[:TOP_N]
    ]


def _season_jump(rows):
    by_player = {}
    for r in sorted(rows, key=lambda r: r["season"]):
        if r["ovr"] is not None:
            by_player.setdefault(r["player_id"], []).append(r)
    jumps = []
    for items in by_player.values():
        for prev, cur in zip(items, items[1:], strict=False):
            if cur["ovr"] > prev["ovr"]:
                jumps.append((cur, prev, cur["ovr"] - prev["ovr"]))
    jumps = sorted(
        _by_name(jumps, lambda j: j[0]["player"]["shown_name"]),
        key=lambda j: (-j[2], -j[0]["ovr"]),
    )
    return [
        RankingRow(
            cur["player"],
            f"+{jump}",
            f"{prev['ovr']} → {cur['ovr']} ({prev['season']} → {cur['season']})",
        )
        for cur, prev, jump in jumps[:TOP_N]
    ]


def season_rankings(players, seasons, min_matches, outfield, keepers) -> list[Ranking]:
    rows = _season_rows(players, seasons)
    field_rows = [r for r in rows if r["position"] != "GK"]
    keeper_rows = [r for r in rows if r["position"] == "GK"]

    def matches_line(r):
        return f"{r['season']} · {matches_text(r['matches'])}"

    def ga_line(r):
        return (
            f"{r['season']} · {r['goals']} G + {r['assists']} A · "
            f"{matches_text(r['matches'])}"
        )

    def cs_line(r):
        return (
            f"{r['season']} · {plural(r['goals'], *CLEAN_SHEETS)} · "
            f"{matches_text(r['matches'])}"
        )

    rankings = []
    if outfield:
        rankings += [
            Ranking(
                "ga", "G+A", "G+A", "Sezon", _season_count(field_rows, "ga", ga_line)
            ),
            Ranking(
                "goals",
                "Gole",
                "Gole",
                "Sezon",
                _season_count(field_rows, "goals", matches_line),
            ),
            Ranking(
                "ga_rate",
                "G+A na mecz",
                "G+A / mecz",
                "Sezon",
                _season_rate(field_rows, "ga", min_matches, ga_line),
            ),
        ]
    rankings.append(
        Ranking(
            "assists",
            "Asysty",
            "Asysty",
            "Sezon",
            _season_count(rows, "assists", matches_line),
        )
    )
    if keepers:
        rankings += [
            Ranking(
                "clean_sheets",
                "Czyste konta",
                "Czyste konta",
                "Sezon",
                _season_count(keeper_rows, "goals", matches_line),
            ),
            Ranking(
                "clean_sheets_rate",
                "Czyste konta %",
                "% meczów",
                "Sezon",
                _season_rate(keeper_rows, "goals", min_matches, cs_line, percent=True),
            ),
        ]
    rankings.append(
        Ranking("jump", "Skok OVR", "Zmiana OVR", "Przebieg", _season_jump(rows))
    )
    return rankings


def build_rankings(
    players: list[dict],
    seasons: list[dict],
    mode: str = "players",
    position: str = "",
    min_matches: int = DEFAULT_MIN_MATCHES,
    season_filter: SeasonFilter | None = None,
    results: list[dict] = (),
) -> list[Ranking]:
    """Rankingi; ``results`` (wyniki zespołu) służą do liczenia trofeów zawodników,
    a sezony muszą wtedy mieć ``career_id`` i ``club_id``."""
    positions = positions_for(position)
    players, seasons = select(players, seasons, positions, season_filter)
    if not players or not seasons:
        return []
    outfield = positions is None or positions != {"GK"}
    keepers = positions is None or "GK" in positions
    if mode == "seasons":
        return season_rankings(players, seasons, max(1, min_matches), outfield, keepers)
    return player_rankings(
        players, seasons, max(1, min_matches), outfield, keepers, results
    )

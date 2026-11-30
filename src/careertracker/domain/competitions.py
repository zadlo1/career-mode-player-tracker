"""Rodzaje rozgrywek, etapy pucharów i liczenie trofeów."""

TYPES: dict[str, str] = {
    "league": "Liga",
    "cup": "Puchar krajowy",
    "continental": "Rozgrywki kontynentalne",
    "other": "Inne",
}
# Rozgrywki krajowe muszą mieć państwo, kontynentalne go nie mają.
NATIONAL_TYPES = ("league", "cup")

# Etapy od najwcześniejszego; "winner" oznacza zdobyte trofeum.
STAGES: dict[str, str] = {
    "qualifying": "Kwalifikacje",
    "group": "Faza grupowa / ligowa",
    "playoff": "Baraże",
    "r64": "1/32 finału",
    "r32": "1/16 finału",
    "r16": "1/8 finału",
    "qf": "Ćwierćfinał",
    "sf": "Półfinał",
    "final": "Finał",
    "winner": "Zwycięstwo",
}
STAGE_ORDER = {code: i for i, code in enumerate(STAGES)}


def is_trophy(competition_type: str, league_position, stage) -> bool:
    """Trofeum: 1. miejsce w lidze albo wygrane rozgrywki pucharowe."""
    if competition_type == "league":
        return league_position == 1
    return stage == "winner"


def result_text(competition_type: str, league_position, stage) -> str:
    if competition_type == "league":
        return f"{league_position}. miejsce" if league_position else "-"
    return STAGES.get(stage or "", "-")


def balance_points(wins, draws) -> int | None:
    if wins is None or draws is None:
        return None
    return 3 * wins + draws

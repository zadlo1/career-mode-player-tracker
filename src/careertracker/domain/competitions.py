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


def is_trophy(competition_type: str, league_position, stage, playoffs=False) -> bool:
    """Trofeum: 1. miejsce w lidze albo wygrane rozgrywki pucharowe.

    W lidze z fazą play-off (np. liguilla w Meksyku) mistrzem jest zwycięzca
    play-off, a nie zespół z 1. miejsca w tabeli.
    """
    if competition_type == "league" and not playoffs:
        return league_position == 1
    return stage == "winner"


def result_text(competition_type: str, league_position, stage, playoffs=False) -> str:
    if competition_type == "league":
        place = f"{league_position}. miejsce" if league_position else "-"
        if playoffs and stage:
            label = "mistrz" if stage == "winner" else STAGES.get(stage, stage)
            return f"{place} · play-off: {label}"
        return place
    return STAGES.get(stage or "", "-")


def split_names(text) -> list[str]:
    """Turnieje ligi z ustawienia "Apertura, Clausura" (pusta lista: jeden turniej)."""
    return [name.strip() for name in (text or "").split(",") if name.strip()]


# Skróty dla wyniku zespołu w postaci słownika z bazy (list_results).


def result_trophy(result: dict) -> bool:
    return is_trophy(
        result["competition_type"],
        result["league_position"],
        result["stage"],
        bool(result.get("competition_playoffs")),
    )


def describe_result(result: dict) -> str:
    return result_text(
        result["competition_type"],
        result["league_position"],
        result["stage"],
        bool(result.get("competition_playoffs")),
    )


def competition_label(result: dict) -> str:
    """Nazwa rozgrywek z turniejem, np. "Liga MX · Apertura"."""
    phase = result.get("phase")
    return (
        f"{result['competition_name']} · {phase}"
        if phase
        else result["competition_name"]
    )


def balance_points(wins, draws) -> int | None:
    if wins is None or draws is None:
        return None
    return 3 * wins + draws

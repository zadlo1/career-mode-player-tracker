"""Polskie odmiany liczebników (1 mecz, 2 mecze, 5 meczów)."""


def plural(n: int, one: str, few: str, many: str) -> str:
    if n == 1:
        return f"1 {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


def matches_text(n: int) -> str:
    return plural(n, "mecz", "mecze", "meczów")

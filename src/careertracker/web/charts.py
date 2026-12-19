"""Proste wykresy liniowe w SVG (rozwój OVR z potencjałem, wartość rynkowa)."""

from dataclasses import dataclass
from html import escape

from markupsafe import Markup

WIDTH, HEIGHT = 520, 260
PAD_LEFT, PAD_RIGHT, PAD_TOP, PAD_BOTTOM = 44, 16, 26, 34


@dataclass
class Series:
    values: list  # liczba albo None dla każdej etykiety
    css_class: str
    labels: list | None = None  # tekst nad punktem
    titles: list | None = None  # podpowiedź po najechaniu
    dashed: bool = False


def short_money(value: float) -> str:
    if value >= 1_000_000:
        text = f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return text.replace(".", ",") + " mln"
    if value >= 1_000:
        return f"{value / 1_000:.0f} tys."
    return str(int(value))


TICK_STEPS = (0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000)


def _ticks(low: float, high: float, count: int = 5) -> list[float]:
    raw = (high - low) / max(1, count - 1)
    step = next((s for s in TICK_STEPS if s >= raw), TICK_STEPS[-1])
    k = int(low // step)
    ticks = []
    while (value := round(k * step, 6)) <= high + 1e-9:
        if value >= low - 1e-9:
            ticks.append(value)
        k += 1
    return ticks


def line_chart(
    x_labels: list[str],
    series: list[Series],
    low: float,
    high: float,
    y_title: str,
    tick_format=lambda v: f"{v:g}",
    ticks: list[float] | None = None,
) -> Markup:
    plot_w = WIDTH - PAD_LEFT - PAD_RIGHT
    plot_h = HEIGHT - PAD_TOP - PAD_BOTTOM
    n = len(x_labels)
    span = (high - low) or 1

    def x(i):
        return PAD_LEFT + (plot_w * (i + 0.5) / n)

    def y(v):
        return PAD_TOP + plot_h * (1 - (v - low) / span)

    parts = [
        f'<svg class="chart" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-label="{escape(y_title)}">'
    ]
    for tick in ticks if ticks is not None else _ticks(low, high):
        ty = y(tick)
        parts.append(
            f'<line class="grid" x1="{PAD_LEFT}" x2="{WIDTH - PAD_RIGHT}" '
            f'y1="{ty:.1f}" y2="{ty:.1f}"/>'
            f'<text class="tick" x="{PAD_LEFT - 6}" y="{ty + 4:.1f}" '
            f'text-anchor="end">{escape(tick_format(tick))}</text>'
        )
    step = max(1, (n + 7) // 8)  # najwyżej ok. 8 podpisów osi X
    for i, label in enumerate(x_labels):
        if i % step == 0 or i == n - 1:
            parts.append(
                f'<text class="tick" x="{x(i):.1f}" y="{HEIGHT - 10}" '
                f'text-anchor="middle">{escape(label)}</text>'
            )

    for s in series:
        points = [(x(i), y(v), i) for i, v in enumerate(s.values) if v is not None]
        if len(points) >= 2:
            path = " ".join(f"{px:.1f},{py:.1f}" for px, py, _ in points)
            dash = ' stroke-dasharray="6 4"' if s.dashed else ""
            parts.append(
                f'<polyline class="line {s.css_class}" points="{path}"{dash}/>'
            )
        for px, py, i in points:
            title = f"<title>{escape(s.titles[i])}</title>" if s.titles else ""
            radius = 3 if s.dashed else 5
            parts.append(
                f'<circle class="dot {s.css_class}" cx="{px:.1f}" cy="{py:.1f}" '
                f'r="{radius}">{title}</circle>'
            )
            if s.labels and s.labels[i] is not None:
                parts.append(
                    f'<text class="point-label" x="{px:.1f}" y="{py - 10:.1f}" '
                    f'text-anchor="middle">{escape(str(s.labels[i]))}</text>'
                )
    parts.append("</svg>")
    return Markup("".join(parts))


def ovr_chart(seasons: list[dict]) -> Markup | None:
    """OVR (linia ciągła) i szacowany potencjał (przerywana)."""
    rated = [s for s in seasons if s.get("ovr") is not None]
    if len(rated) < 2:
        return None
    labels = [s["season"] for s in rated]
    ovr = [s["ovr"] for s in rated]
    pot = [s.get("pot") for s in rated]
    values = ovr + [p for p in pot if p is not None]
    low, high = max(0, min(values) - 5), min(99, max(values) + 5)

    def title(s, what, value):
        return f"{s['season']} · wiek {s.get('age') or '-'} · {what} {value}"

    series = []
    if any(p is not None for p in pot):
        series.append(
            Series(
                pot,
                "pot",
                titles=[
                    title(
                        s,
                        "potencjał"
                        if s.get("potential") is not None
                        else "szac. potencjał",
                        s.get("pot"),
                    )
                    for s in rated
                ],
                dashed=True,
            )
        )
    series.append(
        Series(
            ovr, "ovr", labels=ovr, titles=[title(s, "OVR", s["ovr"]) for s in rated]
        )
    )
    return line_chart(labels, series, low, high, "Rozwój OVR")


def value_chart(seasons: list[dict]) -> Markup | None:
    valued = [s for s in seasons if s.get("value_eur") is not None]
    if len(valued) < 2:
        return None
    labels = [s["season"] for s in valued]
    millions = [s["value_eur"] / 1_000_000 for s in valued]
    high = max(millions) * 1.15 or 1
    ticks = _ticks(0, high)
    return line_chart(
        labels,
        [
            Series(
                millions,
                "value",
                labels=[short_money(s["value_eur"]) for s in valued],
                titles=[
                    f"{s['season']} · wiek {s.get('age') or '-'} · "
                    f"{short_money(s['value_eur'])} €"
                    for s in valued
                ],
            )
        ],
        0,
        max(high, ticks[-1]) if ticks else high,
        "Wartość (mln €)",
        tick_format=lambda v: f"{v:g}".replace(".", ","),
        ticks=ticks,
    )

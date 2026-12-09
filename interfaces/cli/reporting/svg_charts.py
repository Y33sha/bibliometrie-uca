"""Graphiques SVG des rapports imprimés. Les couleurs reprennent celles de l'interface."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from xml.sax.saxutils import escape

from interfaces.cli.reporting.markdown import percent

FONT = "'Source Sans 3', system-ui, sans-serif"
TEXT = "#1d2433"
TEXT_SECONDARY = "#5b6474"
GRID = "#e3e6ea"
TOTAL = "#a3a9b3"
TOTAL_OPACITY = 0.8
BAR_MAX_WIDTH = 24
BAR_RADIUS = 4


def part_color(brand_hue: int) -> str:
    """Couleur de la part : la couleur `--accent-mid` de l'interface."""
    return f"oklch(0.581 0.084 {brand_hue})"


@dataclass(frozen=True, slots=True)
class Part:
    label: str
    values: Sequence[int]
    """Une valeur par année, dans l'ordre des années du graphique."""


def _nice_step(maximum: int, ticks: int = 4) -> int:
    """Pas de graduation 1, 2 ou 5 × 10ⁿ, pour environ `ticks` graduations jusqu'à `maximum`."""
    raw = max(maximum / ticks, 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    return next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)


def _bar(x: float, top: float, width: float, base: float) -> str:
    """Chemin d'une barre à l'extrémité haute arrondie et à la base carrée."""
    r = min(BAR_RADIUS, base - top, width / 2)
    return (
        f'<path d="M{x:.1f},{base:.1f} V{top + r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x + r:.1f},{top:.1f}'
        f' H{x + width - r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x + width:.1f},{top + r:.1f} V{base:.1f} Z"'
    )


def year_share_panels(
    years: Sequence[int],
    totals: Sequence[int],
    parts: Sequence[Part],
    *,
    color: str,
    title: str,
    width: int = 640,
    height: int = 250,
) -> str:
    """Graphique en petits multiples, un panneau par part. Dans chaque panneau, le total de l'année forme une barre grise. La part, en couleur, est superposée au bas de la barre. Son pourcentage figure au-dessus. L'échelle verticale est commune aux panneaux. Les graduations figurent à gauche du premier panneau."""
    left, right, top, bottom, gap = 34, 4, 26, 20, 18
    label_room = 14
    panel_width = (width - left - right - gap * (len(parts) - 1)) / len(parts)
    slot = panel_width / len(years)
    bar_width = min(BAR_MAX_WIDTH, slot * 0.6)
    base = height - bottom
    plot_height = base - top - label_room
    step = _nice_step(max(totals, default=0))
    scale_max = max(step, math.ceil(max(totals, default=0) / step) * step)

    def y(value: int) -> float:
        return base - plot_height * value / scale_max

    text_style = f'font-family="{FONT}" font-size="10" fill="{TEXT_SECONDARY}"'
    ticks = range(0, scale_max + 1, step)
    elements = [
        f'<text x="{left - 6}" y="{y(tick) + 3:.1f}" text-anchor="end" {text_style}>{tick}</text>'
        for tick in ticks
    ]
    for p, part in enumerate(parts):
        x0 = left + p * (panel_width + gap)
        elements.append(
            f'<text x="{x0:.1f}" y="12" font-family="{FONT}" font-size="12" font-weight="600"'
            f' fill="{TEXT}">{escape(part.label)}</text>'
        )
        elements.extend(
            f'<line x1="{x0:.1f}" x2="{x0 + panel_width:.1f}" y1="{y(tick):.1f}"'
            f' y2="{y(tick):.1f}" stroke="{GRID}" stroke-width="1"/>'
            for tick in ticks
        )
        for i, (year, total) in enumerate(zip(years, totals, strict=True)):
            center = x0 + (i + 0.5) * slot
            x = center - bar_width / 2
            elements.append(
                f'<text x="{center:.1f}" y="{base + 14}" text-anchor="middle" {text_style}>{year}</text>'
            )
            if not total:
                continue
            value = part.values[i]
            elements.append(
                f'{_bar(x, y(total), bar_width, base)} fill="{TOTAL}" fill-opacity="{TOTAL_OPACITY}"/>'
            )
            if value:
                elements.append(f'{_bar(x, y(value), bar_width, base)} fill="{color}"/>')
            elements.append(
                f'<text x="{center:.1f}" y="{y(total) - 4:.1f}" text-anchor="middle"'
                f" {text_style}>{escape(percent(value, total, decimals=0))}</text>"
            )
    body = "\n  ".join(elements)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"'
        f' viewBox="0 0 {width} {height}" role="img">\n'
        f"  <title>{escape(title)}</title>\n  {body}\n</svg>\n"
    )

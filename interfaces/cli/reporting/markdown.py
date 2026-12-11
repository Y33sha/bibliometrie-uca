"""Mise en forme Markdown des rapports : tableaux et pourcentages."""

from collections.abc import Sequence
from datetime import date

_MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Lignes d'un tableau Markdown. Les colonnes sont alignées à droite, sauf la première."""
    numeric = "---:"
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---", *([numeric] * (len(header) - 1))]) + " |",
    ]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return lines


def percent(part: int, whole: int, *, decimals: int = 1) -> str:
    """Pourcentage avec une virgule décimale et une espace insécable avant « % ». Renvoie « – » quand `whole` est nul."""
    if not whole:
        return "–"
    return f"{100 * part / whole:.{decimals}f} %".replace(".", ",")


def long_date(day: date) -> str:
    """Date en toutes lettres : « 1er novembre 2026 », « 2 novembre 2026 »."""
    number = "1er" if day.day == 1 else str(day.day)
    return f"{number} {_MONTHS[day.month - 1]} {day.year}"


def decimal(value: float | None) -> str:
    """Nombre à deux décimales, avec une virgule décimale. Renvoie « – » pour `None`."""
    return "–" if value is None else f"{value:.2f}".replace(".", ",")

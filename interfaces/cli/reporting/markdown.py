"""Mise en forme Markdown des rapports : tableaux et pourcentages."""

from collections.abc import Sequence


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


def decimal(value: float | None) -> str:
    """Nombre à deux décimales, avec une virgule décimale. Renvoie « – » pour `None`."""
    return "–" if value is None else f"{value:.2f}".replace(".", ",")

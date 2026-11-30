"""Filiations entre structures (`structure_filiations`), d'après le cadre de référence des structures de la recherche (RNeST) : types et dates de validité qu'elles imposent."""

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from domain.errors import ValidationError


class FiliationType(StrEnum):
    """Type d'une filiation entre une structure d'origine et une structure issue. Reflet du type PostgreSQL `structure_filiation_type`."""

    SUCCESSION = "succession"
    """La structure issue poursuit une partie au moins de l'activité de la structure d'origine, fermée."""
    INTEGRATION = "integration"
    """La structure d'origine est fermée et intégrée à la structure issue, qui reste ouverte."""
    MERGER = "merger"
    """Fusion : les structures d'origine sont fermées, la structure issue est créée à la date d'effet."""
    SPIN_OFF = "spin_off"
    """Essaimage : une partie de la structure d'origine forme la structure issue. La structure d'origine reste ouverte."""
    SPLIT = "split"
    """Éclatement : la structure d'origine est fermée, plusieurs structures issues sont créées à la date d'effet."""


CLOSING_FILIATION_TYPES: frozenset[FiliationType] = frozenset(
    {FiliationType.SUCCESSION, FiliationType.INTEGRATION, FiliationType.MERGER, FiliationType.SPLIT}
)
"""Filiations qui ferment la structure d'origine la veille de la date d'effet."""

OPENING_FILIATION_TYPES: frozenset[FiliationType] = frozenset(
    {FiliationType.SUCCESSION, FiliationType.MERGER, FiliationType.SPIN_OFF, FiliationType.SPLIT}
)
"""Filiations qui ouvrent la structure issue à la date d'effet."""


@dataclass(frozen=True, slots=True)
class FiliationDates:
    """Dates de validité à écrire pour une filiation. `None` laisse la date en place."""

    origin_end: date | None
    """Fin de la structure d'origine."""
    successor_start: date | None
    """Début de la structure issue."""


def filiation_dates(
    filiation_type: FiliationType,
    effective_date: date,
    *,
    origin_id: int,
    successor_id: int,
    origin_end: date | None,
    successor_start: date | None,
) -> FiliationDates:
    """Renvoie les dates de validité imposées par la filiation aux deux structures.

    Args:
        origin_end: fin de la structure d'origine, en base.
        successor_start: début de la structure issue, en base.

    Raises:
        ValidationError: filiation d'une structure à elle-même, ou date en base différente de la date imposée.
    """
    if origin_id == successor_id:
        raise ValidationError("Une structure ne peut pas être issue d'elle-même")
    closing = effective_date - timedelta(days=1)
    if filiation_type in CLOSING_FILIATION_TYPES and origin_end not in (None, closing):
        raise ValidationError(
            f"La structure d'origine est fermée le {origin_end}, la filiation la ferme le {closing}"
        )
    if filiation_type in OPENING_FILIATION_TYPES and successor_start not in (None, effective_date):
        raise ValidationError(
            f"La structure issue ouvre le {successor_start}, la filiation l'ouvre le {effective_date}"
        )
    return FiliationDates(
        origin_end=closing
        if filiation_type in CLOSING_FILIATION_TYPES and origin_end is None
        else None,
        successor_start=effective_date
        if filiation_type in OPENING_FILIATION_TYPES and successor_start is None
        else None,
    )

"""Filiations entre structures (`structure_filiations`), d'après le cadre de référence des structures de la recherche (RNeST)."""

from enum import StrEnum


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

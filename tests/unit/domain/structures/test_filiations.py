"""Dates de validité imposées par une filiation : fermeture de la structure d'origine, ouverture de la structure issue."""

from datetime import date

import pytest

from domain.errors import ValidationError
from domain.structures.filiations import FiliationDates, FiliationType, filiation_dates

_EFFECT = date(2027, 1, 1)
_EVE = date(2026, 12, 31)


def _dates(filiation_type, *, origin_end=None, successor_start=None):
    return filiation_dates(
        filiation_type,
        _EFFECT,
        origin_id=1,
        successor_id=2,
        origin_end=origin_end,
        successor_start=successor_start,
    )


@pytest.mark.parametrize(
    ("filiation_type", "expected"),
    [
        (FiliationType.MERGER, FiliationDates(_EVE, _EFFECT)),
        (FiliationType.SUCCESSION, FiliationDates(_EVE, _EFFECT)),
        (FiliationType.SPLIT, FiliationDates(_EVE, _EFFECT)),
        (FiliationType.INTEGRATION, FiliationDates(_EVE, None)),
        (FiliationType.SPIN_OFF, FiliationDates(None, _EFFECT)),
    ],
)
def test_dates_imposees_par_le_type(filiation_type, expected):
    assert _dates(filiation_type) == expected


def test_date_deja_saisie_et_identique_laissee_en_place():
    assert _dates(FiliationType.MERGER, origin_end=_EVE, successor_start=_EFFECT) == FiliationDates(
        None, None
    )


def test_fermeture_differente_refusee():
    with pytest.raises(ValidationError, match="fermée le"):
        _dates(FiliationType.MERGER, origin_end=date(2025, 6, 30))


def test_ouverture_differente_refusee():
    with pytest.raises(ValidationError, match="ouvre le"):
        _dates(FiliationType.SPIN_OFF, successor_start=date(2028, 1, 1))


def test_structure_issue_d_elle_meme_refusee():
    with pytest.raises(ValidationError, match="elle-même"):
        filiation_dates(
            FiliationType.MERGER,
            _EFFECT,
            origin_id=1,
            successor_id=1,
            origin_end=None,
            successor_start=None,
        )

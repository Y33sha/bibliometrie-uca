from collections.abc import Collection, Sequence
from datetime import date

from infrastructure.read_models.addresses.scoped import ContributionSignature, PresencePeriod
from interfaces.cli.reporting.signature_report import (
    HOSPITAL,
    INSTITUTION,
    LABORATORY,
    Institution,
    counts,
    excluded_persons,
    mentions_shown,
)
from interfaces.cli.reporting.svg_charts import Part, year_share_panels


def _signature(
    *,
    hospital: bool = False,
    institution: bool = True,
    laboratory: bool = True,
    published: date = date(2024, 6, 15),
    last_day: date | None = None,
) -> ContributionSignature:
    return ContributionSignature(
        contribution_id=1,
        person_id=1,
        last_name="A",
        first_name="B",
        publication_id=1,
        doi=None,
        title="T",
        year=2024,
        publication_date=published,
        publication_last_day=last_day or published,
        doc_type="article",
        serial=None,
        publisher=None,
        fwci=None,
        addresses=["X"],
        structures=[],
        mentions={INSTITUTION: institution, LABORATORY: laboratory, HOSPITAL: hospital},
        publication_mentions={INSTITUTION: True},
    )


PERIODS = [
    PresencePeriod(date(2023, 3, 15), date(2024, 6, 30)),
    PresencePeriod(date(2024, 7, 1), date(2025, 3, 31)),
    PresencePeriod(date(2025, 10, 1), None),
]
"""La personne arrive au laboratoire le 15 mars 2023, y reste sans interruption jusqu'au 31 mars 2025, puis revient le 1er octobre 2025."""


def _kept(
    published: date,
    *,
    last_day: date | None = None,
    institution: bool = False,
    laboratory: bool = False,
    elsewhere: Sequence[PresencePeriod] = (),
    not_arrivals: Collection[date] = (),
) -> bool:
    return counts(
        _signature(
            institution=institution,
            laboratory=laboratory,
            published=published,
            last_day=last_day,
        ),
        PERIODS,
        elsewhere,
        not_arrivals,
    )


def test_contribution_without_mention_ignored_outside_presence_and_during_first_year_after_arrival() -> (
    None
):
    assert not _kept(date(2023, 3, 14))
    assert not _kept(date(2023, 3, 15))
    assert not _kept(date(2024, 3, 14))
    assert _kept(date(2024, 3, 15))
    assert _kept(date(2024, 7, 15))
    assert not _kept(date(2025, 6, 1))
    assert not _kept(date(2026, 1, 1))
    assert _kept(date(2026, 10, 1))
    assert not _kept(date(2025, 1, 1), last_day=date(2025, 12, 31))
    assert _kept(date(2023, 3, 15), not_arrivals={date(2023, 3, 15)})


def test_contribution_with_mention_counted_outside_presence_unless_present_in_another_laboratory() -> (
    None
):
    other_lab = [PresencePeriod(date(2025, 4, 1), date(2025, 9, 30))]

    assert _kept(date(2023, 3, 15), institution=True)
    assert _kept(date(2023, 3, 14), institution=True)
    assert not _kept(date(2025, 6, 1), institution=True, elsewhere=other_lab)
    assert _kept(date(2025, 6, 1), laboratory=True, elsewhere=other_lab)
    assert _kept(date(2025, 6, 1), laboratory=True)


def test_hospital_shown_from_ten_percent_of_contributions() -> None:
    ten_percent = [_signature(hospital=True)] + [_signature(hospital=False)] * 9
    under = [_signature(hospital=True)] + [_signature(hospital=False)] * 10

    assert mentions_shown(ten_percent) == [INSTITUTION, LABORATORY, HOSPITAL]
    assert mentions_shown(under) == [INSTITUTION, LABORATORY]


def test_institution_named_with_a_university_word() -> None:
    """Le nom sans son premier mot, précédé ou suivi d'un mot d'université, à la casse, aux accents et aux tirets près."""
    uca = Institution(1, "UCA", "Université Clermont Auvergne")

    assert uca.named_in(["Univ Clermont Auvergne, CNRS, LPCA"])
    assert uca.named_in(["CLERMONT-AUVERGNE UNIV, Inst Pascal"])
    assert uca.named_in(["LMV", "Université Clermont Auvergne"])
    assert uca.named_in(["University of Clermont Auvergne, IMoST"])
    assert uca.named_in(["Université de Clermont-Auvergne, CROC"])
    assert uca.named_in(["Clermont Auvergne INP, Université Clermont Auvergne"])
    assert not uca.named_in(["UCA, CNRS, Clermont-Ferrand"])
    assert not uca.named_in(["Univ Clermont Auvergnes"])
    assert not uca.named_in(["Clermont Auvergne INP, Institut Pascal"])
    assert not uca.named_in(["IAE Clermont Auvergne, CleRMa"])
    assert not uca.named_in(["INRAE Centre Clermont-Auvergne-Rhône-Alpes"])


def test_excluded_persons_ignore_comments(tmp_path) -> None:
    path = tmp_path / "excluded.txt"
    path.write_text(
        "12  # signe avec un autre laboratoire\n\n# commentaire\n34\n", encoding="utf-8"
    )

    assert excluded_persons(path) == {12, 34}
    assert excluded_persons(tmp_path / "absent.txt") == set()


def test_panels_label_share_above_each_non_empty_year() -> None:
    svg = year_share_panels(
        [2023, 2024, 2025],
        [10, 0, 4],
        [Part("Mention UCA", [5, 0, 4]), Part("Mention LAB", [1, 0, 0])],
        color="red",
        title="T",
    )

    assert svg.count("Mention UCA") == 1
    assert svg.count("Mention LAB") == 1
    for label in ("50 %", "100 %", "10 %", "0 %"):
        assert f">{label}<" in svg
    # Une barre grise par année non vide et par panneau ; une barre colorée par part non nulle.
    assert svg.count('fill="#a3a9b3"') == 4
    assert svg.count('fill="red"') == 3

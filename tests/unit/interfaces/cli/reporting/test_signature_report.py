from infrastructure.read_models.addresses.scoped import ContributionSignature
from interfaces.cli.reporting.signature_report import (
    HOSPITAL,
    INSTITUTION,
    LABORATORY,
    mentions_shown,
)
from interfaces.cli.reporting.svg_charts import Part, year_share_panels


def _signature(*, hospital: bool) -> ContributionSignature:
    return ContributionSignature(
        contribution_id=1,
        person_id=1,
        last_name="A",
        first_name="B",
        publication_id=1,
        doi=None,
        title="T",
        year=2024,
        doc_type="article",
        serial=None,
        publisher=None,
        fwci=None,
        addresses=["X"],
        mentions={INSTITUTION: True, LABORATORY: True, HOSPITAL: hospital},
        publication_mentions={INSTITUTION: True},
    )


def test_hospital_shown_from_ten_percent_of_contributions() -> None:
    ten_percent = [_signature(hospital=True)] + [_signature(hospital=False)] * 9
    under = [_signature(hospital=True)] + [_signature(hospital=False)] * 10

    assert mentions_shown(ten_percent) == [INSTITUTION, LABORATORY, HOSPITAL]
    assert mentions_shown(under) == [INSTITUTION, LABORATORY]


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

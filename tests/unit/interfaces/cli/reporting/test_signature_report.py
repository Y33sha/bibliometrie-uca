from infrastructure.read_models.addresses.scoped import ContributionSignature
from interfaces.cli.reporting.signature_report import (
    HOSPITAL,
    INSTITUTION,
    LABORATORY,
    Institution,
    excluded_persons,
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


def test_institution_named_without_its_first_word() -> None:
    """Le nom vaut sans son premier mot, à la casse, aux accents et aux tirets près, et en mots entiers."""
    uca = Institution(1, "UCA", "Université Clermont Auvergne")

    assert uca.named_in(["Univ Clermont Auvergne, CNRS, LPCA"])
    assert uca.named_in(["CLERMONT-AUVERGNE UNIV, Inst Pascal"])
    assert uca.named_in(["LMV", "Université Clermont Auvergne"])
    assert not uca.named_in(["UCA, CNRS, Clermont-Ferrand"])
    assert not uca.named_in(["Univ Clermont Auvergnes"])


def test_institution_named_apart_from_other_names() -> None:
    """Les noms d'autres structures sont retirés avant la recherche du nom de l'établissement."""
    uca = Institution(
        1,
        "UCA",
        "Université Clermont Auvergne",
        other_names=("clermont auvergne inp", "iae clermont auvergne"),
    )

    assert not uca.named_in(["Clermont Auvergne INP, Institut Pascal"])
    assert not uca.named_in(["IAE Clermont Auvergne, CleRMa"])
    assert uca.named_in(["Clermont Auvergne INP, Université Clermont Auvergne"])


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

"""Tests du type d'une publication en série d'après ses indices (`domain.serials.type_decision`)."""

from domain.serials.containers import SerialDocument
from domain.serials.serial import SerialType
from domain.serials.type_decision import SerialFacts, TypeEvidence, decide_serial_type


def _docs(*records: tuple[int, str, str | None]) -> tuple[SerialDocument, ...]:
    """Documents `(publication, source, type brut)`, un enregistrement source par document."""
    return tuple(SerialDocument(i, p, s, t) for i, (p, s, t) in enumerate(records, 1))


def _facts(
    title: str = "Revue",
    *,
    has_issn: bool = True,
    openalex_type: str | None = None,
    documents: tuple[SerialDocument, ...] = (),
    in_doaj: bool = False,
    volumes: tuple[bool, ...] = (),
) -> SerialFacts:
    return SerialFacts(
        title=title,
        has_issn=has_issn,
        openalex_type=openalex_type,
        documents=documents,
        in_doaj=in_doaj,
        volumes=volumes,
    )


_CONFERENCE_PUBLICATIONS = _docs(
    (1, "openalex", "conference-paper"),
    (1, "crossref", "book-chapter"),
    (2, "wos", "Proceedings Paper"),
    (2, "crossref", "book-chapter"),
    (3, "openalex", "conference-paper"),
    (4, "crossref", "book-chapter"),
)
"""Quatre publications, dont trois de congrès."""


def test_type_journal_d_openalex_l_emporte_sur_les_documents_de_congres():
    """Cas réel : Australian Veterinary Journal, typée recueil d'actes sur deux dépôts de congrès."""
    facts = _facts(
        "Australian Veterinary Journal",
        openalex_type="journal",
        documents=_docs(
            (1, "crossref", "journal-article"),
            (1, "openalex", "conference-abstract"),
            (2, "hal", "PROCEEDINGS"),
            (2, "scanr", "proceedings"),
        ),
    )
    assert decide_serial_type(facts) == (SerialType.JOURNAL, TypeEvidence.OPENALEX)


def test_type_conference_d_openalex_l_emporte_sur_les_articles():
    """Cas réel : E3S Web of Conferences, dont Crossref type les communications en articles."""
    facts = _facts(
        "E3S web of conferences",
        openalex_type="conference",
        documents=_docs((1, "crossref", "journal-article"), (2, "crossref", "journal-article")),
        in_doaj=True,
    )
    assert decide_serial_type(facts) == (SerialType.PROCEEDINGS, TypeEvidence.OPENALEX)


def test_publications_de_congres_l_emportent_sur_le_type_book_series_d_openalex():
    """Cas réel : Lecture Notes in Computer Science, collection d'ouvrages pour OpenAlex."""
    facts = _facts(
        "Lecture notes in computer science",
        openalex_type="book series",
        documents=_CONFERENCE_PUBLICATIONS,
    )
    assert decide_serial_type(facts) == (
        SerialType.PROCEEDINGS,
        TypeEvidence.CONFERENCE_PUBLICATIONS,
    )


def test_type_book_series_d_openalex_sans_majorite_de_congres():
    """Cas réel : Methods in Molecular Biology, faite de chapitres."""
    facts = _facts(
        "Methods in molecular biology",
        openalex_type="book series",
        documents=_docs((1, "crossref", "book-chapter"), (2, "openalex", "book-chapter")),
    )
    assert decide_serial_type(facts) == (SerialType.BOOK_SERIES, TypeEvidence.OPENALEX)


def test_majorite_de_congres_sous_le_seuil_sans_effet():
    """Cas réel : European Conference on Mobile Robots, deux articles de congrès WoS, absente d'OpenAlex."""
    facts = _facts(
        "European Conference on Mobile Robots",
        has_issn=False,
        documents=_docs((1, "wos", "Proceedings Paper"), (2, "wos", "Proceedings Paper")),
    )
    assert decide_serial_type(facts) == (SerialType.UNKNOWN, TypeEvidence.NONE)


def test_titre_date_sans_issn_l_emporte_sur_openalex():
    facts = _facts("NuFACT 2022", has_issn=False, openalex_type="journal")
    assert decide_serial_type(facts) == (SerialType.PROCEEDINGS, TypeEvidence.DATED_TITLE)


def test_titre_d_actes_sans_issn():
    facts = _facts(
        "Proceedings of the Thirtieth International Joint Conference on Artificial Intelligence",
        has_issn=False,
    )
    assert decide_serial_type(facts) == (SerialType.PROCEEDINGS, TypeEvidence.PROCEEDINGS_TITLE)


def test_majorite_d_articles():
    facts = _facts(documents=_docs((1, "hal", "ART"), (2, "crossref", "journal-article")))
    assert decide_serial_type(facts) == (SerialType.JOURNAL, TypeEvidence.ARTICLES)


def test_presence_dans_le_doaj():
    assert decide_serial_type(_facts(in_doaj=True)) == (SerialType.JOURNAL, TypeEvidence.DOAJ)


def test_serie_sans_issn_de_volumes_d_actes():
    facts = _facts("NuFACT", has_issn=False, volumes=(True, True))
    assert decide_serial_type(facts) == (SerialType.PROCEEDINGS, TypeEvidence.VOLUMES)


def test_serie_sans_issn_de_volumes_mixtes():
    facts = _facts("Lecture notes", has_issn=False, volumes=(True, False))
    assert decide_serial_type(facts) == (SerialType.BOOK_SERIES, TypeEvidence.VOLUMES)


def test_volumes_d_une_revue_a_issn_sans_effet():
    assert decide_serial_type(_facts(volumes=(True,))) == (SerialType.UNKNOWN, TypeEvidence.NONE)


def test_sans_indice_type_inconnu():
    """Cas réel : revue créée avec le type `journal` par défaut, sans enregistrement source ni source OpenAlex."""
    assert decide_serial_type(_facts("Angewandte Chemie")) == (
        SerialType.UNKNOWN,
        TypeEvidence.NONE,
    )

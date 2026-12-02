"""Identifiant cité qui désigne un autre document : choix des paires candidates, signaux de documents distincts, DOI du document corrigé. Les cas viennent de la revue des paires du chantier."""

from dataclasses import replace

from domain.source_records.metadata_correction.misplaced_identifier import (
    DistinctDocumentSignal,
    IssuerRecord,
    corrected_document_doi,
    distant_titles,
    distinct_document_signals,
    is_candidate,
    page_span,
)


def _record(title: str, **kwargs) -> IssuerRecord:
    defaults = {
        "id": 1,
        "source": "hal",
        "source_id": "hal-1",
        "titles": (title,),
        "doc_type": "article",
    }
    return IssuerRecord(**{**defaults, **kwargs})


_FRENCH = _record(
    "automesure tensionnelle et autotitration medicamenteuse dans l hypertension arterielle"
)
_ENGLISH = _record("home blood pressure monitoring and drug self titration in hypertension", id=2)


class TestPageSpan:
    def test_range(self):
        assert page_span("58", "65") == (58, 65)

    def test_single_number_is_absent(self):
        assert page_span("610", None) is None

    def test_zero_is_absent(self):
        assert page_span("0", "0") is None

    def test_non_numeric_is_absent(self):
        assert page_span("S40", "S51") is None

    def test_inverted_is_absent(self):
        assert page_span("65", "58") is None


class TestIsCandidate:
    def test_translation_is_candidate(self):
        assert is_candidate(_FRENCH, _ENGLISH)

    def test_close_titles_are_not_candidate(self):
        assert not is_candidate(_FRENCH, replace(_FRENCH, id=2))

    def test_thesis_title_of_another_language_is_not_candidate(self):
        thesis = _record(
            "precise localization in 3d prior map for autonomous driving",
            source="theses",
            titles=(
                "precise localization in 3d prior map for autonomous driving",
                "localisation d un vehicule autonome a partir d une carte a priori de points 3d",
            ),
        )
        aggregator = _record(
            "localisation d un vehicule autonome a partir d une carte a priori de points 3d", id=2
        )
        assert not is_candidate(aggregator, thesis)

    def test_generic_title_is_out_of_comparison(self):
        assert not is_candidate(_record("oup accepted manuscript"), _ENGLISH)

    def test_title_reduced_to_doi_is_out_of_comparison(self):
        assert not is_candidate(_record("10 1016 s1283 0860 20 44800 6"), _ENGLISH)

    def test_book_facing_a_chapter_of_close_title_is_candidate(self):
        book = _record(
            "les chemins de saint jacques a l epreuve des temps", source="crossref", doc_type="book"
        )
        paper = _record(
            "les chemins de saint jacques dans les pyrenees atlantiques des modes de gestion",
            id=2,
            doc_type="conference_paper",
        )
        assert is_candidate(paper, book)

    def test_container_and_content_of_the_same_title_are_not_candidate(self):
        book = _record(
            "ce que la musique fait a l hypnose une relation spectaculaire au xixe siecle",
            doc_type="book",
        )
        article = _record(
            "ce que la musique fait a l hypnose une relation spectaculaire au xix e siecle",
            id=2,
            source="crossref",
        )
        assert not is_candidate(article, book)

    def test_container_and_content_of_the_same_title_with_a_typo_are_not_candidate(self):
        proceedings = _record(
            "modelisation des assemblages poteau poutre par platine d about et raidisseurs",
            source="datacite",
            doc_type="proceedings",
        )
        paper = _record(
            "modelisation des assemblages poteau poutre par platine d aout et raidisseurs",
            id=2,
            doc_type="conference_paper",
        )
        assert not is_candidate(proceedings, paper)

    def test_erratum_facing_the_corrected_article_is_candidate(self):
        erratum = _record(
            "author correction an enhanced view on the mediterranean sea crust",
            source="crossref",
            doc_type="erratum",
        )
        article = _record("an enhanced view on the mediterranean sea crust", id=2)
        assert is_candidate(article, erratum)

    def test_erratum_deposited_under_another_type_is_not_candidate(self):
        erratum = _record(
            "erratum to search for single top quark production",
            source="crossref",
            doc_type="erratum",
        )
        deposit = _record(
            "erratum to search for single top quark production",
            id=2,
            source="datacite",
            doc_type="dataset",
        )
        assert not is_candidate(deposit, erratum)


class TestDistinctDocumentSignals:
    def test_same_first_page_is_the_same_document(self):
        french = replace(_FRENCH, pages=(58, 65), author_names=frozenset({"vorilhon", "cambon"}))
        english = replace(_ENGLISH, pages=(58, 64), author_names=frozenset({"vorilhon"}))
        assert distinct_document_signals(french, english) == []

    def test_same_first_page_without_common_author(self):
        """Dépôt HAL au DOI d'un autre document, avec la pagination recopiée de ce DOI."""
        article = replace(_FRENCH, pages=(109, 110), author_names=frozenset({"martin"}))
        deposit = replace(_ENGLISH, pages=(109, 110), author_names=frozenset({"dupont"}))
        assert distinct_document_signals(article, deposit) == [
            DistinctDocumentSignal.NO_COMMON_AUTHOR
        ]

    def test_container_title_overrides_the_same_first_page(self):
        rubric = _record("recensions", source="crossref", doc_type="book_review", pages=(103, 110))
        review = _record(
            "bachelard et canguilhem cahiers gaston bachelard",
            id=2,
            doc_type="book_review",
            pages=(103, 107),
        )
        assert distinct_document_signals(rubric, review) == [DistinctDocumentSignal.CONTAINER_TITLE]

    def test_disjoint_pages(self):
        older = _record("un modele d analyse de l activite des enseignants", pages=(47, 69))
        newer = _record(
            "associer chercheurs et praticiens a la conception d outils didactiques",
            id=2,
            pages=(135, 142),
        )
        assert distinct_document_signals(older, newer) == [DistinctDocumentSignal.DISJOINT_PAGES]

    def test_non_text_datacite_type_facing_an_article(self):
        facility = _record(
            "forages ruminants environment facility",
            source="datacite",
            source_id="10.15454/1.557",
            raw_doc_type="Service",
            doc_type="other",
        )
        assert distinct_document_signals(facility, _ENGLISH) == [
            DistinctDocumentSignal.NON_TEXT_DATACITE_TYPE
        ]

    def test_non_text_datacite_type_facing_a_software(self):
        software = _record(
            "saref pipeline",
            source="datacite",
            source_id="10.5281/zenodo.1",
            raw_doc_type="Software",
            doc_type="software",
        )
        hal_software = _record("micropython urdflib", id=2, doc_type="software")
        assert distinct_document_signals(software, hal_software) == []

    def test_garnier_page_outside_the_facing_pagination(self):
        rubric = _record(
            "comptes rendus de lecture du volume",
            source="datacite",
            source_id="10.48611/isbn.978-2-406-14563-9.p.0171",
            doc_type="book_review",
        )
        review = _record(
            "tragedy and nation in the age of napoleon",
            id=2,
            doc_type="book_review",
            pages=(183, 185),
        )
        assert distinct_document_signals(rubric, review) == [DistinctDocumentSignal.GARNIER_PAGE]

    def test_garnier_page_inside_the_facing_pagination(self):
        editorial = _record(
            "editorial",
            source="datacite",
            source_id="10.15122/isbn.978-2-406-08066-4.p.0013",
            doc_type="other",
        )
        presentation = _record(
            "presentation de la base philosophie clandestine", id=2, pages=(10, 16)
        )
        assert distinct_document_signals(editorial, presentation) == []

    def test_garnier_volume_facing_an_article(self):
        volume = _record(
            "constellation cendrars 2022 n 6",
            source="datacite",
            source_id="10.48611/isbn.978-2-406-14080-1",
            doc_type="book",
        )
        article = _record("l aventure editoriale de l homme foudroye", id=2, doc_type="article")
        assert DistinctDocumentSignal.GARNIER_VOLUME in distinct_document_signals(volume, article)

    def test_container_type_facing_a_content_type(self):
        book = _record(
            "advances in mechanism and machine science", source="crossref", doc_type="book"
        )
        paper = _record(
            "kinematic analysis and design optimization of a parallel manipulator",
            id=2,
            doc_type="conference_paper",
        )
        assert distinct_document_signals(paper, book) == [DistinctDocumentSignal.CONTAINER_TYPE]

    def test_book_facing_a_chapter_typed_other(self):
        book = _record(
            "arithmetic geometry cryptography and coding theory", source="crossref", doc_type="book"
        )
        chapter = _record(
            "sato tate groups of abelian threefolds", id=2, source="crossref", doc_type="other"
        )
        assert distinct_document_signals(chapter, book) == [DistinctDocumentSignal.CONTAINER_TYPE]

    def test_doi_container_overrides_the_same_first_page(self):
        """Dépôt HAL d'une communication au DOI du volume d'actes, avec la pagination recopiée de ce DOI."""
        proceedings = _record(
            "63rd international congress of meat science and technology",
            source="crossref",
            doc_type="proceedings",
            pages=(1, 250),
            author_names=frozenset({"boissy"}),
        )
        paper = _record(
            "biomarkers of tenderness and intramuscular fat in five muscles",
            id=2,
            doc_type="conference_paper",
            pages=(1, 250),
            author_names=frozenset({"boissy"}),
        )
        assert distinct_document_signals(paper, proceedings) == [
            DistinctDocumentSignal.CONTAINER_TYPE
        ]

    def test_hal_container_with_the_same_first_page_is_the_same_document(self):
        """Dépôt HAL typé ouvrage d'un article, à la même pagination."""
        deposit = _record(
            "vins vignobles et viticultures atlantiques", doc_type="book", pages=(7, 19)
        )
        article = _record(
            "introduction vins vignobles et viticultures atlantiques",
            id=2,
            source="crossref",
            pages=(7, 19),
        )
        assert distinct_document_signals(deposit, article) == []

    def test_erratum_facing_the_corrected_article(self):
        erratum = _record(
            "author correction an enhanced view on the mediterranean sea crust",
            source="crossref",
            doc_type="erratum",
        )
        article = _record("an enhanced view on the mediterranean sea crust", id=2)
        assert distinct_document_signals(article, erratum) == [DistinctDocumentSignal.NOTICE]

    def test_journal_issue_facing_an_issue_typed_other(self):
        issue = _record("language and enaction issues", doc_type="journal_issue")
        datacite = _record(
            "signifiances vol 1 no 2",
            id=2,
            source="datacite",
            source_id="10.18145/x",
            doc_type="other",
        )
        assert distinct_document_signals(issue, datacite) == []

    def test_peer_review(self):
        reply = _record("reply on rc1", source="crossref", doc_type="peer_review")
        preprint = _record(
            "climatic weather and socio economic conditions", id=2, doc_type="preprint"
        )
        assert distinct_document_signals(reply, preprint) == [DistinctDocumentSignal.PEER_REVIEW]

    def test_no_common_author(self):
        cited = replace(_FRENCH, author_names=frozenset({"hofer", "brasselet"}))
        own = replace(_ENGLISH, author_names=frozenset({"dupraz", "zomer"}))
        assert distinct_document_signals(cited, own) == [DistinctDocumentSignal.NO_COMMON_AUTHOR]

    def test_authors_unknown_on_one_side(self):
        own = replace(_ENGLISH, author_names=frozenset({"dupraz", "zomer"}))
        assert distinct_document_signals(_FRENCH, own) == []


class TestDistantTitles:
    def test_translation(self):
        assert distant_titles(_FRENCH.titles[0], _ENGLISH.titles[0])

    def test_shared_words_of_the_shorter_title(self):
        assert not distant_titles(
            "test of lepton universality", "addendum test of lepton universality"
        )

    def test_title_without_retained_word(self):
        assert not distant_titles("a b", _ENGLISH.titles[0])


_ADDENDUM = _record(
    "addendum test of lepton universality",
    source="crossref",
    source_id="10.1038/s41567-023-02095-3",
    doc_type="erratum",
    corrected_doi="10.1038/s41567-021-01478-8",
)


class TestCorrectedDocumentDoi:
    """Cas réel : le dépôt HAL de l'article porte le DOI de l'addendum, qui déclare corriger l'article."""

    def test_deposit_of_the_corrected_article(self):
        article = _record("test of lepton universality", id=2)
        signals = distinct_document_signals(_ADDENDUM, article)
        assert corrected_document_doi(_ADDENDUM, article, signals) == "10.1038/s41567-021-01478-8"

    def test_deposit_of_another_article(self):
        """Cas réel : le dépôt HAL d'un article porte le DOI du corrigendum d'un autre article."""
        other = _record(
            "impact of antenatal corticosteroids on head circumference of full term newborns", id=2
        )
        signals = distinct_document_signals(_ADDENDUM, other)
        assert corrected_document_doi(_ADDENDUM, other, signals) is None

    def test_notice_on_the_holder_side(self):
        """L'enregistrement source de l'avis perd l'identifiant HAL de l'article, sans ajout."""
        article = _record("test of lepton universality", id=2)
        signals = distinct_document_signals(article, _ADDENDUM)
        assert corrected_document_doi(article, _ADDENDUM, signals) is None

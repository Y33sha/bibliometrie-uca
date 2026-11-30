"""Métadonnées d'une publication agrégées depuis ses enregistrements sources (`domain.publications.aggregation`)."""

import pytest

from domain.documents.dates import PublicationDate, date_from_parts
from domain.documents.identifiers import DOI
from domain.publications.aggregation import (
    _arbitrate_doc_type_with_article_subtype,
    assign_publisher,
    refresh_from_sources,
)
from domain.publications.publication import Publication
from domain.source_records.keys import DoiKeys
from domain.source_records.source_record import SourceRecord


def _source_record(**overrides) -> SourceRecord:
    defaults = {
        "id": 1,
        "source": "datacite",
        "source_id": "s",
        "title": "Titre",
        "publication_year": 2020,
        "publication_date": PublicationDate.of_year(2020),
        "doc_type": "dataset",
        "doi": "10.9001/set",
        "serial_id": None,
        "monograph_id": None,
        "container_title": None,
        "language": None,
        "abstract": None,
        "countries": (),
        "keywords": (),
        "urls": (),
        "biblio": None,
        "source_extras": None,
    }
    defaults.update(overrides)
    doi = defaults.pop("doi")
    defaults["dois"] = DoiKeys(frozenset({doi} if doi else ()))
    return SourceRecord(**defaults)  # type: ignore[arg-type]


def _publication() -> Publication:
    return Publication(id=10, title="obsolète", publication_year=2020)


_PRIORITY = ("openalex", "datacite")


def test_source_priority_decides_the_title_and_lists_are_merged():
    first = _source_record(id=1, source="datacite", title="Jeu de données", keywords=("blé",))
    second = _source_record(id=2, source="openalex", title="Données", keywords=("orge",))

    publication = _publication()
    refresh_from_sources(publication, [first, second], source_priority=_PRIORITY)
    assert publication.title == "Données"
    assert set(publication.keywords) == {"blé", "orge"}


def test_le_doi_d_un_serveur_de_preprints_cede_au_doi_de_la_version_publiee():
    preprint = _source_record(id=1, source="datacite", doc_type="preprint", doi="10.48550/arxiv.1")
    article = _source_record(id=2, source="openalex", doc_type="article", doi="10.1016/article")

    publication = _publication()
    refresh_from_sources(publication, [preprint, article], source_priority=_PRIORITY)
    assert publication.doi == DOI("10.1016/article")


def test_une_publication_sans_autre_doi_garde_celui_de_son_serveur_de_preprints():
    preprint = _source_record(id=1, source="datacite", doc_type="preprint", doi="10.48550/arxiv.1")

    publication = _publication()
    refresh_from_sources(publication, [preprint], source_priority=_PRIORITY)
    assert publication.doi == DOI("10.48550/arxiv.1")


def test_entre_plusieurs_dois_de_depot_la_publication_prend_celui_de_la_source_prioritaire():
    """Le preprint arXiv et le preprint SSRN décrivent le même document. Aucun DOI d'éditeur : la publication prend le DOI de dépôt de la source prioritaire."""
    arxiv = _source_record(id=1, source="datacite", doc_type="preprint", doi="10.48550/arxiv.1")
    ssrn = _source_record(id=2, source="openalex", doc_type="preprint", doi="10.2139/ssrn.1")

    publication = _publication()
    refresh_from_sources(publication, [arxiv, ssrn], source_priority=_PRIORITY)
    assert publication.doi == DOI("10.2139/ssrn.1")


def test_les_enregistrements_preprint_passent_apres_la_version_publiee():
    """Le DOI de la publication est celui de l'article : le preprint DataCite, prioritaire par sa source, passe après l'article pour le type, le titre et la date."""
    preprint = _source_record(
        id=1,
        source="datacite",
        doc_type="preprint",
        doi="10.48550/arxiv.1",
        title="Titre du preprint",
        publication_date=PublicationDate.of_year(2021),
    )
    article = _source_record(
        id=2,
        source="openalex",
        doc_type="article",
        doi="10.1016/article",
        title="Titre de l'article",
        publication_date=PublicationDate.of_year(2023),
    )

    publication = _publication()
    refresh_from_sources(publication, [preprint, article], source_priority=("datacite", "openalex"))
    assert (publication.doc_type, publication.title, publication.publication_year) == (
        "article",
        "Titre de l'article",
        2023,
    )


def test_une_publication_au_doi_de_serveur_de_preprints_garde_l_ordre_des_sources():
    preprint = _source_record(id=1, source="datacite", doc_type="preprint", doi="10.48550/arxiv.1")
    article = _source_record(id=2, source="openalex", doc_type="article", doi=None)

    publication = _publication()
    refresh_from_sources(publication, [preprint, article], source_priority=("datacite", "openalex"))
    assert publication.doc_type == "preprint"


@pytest.mark.parametrize(
    ("doc_type", "container"),
    [
        ("article", {"serial_id": 7}),
        ("conference_paper", {"serial_id": 8}),
        ("book_chapter", {"monograph_id": 9}),
    ],
)
def test_le_conteneur_d_un_depot_publie_fait_passer_le_preprint_apres(doc_type, container):
    """Le dépôt HAL dans une revue, des actes ou un ouvrage donne son type à la publication au DOI arXiv."""
    preprint = _source_record(id=1, source="datacite", doc_type="preprint", doi="10.48550/arxiv.1")
    deposit = _source_record(id=2, source="hal", doc_type=doc_type, doi=None, **container)

    publication = _publication()
    refresh_from_sources(publication, [preprint, deposit], source_priority=("datacite", "hal"))
    assert (publication.doi, publication.doc_type) == (DOI("10.48550/arxiv.1"), doc_type)


def test_la_revue_d_un_enregistrement_preprint_laisse_le_preprint_en_tete():
    """Seul le conteneur d'un enregistrement source typé autrement que preprint compte."""
    preprint = _source_record(
        id=1, source="datacite", doc_type="preprint", doi="10.48550/arxiv.1", serial_id=7
    )
    work = _source_record(id=2, source="openalex", doc_type="article", doi=None)

    publication = _publication()
    refresh_from_sources(publication, [preprint, work], source_priority=("datacite", "openalex"))
    assert (publication.doc_type, publication.serial_id) == ("preprint", 7)


def test_le_preprint_passe_apres_other_d_un_agregateur_donne_son_type():
    """Cas réel (10.1002/essoar.10500878.1) : le DOI du preprint compte comme version publiée, et les enregistrements sources preprint passent après le `other` de scanR. Le type d'un agrégateur ne l'emporte pas sur le preprint de Crossref."""
    crossref = _source_record(
        id=1, source="crossref", doc_type="preprint", doi="10.1002/essoar.10500878.1"
    )
    scanr = _source_record(id=2, source="scanr", doc_type="other", doi="10.1002/essoar.10500878.1")

    publication = _publication()
    refresh_from_sources(publication, [crossref, scanr], source_priority=("crossref", "scanr"))
    assert publication.doc_type == "preprint"


def test_une_source_sans_doc_type_laisse_la_suivante_le_donner():
    """Le type de document vient de la première source qui en donne un."""
    muette = _source_record(id=1, source="openalex", doc_type=None)
    parlante = _source_record(id=2, source="datacite", doc_type="dataset")

    publication = _publication()
    refresh_from_sources(publication, [muette, parlante], source_priority=_PRIORITY)
    assert publication.doc_type == "dataset"


def test_un_sous_type_d_article_prime_sur_l_article_generique():
    """Une source sans type, placée en tête, n'interrompt pas la recherche du sous-type."""
    muette = _source_record(id=1, source="openalex", doc_type=None)
    generique = _source_record(id=2, source="crossref", doc_type="article")
    precise = _source_record(id=3, source="datacite", doc_type="review")

    publication = _publication()
    refresh_from_sources(
        publication,
        [muette, generique, precise],
        source_priority=("openalex", "crossref", "datacite"),
    )
    assert publication.doc_type == "review"


def test_sans_source_l_agregation_est_refusee():
    with pytest.raises(ValueError, match=r"requiert au moins un enregistrement source"):
        refresh_from_sources(_publication(), [], source_priority=_PRIORITY)


class TestOrdreDesSources:
    def test_la_priorite_ordonne_des_sources_recues_dans_le_desordre(self):
        datacite = _source_record(id=1, source="datacite", title="Titre DataCite")
        openalex = _source_record(id=2, source="openalex", title="Titre OpenAlex")

        publication = _publication()
        refresh_from_sources(publication, [datacite, openalex], source_priority=_PRIORITY)
        assert publication.title == "Titre OpenAlex"

    def test_une_source_hors_priorite_passe_apres_les_sources_classees(self):
        inconnue = _source_record(id=1, source="wos", title="Titre WoS")
        classee = _source_record(id=2, source="datacite", title="Titre DataCite")

        publication = _publication()
        refresh_from_sources(publication, [inconnue, classee], source_priority=_PRIORITY)
        assert publication.title == "Titre DataCite"


class TestChampsAgreges:
    def test_chaque_champ_vient_de_la_source(self):
        source = _source_record(
            title="Blé <i>durum</i>",
            publication_year=2021,
            publication_date=date_from_parts(2021, 3),
            doi="10.1234/ABC",
            serial_id=7,
            monograph_id=9,
            container_title="Revue d'agronomie",
            language="fr",
            countries=("FR",),
            biblio={"volume": "3"},
            source_extras={"source_title": "Actes du colloque"},
        )

        publication = _publication()
        refresh_from_sources(publication, [source], source_priority=_PRIORITY)
        assert publication.title_normalized == "ble durum"
        assert publication.publication_year == 2021
        assert publication.publication_date == date_from_parts(2021, 3)
        assert publication.doi == DOI("10.1234/abc")
        assert publication.serial_id == 7
        assert publication.monograph_id == 9
        assert publication.container_title == "Revue d'agronomie"
        assert publication.language == "fr"
        assert publication.countries == ("FR",)
        assert publication.biblio == {"volume": "3"}
        assert publication.source_extras == {"source_title": "Actes du colloque"}

    def test_les_mots_cles_sont_dedoublonnes_sans_egard_a_la_casse(self):
        premiere = _source_record(id=1, source="openalex", keywords=("Blé",))
        seconde = _source_record(id=2, source="datacite", keywords=("blé", "maïs"))

        publication = _publication()
        refresh_from_sources(publication, [premiere, seconde], source_priority=_PRIORITY)
        assert publication.keywords == ("Blé", "maïs")

    def test_les_jsonb_fusionnent_par_cle_au_profit_de_la_source_prioritaire(self):
        premiere = _source_record(id=1, source="openalex", biblio={"volume": "3", "issue": "1"})
        seconde = _source_record(id=2, source="datacite", biblio={"volume": "4", "pages": "5-9"})

        publication = _publication()
        refresh_from_sources(publication, [premiere, seconde], source_priority=_PRIORITY)
        assert publication.biblio == {"volume": "3", "issue": "1", "pages": "5-9"}


class TestLicences:
    """Licence de la version éditeur par ordre de source, DataCite en tête pour un jeu de données ; licence du dépôt par HAL."""

    _ORDRE = ("hal", "openalex", "scanr", "crossref", "datacite")

    def test_crossref_avant_openalex_pour_un_article(self):
        sources = [
            _source_record(id=1, source="openalex", doc_type="article", license="cc-by-nc"),
            _source_record(id=2, source="crossref", doc_type="article", license="cc-by"),
            _source_record(
                id=3, source="hal", doc_type="article", license="repository-distribution"
            ),
        ]
        publication = _publication()
        refresh_from_sources(publication, sources, source_priority=self._ORDRE)
        assert (publication.license, publication.deposit_license) == (
            "cc-by",
            "repository-distribution",
        )

    def test_source_sans_licence_passee(self):
        sources = [
            _source_record(id=1, source="crossref", doc_type="article", license=None),
            _source_record(id=2, source="scanr", doc_type="article", license="cc-by-sa"),
        ]
        publication = _publication()
        refresh_from_sources(publication, sources, source_priority=self._ORDRE)
        assert (publication.license, publication.deposit_license) == ("cc-by-sa", None)

    def test_datacite_en_tete_pour_un_jeu_de_donnees(self):
        sources = [
            _source_record(id=1, source="openalex", doc_type="dataset", license="other-oa"),
            _source_record(id=2, source="datacite", doc_type="dataset", license="public-domain"),
        ]
        publication = _publication()
        refresh_from_sources(publication, sources, source_priority=self._ORDRE)
        assert publication.license == "public-domain"


class TestIndicateursDeCitation:
    """Indicateurs du premier enregistrement source OpenAlex dans l'ordre d'arbitrage."""

    _ORDRE = ("crossref", "openalex")

    def test_ceux_d_openalex_meme_apres_une_source_prioritaire(self):
        sources = [
            _source_record(id=1, source="crossref", impact={"cited_by_count": 50}),
            _source_record(id=2, source="openalex", impact={"cited_by_count": 30, "fwci": 1.2}),
        ]
        publication = _publication()
        refresh_from_sources(publication, sources, source_priority=self._ORDRE)
        assert publication.impact == {"cited_by_count": 30, "fwci": 1.2}

    def test_ceux_de_la_version_publiee_avant_le_preprint(self):
        sources = [
            _source_record(
                id=1,
                source="openalex",
                doc_type="preprint",
                doi="10.48550/arxiv.1",
                impact={"cited_by_count": 3},
            ),
            _source_record(
                id=2,
                source="openalex",
                doc_type="article",
                doi="10.1016/article",
                impact={"cited_by_count": 40, "fwci": 2.1},
            ),
        ]
        publication = _publication()
        refresh_from_sources(publication, sources, source_priority=self._ORDRE)
        assert publication.impact == {"cited_by_count": 40, "fwci": 2.1}

    def test_sans_enregistrement_openalex_aucun_indicateur(self):
        sources = [_source_record(id=1, source="crossref", impact={"cited_by_count": 50})]
        publication = _publication()
        publication.impact = {"cited_by_count": 12}
        refresh_from_sources(publication, sources, source_priority=self._ORDRE)
        assert publication.impact is None


class TestCollectionDeLaMonographie:
    def test_publication_sans_revue_prend_la_collection_de_sa_monographie(self):
        publication = _publication()
        refresh_from_sources(
            publication,
            [_source_record(monograph_id=9)],
            source_priority=_PRIORITY,
            monograph_serials={9: 7},
        )
        assert (publication.monograph_id, publication.serial_id) == (9, 7)

    def test_revue_d_une_source_passe_avant_la_collection(self):
        publication = _publication()
        refresh_from_sources(
            publication,
            [_source_record(monograph_id=9, serial_id=3)],
            source_priority=_PRIORITY,
            monograph_serials={9: 7},
        )
        assert publication.serial_id == 3


class TestAssignPublisher:
    """`assign_publisher` : titulaire du préfixe du DOI Crossref, à défaut éditeur des enregistrements sources."""

    _ORDRE = ("crossref", "hal", "openalex")

    def _publication(self, doc_type: str, doi: str | None = "10.1017/abc") -> Publication:
        return Publication(
            id=10,
            title="t",
            publication_year=2020,
            doc_type=doc_type,
            doi=DOI(doi) if doi else None,
        )

    def test_le_titulaire_du_prefixe_l_emporte_sur_les_sources(self):
        publication = self._publication("article")
        sources = [_source_record(id=1, source="crossref", publisher_id=7)]
        assign_publisher(
            publication, sources, source_priority=self._ORDRE, prefix_publishers={"10.1017": 3}
        )
        assert publication.publisher_id == 3

    def test_a_defaut_le_premier_editeur_dans_l_ordre_des_sources(self):
        publication = self._publication("article", doi=None)
        sources = [
            _source_record(id=1, source="openalex", publisher_id=9),
            _source_record(id=2, source="hal", publisher_id=None),
            _source_record(id=3, source="crossref", publisher_id=7),
        ]
        assign_publisher(publication, sources, source_priority=self._ORDRE)
        assert publication.publisher_id == 7

    def test_une_production_hebergee_n_a_pas_d_editeur(self):
        publication = self._publication("preprint")
        sources = [_source_record(id=1, source="crossref", publisher_id=7)]
        assign_publisher(
            publication, sources, source_priority=self._ORDRE, prefix_publishers={"10.1017": 3}
        )
        assert publication.publisher_id is None

    def test_l_editeur_d_un_preprint_cede_a_celui_de_la_version_publiee(self):
        """L'article a un DOI hors des serveurs de preprints : l'éditeur du dépôt HAL du preprint passe après celui du work OpenAlex de l'article."""
        publication = self._publication("article", doi="10.1/article")
        sources = [
            _source_record(id=1, source="hal", doc_type="preprint", publisher_id=8),
            _source_record(id=2, source="openalex", doc_type="article", publisher_id=9),
        ]
        assign_publisher(publication, sources, source_priority=self._ORDRE)
        assert publication.publisher_id == 9

    def test_le_prefixe_d_une_plateforme_d_editeurs_cede_a_l_editeur_des_sources(self):
        """Cairn (10.3917) est titulaire du préfixe et nommé par Crossref : l'éditeur vient de HAL."""
        publication = self._publication("article", doi="10.3917/mult.086.0194")
        sources = [
            _source_record(id=1, source="crossref", publisher_id=3),
            _source_record(id=2, source="hal", publisher_id=8),
        ]
        assign_publisher(
            publication, sources, source_priority=self._ORDRE, prefix_publishers={"10.3917": 3}
        )
        assert publication.publisher_id == 8


class TestArbitrageDuSousTypeDArticle:
    """`_arbitrate_doc_type_with_article_subtype` opère sur des types déjà traduits dans le référentiel, dans l'ordre de priorité des sources."""

    @staticmethod
    def _arbitrate(*pairs: tuple[str, str | None]) -> str:
        return _arbitrate_doc_type_with_article_subtype(
            [_source_record(source=source, doc_type=doc_type) for source, doc_type in pairs]
        )

    def test_l_article_generique_cede_au_sous_type(self):
        assert self._arbitrate(("crossref", "article"), ("hal", "review")) == "review"

    def test_un_type_hors_article_n_est_pas_arbitre(self):
        assert self._arbitrate(("crossref", "book_chapter"), ("hal", "review")) == "book_chapter"

    def test_sans_sous_type_l_article_reste(self):
        assert self._arbitrate(("crossref", "article"), ("hal", "article")) == "article"

    def test_un_type_precis_en_tete_reste(self):
        assert self._arbitrate(("theses", "thesis"), ("crossref", "article")) == "thesis"

    def test_un_data_paper_de_hal_seul_se_lit_article(self):
        assert (
            self._arbitrate(("crossref", "article"), ("hal", "data_paper"), ("openalex", "article"))
            == "article"
        )

    def test_un_data_paper_de_hal_en_tete_et_seul_se_lit_article(self):
        assert self._arbitrate(("hal", "data_paper"), ("openalex", "article")) == "article"

    def test_un_data_paper_corrobore_reste(self):
        assert (
            self._arbitrate(
                ("crossref", "article"), ("hal", "data_paper"), ("openalex", "data_paper")
            )
            == "data_paper"
        )

    def test_le_data_paper_de_hal_ecarte_cede_a_un_autre_sous_type(self):
        assert (
            self._arbitrate(("crossref", "article"), ("hal", "data_paper"), ("openalex", "review"))
            == "review"
        )

    def test_other_cede_au_type_precis_d_une_source_non_agregatrice(self):
        """Cas réels : DataCite `other` pour un rapport INRAE typé par HAL ; Crossref `other` pour un poster F1000 typé par HAL."""
        assert self._arbitrate(("datacite", "other"), ("hal", "report")) == "report"
        assert self._arbitrate(("crossref", "other"), ("hal", "poster")) == "poster"
        assert self._arbitrate(("crossref", "other"), ("wos", "conference_paper")) == (
            "conference_paper"
        )

    def test_other_ne_cede_pas_au_type_d_un_agregateur(self):
        """Cas réel : une page de projet OSF, DataCite `StudyRegistration`, qu'OpenAlex type preprint."""
        assert self._arbitrate(("datacite", "other"), ("openalex", "preprint")) == "other"
        assert self._arbitrate(("hal", "other"), ("openalex", "article"), ("scanr", "book")) == (
            "other"
        )

    def test_le_type_precis_qui_remplace_other_garde_l_arbitrage_du_sous_type(self):
        assert (
            self._arbitrate(("datacite", "other"), ("hal", "article"), ("openalex", "review"))
            == "review"
        )

    def test_sans_source_le_type_est_other(self):
        assert _arbitrate_doc_type_with_article_subtype([]) == "other"

    def test_des_sources_sans_type_donnent_other(self):
        assert self._arbitrate(("crossref", None), ("hal", None)) == "other"

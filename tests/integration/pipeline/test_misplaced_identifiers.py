"""Tâche `remove_misplaced_identifiers` : un identifiant cité qui désigne un autre document est retiré, puis rendu actif quand sa paire désigne de nouveau un même document."""

from sqlalchemy import text

from domain.source_records.identifiers import (
    SourceIdentifier,
    SourceIdentifierRole,
    SourceIdentifierType,
)
from domain.source_records.metadata_correction.misplaced_identifier import (
    IDENTIFIER_OF_ANOTHER_DOCUMENT,
)
from infrastructure.db.queues import Queue
from pipeline.transformation.publications.correction.correction_store import (
    SourceRecordCorrectionStore,
)
from pipeline.transformation.publications.correction.misplaced_identifiers import plan
from tests.integration.helpers.queues import clear, queued
from tests.integration.helpers.sources import insert_source_contribution, insert_source_record

_HAL_ID = "hal-01"
_DOI = "10.1/x"


def _apply(conn) -> int:
    """Joue la tâche sans valider la transaction. Renvoie le nombre d'enregistrements sources mis à jour."""
    store = SourceRecordCorrectionStore(conn)
    return store.persist_identifiers(plan(store).updates)


def _record(conn, *, source, source_id, title_normalized, authors=(), **kwargs) -> int:
    record = insert_source_record(
        conn,
        source=source,
        source_id=source_id,
        title="T",
        title_normalized=title_normalized,
        doc_type=kwargs.pop("doc_type", "article"),
        **kwargs,
    )
    for position, name in enumerate(authors):
        insert_source_contribution(
            conn, record, source=source, author_position=position, author_name_normalized=name
        )
    return record


def _hal_deposit(conn, title_normalized: str, **kwargs) -> int:
    return _record(
        conn,
        source="hal",
        source_id=_HAL_ID,
        title_normalized=title_normalized,
        identifiers=[
            SourceIdentifier(SourceIdentifierType.HAL_ID, _HAL_ID, SourceIdentifierRole.PRIMARY)
        ],
        **kwargs,
    )


def _citing_openalex(conn, title_normalized: str, **kwargs) -> int:
    """Enregistrement source OpenAlex sans DOI propre, qui cite le dépôt HAL `_HAL_ID`."""
    return _record(
        conn,
        source="openalex",
        source_id="W1",
        title_normalized=title_normalized,
        identifiers=[
            SourceIdentifier(SourceIdentifierType.HAL_ID, _HAL_ID, SourceIdentifierRole.SECONDARY)
        ],
        **kwargs,
    )


def _status(conn, source_record: int, id_type: SourceIdentifierType, value: str) -> str | None:
    return conn.execute(
        text("""
            SELECT removed_by FROM source_record_identifiers
            WHERE source_record_id = :id AND id_type = CAST(:id_type AS source_identifier_type)
              AND id_value = :value
        """),
        {"id": source_record, "id_type": id_type.value, "value": value},
    ).scalar_one()


def test_un_identifiant_hal_d_un_autre_document_est_retire_puis_rendu_actif(sa_sync_conn):
    conn = sa_sync_conn
    deposit = _hal_deposit(
        conn,
        "manipulating the transmission matrix of scattering media for nonlinear imaging",
        authors=["hofer", "brasselet"],
    )
    citing = _citing_openalex(
        conn,
        "optical enhancement cavities operated at a ghz repetition rate in the burst mode regime",
        authors=["dupraz", "zomer"],
    )
    clear(conn, Queue.SOURCE_RECORD_KEYS)

    assert _apply(conn) == 1
    assert (
        _status(conn, citing, SourceIdentifierType.HAL_ID, _HAL_ID)
        == IDENTIFIER_OF_ANOTHER_DOCUMENT
    )
    assert citing in queued(conn, Queue.SOURCE_RECORD_KEYS)

    conn.execute(
        text("UPDATE source_records SET title_normalized = :t WHERE id = :id"),
        {"t": "optical enhancement cavities operated at a ghz repetition rate", "id": deposit},
    )
    assert _apply(conn) == 1
    assert _status(conn, citing, SourceIdentifierType.HAL_ID, _HAL_ID) is None
    assert _apply(conn) == 0


def test_une_traduction_de_meme_premiere_page_garde_l_identifiant(sa_sync_conn):
    """L'émetteur du DOI propre de ScanR, Crossref, est comparé au dépôt HAL cité."""
    conn = sa_sync_conn
    _hal_deposit(
        conn,
        "home blood pressure monitoring and drug self titration in hypertension",
        biblio={"first_page": "58", "last_page": "64"},
    )
    _record(
        conn,
        source="crossref",
        source_id=_DOI,
        title_normalized="automesure tensionnelle et autotitration medicamenteuse dans l hypertension arterielle",
        doi=_DOI,
        biblio={"first_page": "58", "last_page": "65"},
    )
    scanr = _record(
        conn,
        source="scanr",
        source_id="doi" + _DOI,
        title_normalized="automesure tensionnelle et autotitration medicamenteuse dans l hypertension arterielle",
        identifiers=[
            SourceIdentifier(SourceIdentifierType.DOI, _DOI, SourceIdentifierRole.DERIVED),
            SourceIdentifier(SourceIdentifierType.HAL_ID, _HAL_ID, SourceIdentifierRole.SECONDARY),
        ],
    )

    assert _apply(conn) == 0
    assert _status(conn, scanr, SourceIdentifierType.HAL_ID, _HAL_ID) is None


def test_une_rubrique_de_meme_premiere_page_perd_le_doi(sa_sync_conn):
    conn = sa_sync_conn
    review = _record(
        conn,
        source="hal",
        source_id=_HAL_ID,
        title_normalized="bachelard et canguilhem cahiers gaston bachelard",
        doc_type="book_review",
        biblio={"first_page": "103", "last_page": "107"},
        identifiers=[
            SourceIdentifier(SourceIdentifierType.HAL_ID, _HAL_ID, SourceIdentifierRole.PRIMARY),
            SourceIdentifier(SourceIdentifierType.DOI, _DOI, SourceIdentifierRole.SECONDARY),
        ],
    )
    _record(
        conn,
        source="crossref",
        source_id=_DOI,
        title_normalized="recensions",
        doc_type="book_review",
        doi=_DOI,
        biblio={"first_page": "103", "last_page": "110"},
    )

    assert _apply(conn) == 1
    assert _status(conn, review, SourceIdentifierType.DOI, _DOI) == IDENTIFIER_OF_ANOTHER_DOCUMENT


def test_les_titres_de_chaque_langue_d_une_these_ecartent_la_paire(sa_sync_conn):
    conn = sa_sync_conn
    nnt = "2018CLFAC001"
    _record(
        conn,
        source="theses",
        source_id=nnt,
        title_normalized="precise localization in 3d prior map for autonomous driving",
        doc_type="thesis",
        identifiers=[SourceIdentifier(SourceIdentifierType.NNT, nnt, SourceIdentifierRole.PRIMARY)],
        source_extras={
            "titles": {
                "en": "Precise localization in 3D prior map for autonomous driving",
                "fr": "Localisation d'un véhicule autonome à partir d'une carte a priori de points 3D",
            }
        },
        authors=["tazir"],
    )
    citing = _record(
        conn,
        source="openalex",
        source_id="W2",
        title_normalized="localisation d un vehicule autonome a partir d une carte a priori de points 3d",
        doc_type="thesis",
        identifiers=[
            SourceIdentifier(SourceIdentifierType.NNT, nnt, SourceIdentifierRole.SECONDARY)
        ],
        authors=["dupraz"],
    )

    assert _apply(conn) == 0
    assert _status(conn, citing, SourceIdentifierType.NNT, nnt) is None


def test_un_agregateur_derive_d_un_depot_hal_est_compare_au_depot(sa_sync_conn):
    """L'enregistrement OpenAlex reprend le titre du DOI cité : son dépôt HAL d'origine décrit un autre document."""
    conn = sa_sync_conn
    _hal_deposit(
        conn, "coccinelle un systeme d elevage laitier de montagne eco citoyen", doc_type="poster"
    )
    _record(
        conn,
        source="datacite",
        source_id=_DOI,
        title_normalized="low mountain ruminant farming systems facility",
        doc_type="other",
        raw_doc_type="Service",
        doi=_DOI,
    )
    openalex = _record(
        conn,
        source="openalex",
        source_id="W3",
        title_normalized="low mountain ruminant farming systems facility",
        doc_type="conference_abstract",
        identifiers=[
            SourceIdentifier(SourceIdentifierType.HAL_ID, _HAL_ID, SourceIdentifierRole.DERIVED),
            SourceIdentifier(SourceIdentifierType.DOI, _DOI, SourceIdentifierRole.SECONDARY),
        ],
    )

    assert _apply(conn) == 1
    assert _status(conn, openalex, SourceIdentifierType.DOI, _DOI) == IDENTIFIER_OF_ANOTHER_DOCUMENT


def test_un_identifiant_retire_par_une_autre_regle_reste_retire(sa_sync_conn):
    conn = sa_sync_conn
    _hal_deposit(
        conn, "manipulating the transmission matrix of scattering media", authors=["hofer"]
    )
    citing = _citing_openalex(
        conn, "optical enhancement cavities operated at a ghz repetition rate", authors=["dupraz"]
    )
    conn.execute(
        text(
            "UPDATE source_record_identifiers SET removed_by = 'HAL_DEPOSIT_MISSING_TO_REMOVED'"
            " WHERE source_record_id = :id AND id_type = 'hal_id'"
        ),
        {"id": citing},
    )

    assert _apply(conn) == 0
    assert (
        _status(conn, citing, SourceIdentifierType.HAL_ID, _HAL_ID)
        == "HAL_DEPOSIT_MISSING_TO_REMOVED"
    )


_NOTICE_DOI = "10.1038/s41567-023-02095-3"
_ARTICLE_DOI = "10.1038/s41567-021-01478-8"


def _dois(conn, source_record: int) -> dict[str, tuple[str | None, str | None]]:
    """Renvoie la règle de retrait et la règle d'ajout de chaque DOI de l'enregistrement source."""
    rows = conn.execute(
        text("""
            SELECT id_value, removed_by, added_by FROM source_record_identifiers
            WHERE source_record_id = :id AND id_type = 'doi'
        """),
        {"id": source_record},
    )
    return {r.id_value: (r.removed_by, r.added_by) for r in rows}


def test_le_depot_d_un_article_au_doi_de_son_addendum_recoit_le_doi_de_l_article(sa_sync_conn):
    """Cas réel : le dépôt HAL de l'article porte le DOI de l'addendum, qui déclare corriger l'article."""
    conn = sa_sync_conn
    _record(
        conn,
        source="crossref",
        source_id=_NOTICE_DOI,
        title_normalized="addendum test of lepton universality in beauty quark decays",
        doc_type="erratum",
        doi=_NOTICE_DOI,
        source_extras={"update_to": [{"type": "addendum", "doi": _ARTICLE_DOI}]},
    )
    deposit = _record(
        conn,
        source="hal",
        source_id=_HAL_ID,
        title_normalized="test of lepton universality in beauty quark decays",
        identifiers=[
            SourceIdentifier(SourceIdentifierType.HAL_ID, _HAL_ID, SourceIdentifierRole.PRIMARY),
            SourceIdentifier(SourceIdentifierType.DOI, _NOTICE_DOI, SourceIdentifierRole.SECONDARY),
        ],
    )

    assert _apply(conn) == 1
    assert _dois(conn, deposit) == {
        _NOTICE_DOI: (IDENTIFIER_OF_ANOTHER_DOCUMENT, None),
        _ARTICLE_DOI: (None, IDENTIFIER_OF_ANOTHER_DOCUMENT),
    }
    assert _apply(conn) == 0

    conn.execute(
        text("UPDATE source_records SET doc_type = 'article' WHERE source_id = :doi"),
        {"doi": _NOTICE_DOI},
    )
    assert _apply(conn) == 1
    assert _dois(conn, deposit) == {_NOTICE_DOI: (None, None)}

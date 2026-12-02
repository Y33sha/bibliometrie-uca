"""Phase `relations`, tâche `rebuild_publication_relations` : reconstruction à chaque run des relations entre publications, hors relations avec un erratum ou un avis (tâche `link_notices`).

La phase suit `publications` : les enregistrements sources sont rattachés à leur publication, et un DOI cible se résout en publication quand elle est en base. Les relations viennent de trois signaux :

- **Signal #1, relations déclarées** par DataCite (`related_identifiers`) et Crossref (`relation`), traduites par `domain.publications.relations`. Une relation de version ou de copie (`IsVersionOf`, `IsVariantFormOf`) entre deux publications distinctes selon `declares_same_publication` reçoit son type d'après les types de document des deux publications. Exemple : un preprint arXiv et l'article publié.
- **Signal #2, clés de confirmation partagées** (hal_id, PMID, NNT, DOI arXiv) par deux publications distinctes : leurs types de document donnent la relation (`infer_shared_key_relation`).
- **Signal #3, titre** : un preprint rejoint sa version publiée (même titre), à condition qu'un seul candidat ait ce titre.

Chaque tâche reconstruit sa partie de `publication_relations`, définie par des types de relation (`rebuild_relations`).
"""

from __future__ import annotations

import logging
from typing import NamedTuple

from sqlalchemy import Connection, bindparam, text

from domain.documents.doc_types import DocType
from domain.documents.identifiers import ARXIV_DOI_PREFIX
from domain.publications.relations import (
    DEPENDENT_DOC_TYPE_RELATIONS,
    NOTICE_RELATION_TYPES,
    RELATION_PAIR_LABELS,
    RelationType,
    extract_crossref_relations,
    extract_datacite_distinct_publications,
    extract_datacite_relations,
    infer_shared_key_relation,
)
from domain.source_records.identifiers import SourceIdentifierRole, SourceIdentifierType
from domain.source_records.keys import (
    CONFIRMATION_ID_TYPES,
    DISCRIMINANT_TITLE_MIN_LENGTH,
)
from domain.source_records.source_extras import SourceExtra
from domain.sources.registry import Source
from domain.types import JsonValue
from infrastructure.db.doi_targets import doi_or_target_sql
from infrastructure.db.jsonb import Jsonb
from infrastructure.db.scalars import scalar_int
from infrastructure.db.source_record_identifiers import first_of_its_type_sql, non_related_doi_sql
from infrastructure.sql_fragments import has_source_extra, in_clause
from pipeline.graph import Task, in_transaction
from pipeline.runtime.observability.log_format import LAST_BRANCH, breakdown, inflect, quantity
from pipeline.runtime.observability.metrics import PhaseMetrics


class DeclaredRelationSource(NamedTuple):
    """Enregistrement source rattaché qui déclare des relations dans son `source_extras` (DataCite `related_identifiers`, Crossref `relation`)."""

    publication_id: int
    source: str
    source_extras: dict[str, JsonValue]
    doi: str | None = None
    """DOI `primary`. Avec `source_record_doc_type`, décide si une relation de version ou de copie relie deux publications distinctes."""
    doc_type: str | None = None
    """Type de la publication, qui donne le type d'une relation entre deux publications distinctes."""
    source_record_doc_type: str | None = None


class DoiPublication(NamedTuple):
    """Publication du corpus, désignée par le DOI cible d'une relation déclarée."""

    id: int
    doc_type: str | None


class RelationEdge(NamedTuple):
    """Arête de relation typée à persister : publication déclarante → cible. Au moins un des champs `target_doi` et `target_publication_id` est renseigné."""

    from_publication_id: int
    relation_type: str
    target_doi: str | None
    """DOI cible d'une relation issue des sources, résolu en `target_publication_id` à l'insertion."""
    source: str
    target_publication_id: int | None = None
    """Publication cible d'une relation dérivée, présente au corpus, avec ou sans DOI."""


class SharedKeyPair(NamedTuple):
    """Paire de publications distinctes partageant une clé de confirmation (hal_id, arXiv, PMID, NNT), avec `a_id < b_id`. Le type de relation se déduit du couple de `doc_type` (`domain.publications.relations.infer_shared_key_relation`)."""

    a_id: int
    a_doc_type: str | None
    a_doi: str | None
    b_id: int
    b_doc_type: str | None
    b_doi: str | None


class TitleMatch(NamedTuple):
    """Publication ou enregistrement source dépendant, relié par titre à la publication dont il dépend : un preprint à sa version publiée, un erratum à l'article corrigé."""

    child_id: int
    """Publication du preprint, enregistrement source de l'erratum."""
    parent_id: int
    parent_doi: str | None


class RelationsRebuild(NamedTuple):
    """Bilan d'une reconstruction de `publication_relations`."""

    written: int
    """Arêtes écrites."""
    added_by_type: list[tuple[str, int]]
    """Arêtes ajoutées par type, en ordre décroissant : présentes après la reconstruction et absentes avant."""
    removed: int
    """Arêtes disparues : présentes avant la reconstruction et absentes après."""


TITLE_MATCH_YEAR_WINDOW = 2
"""Écart d'années toléré entre un document dépendant et son parent, dans les deux sens : un erratum suit son article (parent dans `[année − N … année]`), une version publiée suit son preprint (parent dans `[année … année + N]`)."""

_SINGLE_KEY_TYPES = tuple(
    str(t) for t in CONFIRMATION_ID_TYPES if t is not SourceIdentifierType.HAL_ID
)
"""Types de clé dont chaque enregistrement source retient une seule valeur (`confirmation_identifiers`)."""

_SHARED_KEY_PAIRS_SQL = text(f"""
    WITH pub_keys AS (
        SELECT sr.publication_id AS pid, i.id_type::text AS ktype, i.id_value AS kval
        FROM source_records sr
        JOIN source_record_identifiers i ON i.source_record_id = sr.id
        WHERE sr.publication_id IS NOT NULL
          AND (
              (i.id_type = '{SourceIdentifierType.HAL_ID}' AND i.removed_by IS NULL)
              OR (i.id_type::text IN {in_clause(_SINGLE_KEY_TYPES)}
                  AND {first_of_its_type_sql("i")})
              OR ({non_related_doi_sql("i")} AND i.removed_by IS NULL
                  AND i.id_value LIKE '{ARXIV_DOI_PREFIX}%')
          )
    )
    SELECT DISTINCT
        p1.id AS a_id, p1.doc_type AS a_doc_type, p1.doi AS a_doi,
        p2.id AS b_id, p2.doc_type AS b_doc_type, p2.doi AS b_doi
    FROM pub_keys k1
    JOIN pub_keys k2 ON k1.ktype = k2.ktype AND k1.kval = k2.kval AND k1.pid < k2.pid
    JOIN publications p1 ON p1.id = k1.pid
    JOIN publications p2 ON p2.id = k2.pid
""")
"""Paires de publications distinctes partageant une clé de confirmation, héritée par la publication de ses enregistrements sources : tout `hal_id` actif, pour NNT et PMID l'identifiant actif de rôle le plus fort, puis de plus petite valeur, et tout DOI arXiv actif. Le DOI arXiv, DOI de dépôt, laisse séparées deux versions publiées d'un même preprint. `k1.pid < k2.pid` produit chaque paire une fois ; le `DISTINCT` fusionne les clés multiples."""

UNIQUE_SUBSTANTIVE_CANDIDATE = """
    substantive_count AS (
        SELECT child_id, count(DISTINCT parent_id) FILTER (WHERE substantive) AS n
        FROM candidate GROUP BY child_id
    )
    SELECT DISTINCT c.child_id, c.parent_id, c.parent_doi
    FROM candidate c
    JOIN substantive_count s ON s.child_id = c.child_id
    WHERE s.n = 1 AND c.substantive
"""
"""Garde d'ambiguïté du rattachement par le titre, à la suite d'une CTE `candidate (child_id, parent_id, parent_doi, substantive)` : le candidat retenu est le seul candidat substantiel de l'enfant."""

_PREPRINT_TITLE_MATCHES_SQL = text(f"""
    WITH child AS (
        SELECT id, title_normalized AS t, publication_year AS y
        FROM publications
        WHERE doc_type = '{DocType.PREPRINT.value}' AND title_normalized IS NOT NULL
          AND length(title_normalized) > {DISCRIMINANT_TITLE_MIN_LENGTH} AND publication_year IS NOT NULL
    ),
    candidate AS (
        SELECT c.id AS child_id, p.id AS parent_id, p.doi AS parent_doi,
               (p.doc_type::text <> '{DocType.DATASET.value}') AS substantive
        FROM child c
        JOIN publications p
          ON p.doc_type <> '{DocType.PREPRINT.value}'
         AND p.title_normalized = c.t
         AND length(p.title_normalized) > {DISCRIMINANT_TITLE_MIN_LENGTH}
         AND p.publication_year BETWEEN c.y AND c.y + {TITLE_MATCH_YEAR_WINDOW}
    ),
    {UNIQUE_SUBSTANTIVE_CANDIDATE}
""")
"""Preprint → version publiée : titre identique, parent publié dans [année … année + 2]. Garde d'ambiguïté : un seul candidat substantiel (hors `dataset`) au même titre."""


def fetch_declared_relation_sources(conn: Connection) -> list[DeclaredRelationSource]:
    """Renvoie les enregistrements sources rattachés à `source_extras` déclarant des relations."""
    # Le DOI `primary`, quel que soit son statut, est celui de l'enregistrement source déclarant : son préfixe dit si une relation de version ou de copie franchit un registrant.
    rows = conn.execute(
        text(f"""
            SELECT sr.publication_id, sr.source::text AS source, sr.source_extras,
                   (SELECT min(i.id_value) FROM source_record_identifiers i
                    WHERE i.source_record_id = sr.id
                      AND i.id_type = '{SourceIdentifierType.DOI.value}'
                      AND i.role = '{SourceIdentifierRole.PRIMARY.value}') AS doi,
                   p.doc_type::text AS doc_type, sr.doc_type AS source_record_doc_type
            FROM source_records sr
            JOIN publications p ON p.id = sr.publication_id
            WHERE (sr.source = '{Source.DATACITE.value}' AND {has_source_extra(SourceExtra.RELATED_IDENTIFIERS)})
               OR (sr.source = '{Source.CROSSREF.value}' AND {has_source_extra(SourceExtra.RELATION)})
        """)
    ).all()
    return [
        DeclaredRelationSource(
            r.publication_id,
            r.source,
            r.source_extras,
            r.doi,
            r.doc_type,
            r.source_record_doc_type,
        )
        for r in rows
    ]


def fetch_publications_by_doi(conn: Connection, dois: list[str]) -> dict[str, DoiPublication]:
    """Renvoie les publications du corpus désignées par ces DOI, indexées par DOI en minuscules. Un DOI à cible désigne la publication de sa cible (`doi_targets`)."""
    if not dois:
        return {}
    rows = conn.execute(
        text(f"""
            SELECT d.doi, p.id, p.doc_type::text AS doc_type
            FROM unnest(CAST(:dois AS text[])) AS d (doi)
            JOIN publications p ON p.doi = {doi_or_target_sql("d.doi")}
        """),  # noqa: S608 — fragment rendu depuis un alias de la requête
        {"dois": dois},
    ).all()
    return {r.doi: DoiPublication(r.id, r.doc_type) for r in rows}


def fetch_shared_key_pairs(conn: Connection) -> list[SharedKeyPair]:
    """Renvoie les paires de publications distinctes partageant une clé de confirmation (signal #2)."""
    rows = conn.execute(_SHARED_KEY_PAIRS_SQL).all()
    return [
        SharedKeyPair(r.a_id, r.a_doc_type, r.a_doi, r.b_id, r.b_doc_type, r.b_doi) for r in rows
    ]


def fetch_preprint_title_matches(conn: Connection) -> list[TitleMatch]:
    """Renvoie les preprints reliés par titre à leur version publiée (signal #3).

    Les candidats d'un preprint sont les publications autres que preprint, à `title_normalized` identique et assez long, publiées dans `[année … année + 2]`. La relation exige un seul candidat substantiel (hors `dataset`).
    """
    rows = conn.execute(_PREPRINT_TITLE_MATCHES_SQL).all()
    return [TitleMatch(r.child_id, r.parent_id, r.parent_doi) for r in rows]


_IDENTITY_COLUMNS = "from_publication_id, relation_type, target_publication_id, target_doi"
"""Colonnes de la contrainte d'unicité, qui identifient une arête. Le diff avant/après les compare."""


def rebuild_relations(
    conn: Connection, edges: list[RelationEdge], owned: frozenset[RelationType]
) -> RelationsRebuild:
    """Reconstruit la partie de `publication_relations` des types `owned` : purge ces relations, puis insère `edges`, chaque arête avec sa `source`. Résout les `target_doi` en `target_publication_id`, écarte les auto-relations, dédoublonne par `(from, type, target)`. L'ordre de `edges` fixe la priorité. Renvoie le bilan de la reconstruction.

    Raises:
        ValueError: une arête d'un type hors de `owned`.
    """
    if stray := sorted({e.relation_type for e in edges} - set(owned)):
        raise ValueError(f"Arêtes de types hors de la reconstruction : {', '.join(stray)}")
    owned_sql = f"relation_type::text IN {in_clause(sorted(owned))}"
    # La table temporaire, créée avant la purge, sert la comparaison puis est supprimée. Un échec annule sa création avec le reste de la transaction.
    conn.execute(
        text(
            f"CREATE TEMP TABLE relations_before AS "
            f"SELECT {_IDENTITY_COLUMNS} FROM publication_relations WHERE {owned_sql}"
        )
    )
    conn.execute(text(f"DELETE FROM publication_relations WHERE {owned_sql}"))
    written = 0 if not edges else _insert_edges(conn, edges)
    changes = RelationsRebuild(
        written, _count_added(conn, owned_sql), _count_removed(conn, owned_sql)
    )
    conn.execute(text("DROP TABLE relations_before"))
    return changes


def _count_added(conn: Connection, owned_sql: str) -> list[tuple[str, int]]:
    """Compte par type les arêtes de la partie reconstruite présentes après la reconstruction et absentes avant."""
    rows = conn.execute(
        text(f"""
            SELECT relation_type::text AS rel_type, count(*) AS cnt
            FROM (
                SELECT {_IDENTITY_COLUMNS} FROM publication_relations WHERE {owned_sql}
                EXCEPT
                SELECT {_IDENTITY_COLUMNS} FROM relations_before
            ) added
            GROUP BY relation_type
            ORDER BY cnt DESC
        """)
    ).all()
    return [(r.rel_type, r.cnt) for r in rows]


def _count_removed(conn: Connection, owned_sql: str) -> int:
    """Compte les arêtes de la partie reconstruite présentes avant la reconstruction et absentes après."""
    return scalar_int(
        conn.execute(
            text(f"""
                SELECT count(*) FROM (
                    SELECT {_IDENTITY_COLUMNS} FROM relations_before
                    EXCEPT
                    SELECT {_IDENTITY_COLUMNS} FROM publication_relations WHERE {owned_sql}
                ) removed
            """)
        )
    )


def _insert_edges(conn: Connection, edges: list[RelationEdge]) -> int:
    payload = [
        {
            "f": e.from_publication_id,
            "t": e.relation_type,
            "d": e.target_doi,
            "p": e.target_publication_id,
            "s": e.source,
        }
        for e in edges
    ]
    stmt = text(f"""
        INSERT INTO publication_relations
            (from_publication_id, relation_type, target_doi, target_publication_id, source)
        SELECT e.f, e.t::relation_type, e.d, COALESCE(e.p, p.id), e.s
        FROM jsonb_to_recordset(:payload) AS e(f int, t text, d text, p int, s text)
        LEFT JOIN publications p
          ON e.p IS NULL AND e.d IS NOT NULL AND p.doi = {doi_or_target_sql("e.d")}
        WHERE COALESCE(e.p, p.id) IS NULL OR COALESCE(e.p, p.id) <> e.f
        ON CONFLICT ON CONSTRAINT publication_relations_uq DO NOTHING
    """).bindparams(bindparam("payload", type_=Jsonb))
    return conn.execute(stmt, {"payload": payload}).rowcount


def count_by_relation_type(conn: Connection) -> list[tuple[str, int]]:
    """Renvoie la distribution de `publication_relations` : `(relation_type, nombre)` par type, en ordre décroissant."""
    # Alias `rel_type` / `cnt` : nommer une colonne `t` heurterait l'attribut déprécié `Row.t` de SQLAlchemy (`r.t` renverrait la Row entière, non la colonne).
    rows = conn.execute(
        text(
            "SELECT relation_type::text AS rel_type, count(*) AS cnt FROM publication_relations "
            "GROUP BY relation_type ORDER BY cnt DESC"
        )
    ).all()
    return [(r.rel_type, r.cnt) for r in rows]


def _declared_relations(source_record: DeclaredRelationSource) -> list[tuple[RelationType, str]]:
    """Renvoie les relations déclarées par un enregistrement source, hors relations avec un avis : `(type, DOI cible)`."""
    if source_record.source == Source.DATACITE:
        relations = extract_datacite_relations(source_record.source_extras)
    elif source_record.source == Source.CROSSREF:
        relations = extract_crossref_relations(source_record.source_extras)
    else:
        return []
    return [(rel, doi) for rel, doi in relations if rel not in NOTICE_RELATION_TYPES]


def _declared_targets(sources: list[DeclaredRelationSource]) -> list[str]:
    """Renvoie les DOI cibles des relations déclarées, et les DOI déclarés comme version ou copie d'une autre publication."""
    return sorted(
        {
            *_distinct_publication_targets(sources),
            *(doi for source_record in sources for _, doi in _declared_relations(source_record)),
        }
    )


def _build_declared_edges(sources: list[DeclaredRelationSource]) -> list[RelationEdge]:
    """Construit les arêtes des relations déclarées, hors relations avec un avis."""
    return [
        RelationEdge(source_record.publication_id, rel_type.value, target_doi, source_record.source)
        for source_record in sources
        for rel_type, target_doi in _declared_relations(source_record)
    ]


def _distinct_publication_targets(sources: list[DeclaredRelationSource]) -> list[str]:
    """Renvoie les DOI déclarés par les enregistrements sources DataCite comme version ou copie du leur, chez un autre registrant."""
    return sorted(
        {
            doi
            for source_record in sources
            if source_record.source == Source.DATACITE
            for doi in extract_datacite_distinct_publications(
                source_record.source_extras, source_record.doi, source_record.source_record_doc_type
            )
        }
    )


def _build_distinct_publication_edges(
    sources: list[DeclaredRelationSource], publications_by_doi: dict[str, DoiPublication]
) -> list[RelationEdge]:
    """Relie un enregistrement source DataCite à la version ou à la copie déclarée chez un autre registrant.

    Le type se déduit du couple de `doc_type`, comme pour une clé partagée : un preprint face à l'article publié donne `is_preprint_of`. Une cible absente du corpus a un type inconnu : face à elle, un preprint donne `is_preprint_of`, les autres enregistrements sources `is_related_to`.
    """
    edges: list[RelationEdge] = []
    for source_record in sources:
        if source_record.source != Source.DATACITE:
            continue
        for target_doi in extract_datacite_distinct_publications(
            source_record.source_extras, source_record.doi, source_record.source_record_doc_type
        ):
            target = publications_by_doi.get(target_doi)
            inferred = infer_shared_key_relation(
                source_record.doc_type, target.doc_type if target else None
            )
            if inferred is None:
                continue
            relation, subject_is_b = inferred
            if subject_is_b:
                # Une cible typée est au corpus : la relation dirigée part d'elle.
                assert target is not None
                edges.append(
                    RelationEdge(
                        target.id,
                        relation.value,
                        source_record.doi,
                        Source.DATACITE.value,
                        target_publication_id=source_record.publication_id,
                    )
                )
            else:
                edges.append(
                    RelationEdge(
                        source_record.publication_id,
                        relation.value,
                        target_doi,
                        Source.DATACITE.value,
                    )
                )
    return edges


def _declared_pairs(
    edges: list[RelationEdge], publications_by_doi: dict[str, DoiPublication]
) -> set[frozenset[int]]:
    """Renvoie les paires de publications reliées par les relations déclarées (signal #1), cible résolue par son DOI."""
    pairs: set[frozenset[int]] = set()
    for edge in edges:
        target = edge.target_publication_id
        if target is None and edge.target_doi is not None:
            resolved = publications_by_doi.get(edge.target_doi)
            target = resolved.id if resolved else None
        if target is not None:
            pairs.add(frozenset((edge.from_publication_id, target)))
    return pairs


def _build_shared_key_edges(
    pairs: list[SharedKeyPair], declared_pairs: set[frozenset[int]]
) -> list[RelationEdge]:
    """Construit une arête dirigée par paire partageant une clé. La cible est désignée par son `publication_id`, avec son DOI quand elle en a un.

    `infer_shared_key_relation` donne le type, et si B est le sujet. Sinon, la relation part de A, de plus petit id, y compris une relation symétrique. Les paires sans relation (peer-review) sont écartées. Un `is_related_to` (type à qualifier) sur une paire déjà reliée par le signal #1 est écarté aussi.
    """
    edges: list[RelationEdge] = []
    for pair in pairs:
        inferred = infer_shared_key_relation(pair.a_doc_type, pair.b_doc_type)
        if inferred is None:
            continue
        relation, subject_is_b = inferred
        if (
            relation is RelationType.IS_RELATED_TO
            and frozenset((pair.a_id, pair.b_id)) in declared_pairs
        ):
            continue
        if subject_is_b:
            from_id, target_id, target_doi = pair.b_id, pair.a_id, pair.a_doi
        else:  # A est le sujet : a_id < b_id rend l'orientation stable
            from_id, target_id, target_doi = pair.a_id, pair.b_id, pair.b_doi
        edges.append(
            RelationEdge(
                from_id,
                relation.value,
                target_doi,
                "shared_key",
                target_publication_id=target_id,
            )
        )
    return edges


def _build_title_match_edges(
    matches: list[TitleMatch], relation_type: RelationType
) -> list[RelationEdge]:
    """Construit une arête `enfant relation_type parent` par relation de titre. La cible est désignée par le `publication_id` du parent, avec son DOI quand il en a un. La contrainte d'unicité écarte alors une relation déjà posée vers ce parent par un autre signal."""
    return [
        RelationEdge(
            match.child_id,
            relation_type.value,
            match.parent_doi,
            "title_match",
            target_publication_id=match.parent_id,
        )
        for match in matches
    ]


REBUILT_RELATION_TYPES = frozenset(RelationType) - NOTICE_RELATION_TYPES
"""Types de relation écrits par la tâche `rebuild_publication_relations`."""


def rebuild(conn: Connection, logger: logging.Logger) -> PhaseMetrics:
    """Reconstruit les relations de `REBUILT_RELATION_TYPES` depuis les trois signaux, et renvoie les compteurs de la tâche."""
    sources = fetch_declared_relation_sources(conn)
    publications_by_doi = fetch_publications_by_doi(conn, _declared_targets(sources))
    declared_edges = _build_declared_edges(sources)
    declared_edges += _build_distinct_publication_edges(sources, publications_by_doi)

    pairs = fetch_shared_key_pairs(conn)
    shared_edges = _build_shared_key_edges(
        pairs, _declared_pairs(declared_edges, publications_by_doi)
    )

    title_edges = _build_title_match_edges(
        fetch_preprint_title_matches(conn), DEPENDENT_DOC_TYPE_RELATIONS[DocType.PREPRINT]
    )

    # L'ordre déclarées → clés partagées → titre fixe la priorité de dédoublonnage (`ON CONFLICT`).
    changes = rebuild_relations(
        conn, declared_edges + shared_edges + title_edges, REBUILT_RELATION_TYPES
    )
    return relations_metrics(conn, changes, REBUILT_RELATION_TYPES, logger)


def relations_metrics(
    conn: Connection,
    changes: RelationsRebuild,
    owned: frozenset[RelationType],
    logger: logging.Logger,
) -> PhaseMetrics:
    """Journalise les changements d'une reconstruction, et renvoie ses compteurs : relations ajoutées, répartition par type de la partie reconstruite dans `details`."""
    _log_changes(changes, logger)
    metrics = PhaseMetrics()
    metrics.add(new=sum(count for _, count in changes.added_by_type))
    metrics.details["table"] = {
        "rows": [
            {"key": relation_type, "count": count}
            for relation_type, count in count_by_relation_type(conn)
            if relation_type in owned
        ]
    }
    return metrics


def _log_changes(changes: RelationsRebuild, logger: logging.Logger) -> None:
    """Journalise les changements de la reconstruction : relations ajoutées par nature du lien, puis relations disparues."""
    added = _count_by_pair_label(changes.added_by_type)
    total = sum(added.values())
    if total:
        breakdown(
            logger,
            f"{quantity(total, 'nouvelle relation', 'nouvelles relations')}, dont",
            ((count, label) for label, count in added.items()),
            last=not changes.removed,
        )
    if changes.removed:
        logger.info(
            "%s%s %s",
            LAST_BRANCH,
            quantity(changes.removed, "relation"),
            inflect(changes.removed, "retirée"),
        )
    elif not total:
        logger.info("%saucun changement", LAST_BRANCH)


def _count_by_pair_label(added_by_type: list[tuple[str, int]]) -> dict[str, int]:
    """Regroupe les compteurs par nature du lien : un type et son inverse désignent le même."""
    by_label: dict[str, int] = {}
    for relation_type, count in added_by_type:
        label = RELATION_PAIR_LABELS.get(RelationType(relation_type), relation_type)
        by_label[label] = by_label.get(label, 0) + count
    return dict(sorted(by_label.items(), key=lambda item: item[1], reverse=True))


TASKS = (
    Task(
        "rebuild_publication_relations",
        summary="Reconstruit les relations entre publications : versions, preprints, clés partagées.",
        reads=(
            *(
                f"source_records.{column}"
                for column in (
                    "source",
                    "source_extras",
                    "doc_type",
                    "publication_id",
                )
            ),
            "source_record_identifiers",
            # Cible d'un DOI, qui désigne la publication de la cible.
            "doi_targets",
            "publications.id",
            "publications.doc_type",
            "publications.doi",
            "publications.title_normalized",
            "publications.publication_year",
            "publication_relations",
        ),
        writes=("publication_relations",),
        previous_runs=(
            # Lecture de la table avant sa reconstruction, pour compter les arêtes ajoutées et disparues.
            "publication_relations",
            # Publications supprimées, enregistrements sources détachés par `finalize.purge_publications`.
            "publications.id",
            "publications.doc_type",
            "publications.doi",
            "publications.title_normalized",
            "publications.publication_year",
            "source_records.publication_id",
        ),
        run=in_transaction(rebuild),
        section="Relations entre publications",
    ),
)

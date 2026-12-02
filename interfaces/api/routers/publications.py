"""Router des publications : listes, facettes, détail, enregistrements sources et export. Sert `/api/publications/*`.

Les lectures passent par `PublicationsQueries`.

Les chemins littéraux (`/licenses`, `/doc-types`, `/facets`, `/export.csv`, `/export-theses.csv`) précèdent `/{publication_id}`, qui les accepterait sinon comme identifiant.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from application.services.publication_merge import PublicationMergeService
from domain.documents.doc_types import DOC_TYPE_FAMILIES, DOC_TYPE_LABELS, DocType
from domain.documents.licenses import LICENSE_LABELS, License
from domain.merge import MergedEntity
from domain.publications.oa_status import ACCESS_LEVELS
from infrastructure.read_models._common import EntityFacetResponse, EntityKind
from infrastructure.read_models.publications.models import (
    EXPORT_COLUMNS,
    SOURCE_FILTER_VALUES,
    THESIS_EXPORT_COLUMNS,
    MergeCandidateOut,
    PublicationDetailResponse,
    PublicationFilters,
    PublicationListResponse,
    PublicationsFacetsResponse,
    PublicationSort,
    PublicationSourcesResponse,
    SuspectMergesResponse,
)
from infrastructure.read_models.publications.queries import PublicationsQueries
from interfaces.api.csv_export import csv_response
from interfaces.api.deps import entity_detail, publication_merge_service, publications_queries
from interfaces.api.entity_detail import EntityDetail
from interfaces.api.filters import (
    parse_int_csv,
    parse_lab_id,
    parse_vocabulary_csv,
)
from interfaces.api.models import (
    DocTypeFamilyOut,
    DocTypeOut,
    EnumOption,
    PublicationMergeRequest,
    PublicationMergeResult,
    TotalCountResponse,
)
from interfaces.api.params import SearchTerm
from interfaces.api.pipeline_guard import PUBLICATION_MERGE, guarded
from interfaces.api.publication_filters import PublicationQueryFilters
from interfaces.api.rate_limit import ExportSlot, export_rate_limit, export_slot

router = APIRouter(prefix="/api/publications", tags=["publications"])


@router.get("/licenses", response_model=list[EnumOption])
def list_licenses() -> list[EnumOption]:
    """Liste les licences d'une publication avec leur libellé français, dans l'ordre de `domain.documents.licenses.License`."""
    return [EnumOption(value=v, label_fr=LICENSE_LABELS[v]) for v in License]


@router.get("/doc-types", response_model=list[DocTypeFamilyOut])
def list_doc_types() -> list[DocTypeFamilyOut]:
    """Liste les familles des types de document et leurs types, avec leurs libellés français, dans l'ordre d'affichage."""
    return [
        DocTypeFamilyOut(
            key=key,
            label=family.label,
            types=[
                DocTypeOut(
                    value=t,
                    label=DOC_TYPE_LABELS[t].singular,
                    plural_label=DOC_TYPE_LABELS[t].plural,
                )
                for t in family.types
            ],
        )
        for key, family in DOC_TYPE_FAMILIES.items()
    ]


@router.get("/facets", response_model=PublicationsFacetsResponse)
def publications_facets(
    filters: PublicationQueryFilters,
    queries: PublicationsQueries = Depends(publications_queries),
) -> PublicationsFacetsResponse:
    """Renvoie les décomptes par option des facettes de la liste des publications.

    Chaque facette écarte sa propre dimension de la clause WHERE : son décompte annonce le nombre de publications atteignables si l'option était cochée ou décochée.
    """
    return queries.publications_facets(filters=filters.to_filters())


@router.get("/facets/entities", response_model=EntityFacetResponse)
def publications_entity_facet(
    filters: PublicationQueryFilters,
    kind: EntityKind = Query(...),
    entity_search: SearchTerm = "",
    queries: PublicationsQueries = Depends(publications_queries),
) -> EntityFacetResponse:
    """Renvoie la facette contextuelle des éditeurs, des revues, des auteurs ou des sujets : les premières entités sous les filtres actifs, avec leur décompte.

    Les entités sont corrélées entre elles. `entity_search` cherche dans leurs noms, là où `search` filtre les publications sur leur titre et leurs sujets.
    """
    return queries.publications_entity_facet(
        kind=kind,
        search=entity_search,
        filters=filters.to_filters(),
    )


@router.get("/export.csv")
def export_publications_csv(
    filters: PublicationQueryFilters,
    sort: PublicationSort = Query("year_desc"),
    columns: str = Query(""),
    queries: PublicationsQueries = Depends(publications_queries),
    _rate_limit: None = Depends(export_rate_limit),
    slot: ExportSlot = Depends(export_slot),
) -> StreamingResponse:
    """Exporte en CSV les publications, fidèlement au tableau affiché : mêmes filtres, colonnes listées dans `columns`.

    Le nombre de lignes et la fréquence des demandes sont plafonnés (429 au-delà)."""
    return csv_response(
        queries.export_publications_csv(
            filters=filters.to_filters(),
            sort=sort,
            columns=parse_vocabulary_csv(columns, allowed=EXPORT_COLUMNS, param="columns"),
        ),
        filename="publications.csv",
        slot=slot,
    )


@router.get("/export-theses.csv")
def export_theses_csv(
    search: SearchTerm = "",
    lab_id: str = Query(""),
    year: str = Query(""),
    access: str = Query(""),
    source_filter: str = Query(""),
    doc_type: str = Query(""),
    sort: PublicationSort = Query("soutenance_desc"),
    columns: str = Query(""),
    queries: PublicationsQueries = Depends(publications_queries),
    _rate_limit: None = Depends(export_rate_limit),
    slot: ExportSlot = Depends(export_slot),
) -> StreamingResponse:
    """Exporte en CSV la page thèses, fidèlement au tableau affiché : mêmes filtres, même tri, colonnes listées dans `columns`.

    Plafonné en nombre de lignes et en fréquence, comme l'export des publications.

    Ses filtres, moins nombreux que ceux des publications, sont tous appliqués. Sans `doc_type`, l'export couvre les thèses soutenues et en cours.
    """
    lab_ids, lab_none = parse_lab_id(lab_id)
    filters = PublicationFilters(
        search=search,
        lab_ids=lab_ids,
        lab_none=lab_none,
        years=parse_int_csv(year, param="year"),
        access=parse_vocabulary_csv(access, allowed=ACCESS_LEVELS, param="access"),
        source_values=parse_vocabulary_csv(
            source_filter, allowed=SOURCE_FILTER_VALUES, param="source_filter"
        ),
        doc_types=parse_vocabulary_csv(doc_type, allowed=DocType, param="doc_type")
        or ["thesis", "ongoing_thesis"],
    )
    return csv_response(
        queries.export_theses_csv(
            filters=filters,
            sort=sort,
            columns=parse_vocabulary_csv(columns, allowed=THESIS_EXPORT_COLUMNS, param="columns"),
        ),
        filename="theses.csv",
        slot=slot,
    )


@router.get("/suspect-merges/count", response_model=TotalCountResponse)
def suspect_merges_count(
    queries: PublicationsQueries = Depends(publications_queries),
) -> TotalCountResponse:
    """Renvoie le compteur de l'onglet « Fusions suspectes » (badge)."""
    return TotalCountResponse(total=queries.suspect_merges_count())


@router.get("/suspect-merges", response_model=SuspectMergesResponse)
def suspect_merges(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: PublicationsQueries = Depends(publications_queries),
) -> SuspectMergesResponse:
    """Liste par page les publications dont moins de la moitié des contributions sources d'auteur ont un correspondant dans un autre enregistrement source."""
    return queries.suspect_merges(page=page, per_page=per_page)


@router.get("/{publication_id}", response_model=PublicationDetailResponse)
def get_publication(
    publication_id: int,
    queries: PublicationsQueries = Depends(publications_queries),
    detail: EntityDetail = Depends(entity_detail(MergedEntity.PUBLICATION)),
) -> PublicationDetailResponse:
    """Renvoie le détail complet d'une publication."""
    return detail.found(queries.get_publication_detail(publication_id))


@router.get("/{publication_id}/sources", response_model=PublicationSourcesResponse)
def get_publication_sources(
    publication_id: int,
    queries: PublicationsQueries = Depends(publications_queries),
) -> PublicationSourcesResponse:
    """Renvoie les métadonnées de chaque enregistrement source de la publication, toutes sources confondues."""
    sources = queries.get_publication_sources(publication_id)
    if sources is None:
        raise HTTPException(status_code=404, detail="Publication introuvable")
    return sources


@router.get("/{publication_id}/merge-candidates", response_model=list[MergeCandidateOut])
def get_merge_candidates(
    publication_id: int,
    q: SearchTerm = "",
    queries: PublicationsQueries = Depends(publications_queries),
) -> list[MergeCandidateOut]:
    """Liste les publications fusionnables avec la publication, dix au plus. Sans `q` : les titres proches du sien. Avec `q` : la publication de cet identifiant, de ce DOI, ou les titres proches de `q`. Les publications à DOI distinct sont écartées."""
    return queries.merge_candidates(publication_id, q)


@router.post(
    "/{publication_id}/merge-preview",
    response_model=PublicationMergeResult,
    dependencies=guarded(PUBLICATION_MERGE),
)
def preview_merge(
    publication_id: int,
    body: PublicationMergeRequest,
    merges: PublicationMergeService = Depends(publication_merge_service),
) -> PublicationMergeResult:
    """Renvoie le résultat de la fusion manuelle des deux publications, sans l'enregistrer : publication conservée, conflits d'auteurs.

    L'aperçu applique la fusion dans un `SAVEPOINT` annulé ensuite. Il est en POST, pour passer par la garde d'authentification des méthodes d'écriture. Renvoie 422 sur deux identifiants égaux ou deux DOI distincts, 404 sur une publication introuvable.
    """
    outcome = merges.preview_merge(publication_id, body.other_id)
    return PublicationMergeResult(
        publication_id=outcome.publication_id, conflicts=outcome.conflicts
    )


@router.post(
    "/{publication_id}/merge",
    response_model=PublicationMergeResult,
    dependencies=guarded(PUBLICATION_MERGE),
)
def merge(
    publication_id: int,
    body: PublicationMergeRequest,
    merges: PublicationMergeService = Depends(publication_merge_service),
) -> PublicationMergeResult:
    """Fusionne manuellement les deux publications. La réconciliation relit cette décision à chaque exécution du pipeline.

    Renvoie la publication conservée, et le nombre de contributions laissées sans personne parce que leurs contributions sources désignaient deux personnes. Renvoie 422 sur deux identifiants égaux ou deux DOI distincts, 404 sur une publication introuvable.
    """
    outcome = merges.merge(publication_id, body.other_id)
    return PublicationMergeResult(
        publication_id=outcome.publication_id, conflicts=outcome.conflicts
    )


@router.get("", response_model=PublicationListResponse)
def list_publications(
    filters: PublicationQueryFilters,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    sort: PublicationSort = Query("year_desc"),
    queries: PublicationsQueries = Depends(publications_queries),
) -> PublicationListResponse:
    """Liste les publications par page, avec leurs sources, leurs laboratoires et leur revue.

    Les filtres se cumulent. `sort` combine un champ — année, titre, APC, date de soutenance ou d'inscription, auteur de thèse (par nom puis prénom), laboratoires (par premier libellé), revue, éditeur — et un sens (`_asc` / `_desc`). Les valeurs absentes passent en dernier.
    """
    return queries.list_publications(
        filters=filters.to_filters(),
        page=page,
        per_page=per_page,
        sort=sort,
    )

"""Router du référentiel des entités organisationnelles et de leurs liens. Sert `/api/structures/*`.

Une structure est un laboratoire, une composante, une université, un centre hospitalier, une école ou un site. Les relations entre structures (`/relations`), dont les tutelles, décident des structures d'un périmètre. Les filiations (`/filiations`) relient une structure fermée à la structure qui lui succède. Les formes de nom, qui servent à reconnaître les structures dans les adresses, s'éditent sous `/name-forms` ; celles des personnes sont servies par `/api/persons`.

Les chemins littéraux se déclarent avant `/{structure_id}` : un segment fixe placé après serait capté par le paramètre.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from application.ports.repositories.structure_repository import (
    FiliationCreate,
    NameFormCreate,
    NameFormUpdate,
    RelationCreate,
    RelationUpdate,
    StructureCreate,
    StructureUpdate,
)
from application.services.structures import StructureService
from domain.structures.ror import RorType
from domain.structures.structure import StructureType
from infrastructure.read_models.addresses.models import (
    ScopedAddressesResponse,
    ScopedAddressSummary,
)
from infrastructure.read_models.structures.models import (
    NameFormOut,
    StructureDeletionImpact,
    StructureDetailResponse,
    StructureFiliationOut,
    StructureFilters,
    StructureListItem,
    StructureListResponse,
    StructureOut,
    StructurePartnerFilters,
    StructurePartnersFacetsResponse,
    StructurePartnersResponse,
    StructureRelationOut,
    StructuresFacetsResponse,
    StructureSort,
)
from infrastructure.read_models.structures.queries import StructuresQueries
from infrastructure.read_models.subjects.models import SubjectFrequency
from interfaces.api.csv_export import csv_response
from interfaces.api.deps import structure_service, structures_queries
from interfaces.api.filters import (
    parse_ids_with_none,
    parse_int_csv,
    parse_str_csv,
    parse_vocabulary_csv,
)
from interfaces.api.models import DeletedResponse
from interfaces.api.params import TOP_SUBJECTS_LIMIT, SearchTerm, TopSubjectsLimit
from interfaces.api.pipeline_guard import (
    STRUCTURE_CREATE,
    STRUCTURE_DELETE,
    STRUCTURE_FILIATION_CREATE,
    STRUCTURE_FILIATION_DELETE,
    STRUCTURE_NAME_FORM_DELETE,
    STRUCTURE_NAME_FORM_WRITE,
    STRUCTURE_RELATION_WRITE,
    STRUCTURE_UPDATE,
    guarded,
)
from interfaces.api.rate_limit import ExportSlot, export_rate_limit, export_slot

router = APIRouter(prefix="/api/structures", tags=["structures"])


def structure_filters(
    search: SearchTerm = "",
    structure_type: str = Query(""),
    tutelle_id: str = Query(""),
    perimeter_id: str = Query(""),
) -> StructureFilters:
    """Lit les filtres communs à la liste des structures, à ses facettes et à son export.

    Les valeurs multiples se séparent par des virgules. `search` cherche dans le nom, l'acronyme et le code, sans tenir compte des accents. `perimeter_id` accepte la sentinelle `none`, qui retient les structures hors de tout périmètre.
    """
    perimeter_ids, perimeter_none = parse_ids_with_none(perimeter_id, param="perimeter_id")
    return StructureFilters(
        search=search,
        types=parse_vocabulary_csv(
            structure_type, allowed=tuple(StructureType), param="structure_type"
        ),
        tutelle_ids=parse_int_csv(tutelle_id, param="tutelle_id"),
        perimeter_ids=perimeter_ids,
        perimeter_none=perimeter_none,
    )


def partner_filters(
    year: str = Query(""),
    country: str = Query(""),
    type: str = Query(""),  # noqa: A002 — nom du paramètre de requête
) -> StructurePartnerFilters:
    """Lit les filtres communs aux organisations des coauteurs d'une structure et à leurs facettes : année de publication, pays et type d'organisation ROR, valeurs séparées par des virgules."""
    return StructurePartnerFilters(
        years=parse_int_csv(year, param="year"),
        countries=[c.lower() for c in parse_str_csv(country)],
        types=parse_vocabulary_csv(type, allowed=tuple(RorType), param="type"),
    )


Filters = Annotated[StructureFilters, Depends(structure_filters)]


@router.get("", response_model=StructureListResponse)
def list_structures(
    filters: Filters,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    sort: StructureSort = "acronym_asc",
    queries: StructuresQueries = Depends(structures_queries),
) -> StructureListResponse:
    """Liste les structures par page."""
    return queries.list_structures(filters=filters, sort=sort, page=page, per_page=per_page)


@router.get("/all", response_model=list[StructureListItem])
def list_all_structures(
    queries: StructuresQueries = Depends(structures_queries),
) -> list[StructureListItem]:
    """Liste toutes les structures, triées par nom, pour les sélecteurs de structure."""
    return queries.list_all_structures()


@router.get("/facets", response_model=StructuresFacetsResponse)
def structures_facets(
    filters: Filters,
    queries: StructuresQueries = Depends(structures_queries),
) -> StructuresFacetsResponse:
    """Renvoie les décomptes par option des facettes de la liste des structures.

    Chaque facette écarte sa propre dimension de la clause WHERE.
    """
    return queries.structures_facets(filters=filters)


@router.get("/export.csv")
def export_structures_csv(
    filters: Filters,
    sort: StructureSort = "acronym_asc",
    queries: StructuresQueries = Depends(structures_queries),
    _rate_limit: None = Depends(export_rate_limit),
    slot: ExportSlot = Depends(export_slot),
) -> StreamingResponse:
    """Exporte en CSV la liste des structures, aux filtres et au tri de la liste."""
    return csv_response(
        queries.export_structures_csv(filters=filters, sort=sort),
        filename="structures.csv",
        slot=slot,
    )


@router.post("", response_model=StructureOut, dependencies=guarded(STRUCTURE_CREATE))
def create_structure(
    data: StructureCreate,
    structures: StructureService = Depends(structure_service),
) -> StructureOut:
    """Crée une structure. Renvoie 409 si le `code` ou le `ror_id` est déjà utilisé."""
    return StructureOut.model_validate(structures.create_structure(data))


# ── Relations entre structures ───────────────────────────────────


@router.post(
    "/relations",
    response_model=StructureRelationOut,
    dependencies=guarded(STRUCTURE_RELATION_WRITE),
)
def create_relation(
    data: RelationCreate,
    structures: StructureService = Depends(structure_service),
) -> StructureRelationOut:
    """Crée une relation entre une structure et sa structure parente.

    Renvoie 422 si la relation relie une structure à elle-même, ferme un cycle, ou commence après sa fin. Renvoie 409 si la relation existe déjà (même parent, enfant, type et date de début) ou si une structure est inexistante.
    """
    return StructureRelationOut.model_validate(structures.create_relation(data))


@router.put(
    "/relations/{relation_id}",
    response_model=StructureRelationOut,
    dependencies=guarded(STRUCTURE_RELATION_WRITE),
)
def update_relation(
    relation_id: int,
    data: RelationUpdate,
    structures: StructureService = Depends(structure_service),
) -> StructureRelationOut:
    """Met à jour le type ou les dates d'une relation. `null` efface une date. Renvoie 404 si la relation est inconnue."""
    return StructureRelationOut.model_validate(structures.update_relation(relation_id, data))


@router.delete(
    "/relations/{relation_id}",
    response_model=DeletedResponse,
    dependencies=guarded(STRUCTURE_RELATION_WRITE),
)
def delete_relation(
    relation_id: int,
    structures: StructureService = Depends(structure_service),
) -> DeletedResponse:
    """Supprime une relation. Renvoie 404 si elle n'existe pas."""
    structures.delete_relation(relation_id)
    return DeletedResponse()


# ── Filiations entre structures ──────────────────────────────────


@router.post(
    "/filiations",
    response_model=StructureFiliationOut,
    dependencies=guarded(STRUCTURE_FILIATION_CREATE),
)
def create_filiation(
    data: FiliationCreate,
    structures: StructureService = Depends(structure_service),
) -> StructureFiliationOut:
    """Crée une filiation et écrit les dates de validité qu'elle impose : fermeture de la structure d'origine la veille de la date d'effet, ouverture de la structure issue à la date d'effet, selon le type.

    Renvoie 422 si une date déjà saisie diffère de la date imposée. Renvoie 409 si les deux structures sont déjà reliées par une filiation. Renvoie 404 si une structure est inconnue.
    """
    return StructureFiliationOut.model_validate(structures.create_filiation(data))


@router.delete(
    "/filiations/{filiation_id}",
    response_model=DeletedResponse,
    dependencies=guarded(STRUCTURE_FILIATION_DELETE),
)
def delete_filiation(
    filiation_id: int,
    structures: StructureService = Depends(structure_service),
) -> DeletedResponse:
    """Supprime une filiation. Les dates de validité des deux structures restent en place. Renvoie 404 si la filiation est inconnue."""
    structures.delete_filiation(filiation_id)
    return DeletedResponse()


# ── Formes de nom ────────────────────────────────────────────────
# Une forme de nom est une écriture sous laquelle une structure se reconnaît dans le texte brut d'une adresse. La phase `affiliations` les charge toutes et les cherche dans les adresses ; ces routes les éditent.


@router.post(
    "/name-forms", response_model=NameFormOut, dependencies=guarded(STRUCTURE_NAME_FORM_WRITE)
)
def create_name_form(
    data: NameFormCreate,
    structures: StructureService = Depends(structure_service),
) -> NameFormOut:
    """Crée une forme de nom pour une structure, qui sert à la reconnaître dans les adresses.

    Le service normalise `form_text` (accents, casse, ponctuation) avant l'insertion. `is_word_boundary` : la forme doit former un mot entier dans l'adresse. `is_excluding` : la présence de la forme retire la structure du résultat. `requires_context_of` : structures dont l'une doit aussi être reconnue dans l'adresse pour que la forme vaille. Renvoie 409 si `structure_id` désigne une structure inexistante.
    """
    return NameFormOut.model_validate(structures.create_name_form(data))


@router.get("/name-forms/{form_id}", response_model=NameFormOut)
def get_name_form(
    form_id: int,
    queries: StructuresQueries = Depends(structures_queries),
) -> NameFormOut:
    """Renvoie une forme de nom, par son identifiant. Renvoie 404 si elle est inconnue."""
    row = queries.get_name_form(form_id)
    if not row:
        raise HTTPException(status_code=404, detail="Forme de nom introuvable")
    return row


@router.put(
    "/name-forms/{form_id}",
    response_model=NameFormOut,
    dependencies=guarded(STRUCTURE_NAME_FORM_WRITE),
)
def update_name_form(
    form_id: int,
    data: NameFormUpdate,
    structures: StructureService = Depends(structure_service),
) -> NameFormOut:
    """Met à jour les champs fournis d'une forme de nom. Renvoie 404 si elle est inconnue."""
    return NameFormOut.model_validate(structures.update_name_form(form_id, data))


@router.delete(
    "/name-forms/{form_id}",
    response_model=DeletedResponse,
    dependencies=guarded(STRUCTURE_NAME_FORM_DELETE),
)
def delete_name_form(
    form_id: int,
    structures: StructureService = Depends(structure_service),
) -> DeletedResponse:
    """Supprime une forme de nom. Renvoie 404 si elle est inconnue."""
    structures.delete_name_form(form_id)
    return DeletedResponse()


# ── Une structure ────────────────────────────────────────────────


@router.get("/{structure_id}", response_model=StructureDetailResponse)
def get_structure(
    structure_id: int,
    queries: StructuresQueries = Depends(structures_queries),
) -> StructureDetailResponse:
    """Renvoie le détail complet d'une structure : la structure, ses structures parentes et filles, ses prédécesseurs et successeurs, et ses formes de nom. Renvoie 404 si la structure n'existe pas."""
    detail = queries.get_structure_detail(structure_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Structure introuvable")
    return detail


@router.get("/{structure_id}/addresses", response_model=ScopedAddressesResponse)
def get_structure_addresses(
    structure_id: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: StructuresQueries = Depends(structures_queries),
) -> ScopedAddressesResponse:
    """Liste les adresses brutes des contributions des membres de la structure, issues des sources lues par les classements, sur la famille « publications », les plus fréquentes d'abord. Une contribution compte quand elle paraît pendant la présence du membre, ou quand une de ses adresses est rattachée à la structure."""
    return queries.get_structure_addresses(structure_id, page=page, per_page=per_page)


@router.get("/{structure_id}/address-summary", response_model=ScopedAddressSummary)
def get_structure_address_summary(
    structure_id: int,
    queries: StructuresQueries = Depends(structures_queries),
) -> ScopedAddressSummary:
    """Compte, par année, les publications des membres de la structure avec une adresse brute dans une source lue par les classements, sur la famille « publications », puis, par structure, celles dont une adresse brute est rattachée à la structure. Une contribution compte quand elle paraît pendant la présence du membre, ou quand une de ses adresses est rattachée à la structure."""
    return queries.get_structure_address_summary(structure_id)


@router.get("/{structure_id}/partners", response_model=StructurePartnersResponse)
def get_structure_partners(
    structure_id: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    filters: StructurePartnerFilters = Depends(partner_filters),
    queries: StructuresQueries = Depends(structures_queries),
) -> StructurePartnersResponse:
    """Liste les organisations des coauteurs de la structure, classées par nombre de copublications.

    Ce sont les ROR des auteurs de ses publications, ancêtres compris, hors ceux de la structure et de ses tutelles.
    """
    return queries.get_structure_partners(
        structure_id, filters=filters, page=page, per_page=per_page
    )


@router.get("/{structure_id}/partners/facets", response_model=StructurePartnersFacetsResponse)
def get_structure_partners_facets(
    structure_id: int,
    filters: StructurePartnerFilters = Depends(partner_filters),
    queries: StructuresQueries = Depends(structures_queries),
) -> StructurePartnersFacetsResponse:
    """Renvoie les facettes des organisations des coauteurs de la structure : années, pays et types d'organisation."""
    return queries.get_structure_partners_facets(structure_id, filters=filters)


@router.get("/{structure_id}/subjects", response_model=list[SubjectFrequency])
def get_structure_subjects(
    structure_id: int,
    limit: TopSubjectsLimit = TOP_SUBJECTS_LIMIT,
    queries: StructuresQueries = Depends(structures_queries),
) -> list[SubjectFrequency]:
    """Renvoie les sujets les plus fréquents des publications de la structure (nuage de mots)."""
    return queries.get_structure_subjects(structure_id, limit=limit)


@router.get("/{structure_id}/deletion-impact", response_model=StructureDeletionImpact)
def get_structure_deletion_impact(
    structure_id: int,
    queries: StructuresQueries = Depends(structures_queries),
) -> StructureDeletionImpact:
    """Renvoie l'effet de la suppression de la structure, pour la confirmation : formes de nom, relations, filiations, liens adresse-structure confirmés ou rejetés, périmètres ayant la structure pour racine. Renvoie 404 si la structure n'existe pas."""
    impact = queries.get_deletion_impact(structure_id)
    if impact is None:
        raise HTTPException(status_code=404, detail="Structure introuvable")
    return impact


@router.put("/{structure_id}", response_model=StructureOut, dependencies=guarded(STRUCTURE_UPDATE))
def update_structure(
    structure_id: int,
    data: StructureUpdate,
    structures: StructureService = Depends(structure_service),
) -> StructureOut:
    """Met à jour une structure, champ par champ.

    Seuls les champs présents dans le corps de la requête sont écrits ; `null` efface un champ facultatif. Renvoie 404 sur une structure inconnue.
    """
    return StructureOut.model_validate(structures.update_structure(structure_id, data))


@router.delete(
    "/{structure_id}", response_model=DeletedResponse, dependencies=guarded(STRUCTURE_DELETE)
)
def delete_structure(
    structure_id: int,
    structures: StructureService = Depends(structure_service),
) -> DeletedResponse:
    """Supprime une structure, avec ses formes de nom, ses relations, ses filiations et ses liens adresse-structure (`deletion-impact` les compte). Renvoie 404 si elle est inconnue. Une structure disparue se ferme par une date de fin."""
    structures.delete_structure(structure_id)
    return DeletedResponse()

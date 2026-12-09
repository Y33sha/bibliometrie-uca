"""Router des adresses brutes des sources : leur rattachement aux structures et l'attribution de leurs pays. Sert `/api/addresses/*`.

Les lectures passent par `AddressesQueries`, les écritures par le service `AddressService`. Le référentiel des pays est servi par `countries.py`.

Les routes sont groupées par sujet. Dans chaque groupe, les chemins littéraux précèdent ceux à identifiant : déclaré après `/{addr_id}`, un chemin littéral s'y ferait absorber.
"""

from typing import Annotated, cast

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from application.ports.repositories.address_repository import AddressCountryFilter
from application.services.addresses import AddressService
from infrastructure.read_models.addresses.models import (
    AddressDetected,
    AddressesCountriesResponse,
    AddressListFilters,
    AddressListResponse,
    AddressStatsResponse,
    AddressValidation,
    StructurePredicate,
    StructurePredicateOperator,
    TextPredicate,
    TextPredicateMode,
)
from infrastructure.read_models.addresses.queries import AddressesQueries
from infrastructure.read_models.addresses.scoped import lab_members_scope, person_scope
from interfaces.api.deps import (
    address_service,
    addresses_queries,
    bg_propagate_countries,
    bg_propagate_in_perimeter,
)
from interfaces.api.models import (
    AddressPublicationsResponse,
    AddressReviewResponse,
    BatchCountryResponse,
    BatchReviewAction,
    BatchSetCountry,
    BatchUpdatedResponse,
    OkResponse,
    ReviewAction,
    SetCountry,
)
from interfaces.api.params import SearchTerm
from interfaces.api.pipeline_guard import ADDRESS_COUNTRY, ADDRESS_STRUCTURE_REVIEW, guarded

router = APIRouter(prefix="/api/addresses", tags=["addresses"])

# Chaque occurrence répétée a la forme `<opérateur>:<charge>`. Le motif déclare la forme et le vocabulaire : FastAPI refuse une occurrence mal formée par un 422, et le contrat OpenAPI publie le motif.
TextPredicateParam = Annotated[str, Query(pattern=r"^(contains|not_contains):.+$")]
StructurePredicateParam = Annotated[str, Query(pattern=r"^(recognized|not_recognized):\d+(,\d+)*$")]


def _parse_text_predicates(raw: list[str]) -> tuple[TextPredicate, ...]:
    """Découpe les paramètres répétés `text=<mode>:<terme>`, à forme déjà validée."""
    out: list[TextPredicate] = []
    for item in raw:
        mode, _, term = item.partition(":")
        out.append(TextPredicate(mode=cast(TextPredicateMode, mode), term=term))
    return tuple(out)


def _parse_structure_predicates(raw: list[str]) -> tuple[StructurePredicate, ...]:
    """Découpe les paramètres répétés `struct=<operateur>:<id>[,<id>…]`, à forme déjà validée."""
    out: list[StructurePredicate] = []
    for item in raw:
        operator, _, ids_csv = item.partition(":")
        out.append(
            StructurePredicate(
                operator=cast(StructurePredicateOperator, operator),
                structure_ids=tuple(int(x) for x in ids_csv.split(",")),
            )
        )
    return tuple(out)


# ── Rattachement aux structures ──────────────────────────────────


@router.get("", response_model=AddressListResponse)
def list_addresses(
    structure_id: int = Query(...),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    detected: AddressDetected = Query("yes"),
    validation: AddressValidation = Query("pending"),
    text: list[TextPredicateParam] = Query(default=[]),
    struct: list[StructurePredicateParam] = Query(default=[]),
    queries: AddressesQueries = Depends(addresses_queries),
) -> AddressListResponse:
    """Liste les adresses rattachées à une structure, avec des prédicats de texte et de structure combinables."""
    text_predicates = _parse_text_predicates(text)
    structure_predicates = _parse_structure_predicates(struct)

    # `detected=yes` borne la lecture à la structure demandée ; `no` et `all` cherchent les adresses hors de ses rattachements, donc dans toute la base.
    # Croisés avec `pending` ou `all`, qui laissent passer les centaines de milliers d'adresses jamais arbitrées, ils demandent un balayage complet ; `confirmed` et `rejected` se limitent aux arbitrages de cette structure.
    # Un prédicat de texte ou de structure réduit l'ensemble ; sans lui, la lecture est refusée.
    has_narrowing = bool(text_predicates) or bool(structure_predicates)
    if detected in ("no", "all") and not has_narrowing and validation in ("all", "pending"):
        return AddressListResponse(
            total=0,
            page=page,
            per_page=per_page,
            addresses=[],
            requires_search=True,
        )

    filters = AddressListFilters(
        detected=detected,
        validation=validation,
        text_predicates=text_predicates,
        structure_predicates=structure_predicates,
    )
    return queries.list_addresses(
        structure_id=structure_id, filters=filters, page=page, per_page=per_page
    )


@router.get("/stats", response_model=AddressStatsResponse)
def address_stats(
    structure_id: int = Query(...),
    queries: AddressesQueries = Depends(addresses_queries),
) -> AddressStatsResponse:
    """Renvoie les compteurs d'adresses par état de détection et de validation, pour une structure."""
    return queries.address_stats(structure_id)


@router.post(
    "/batch-review",
    response_model=BatchUpdatedResponse,
    dependencies=guarded(ADDRESS_STRUCTURE_REVIEW),
)
def batch_review(
    data: BatchReviewAction,
    bg: BackgroundTasks,
    addresses: AddressService = Depends(address_service),
) -> BatchUpdatedResponse:
    """Confirme, rejette ou réinitialise le lien d'un lot d'adresses à une même structure."""
    updated, changed = addresses.batch_review_structure_link(
        data.address_ids, data.structure_id, data.is_confirmed
    )
    if changed:
        bg.add_task(bg_propagate_in_perimeter, changed)
    return BatchUpdatedResponse(updated=updated)


@router.get("/{addr_id}/publications", response_model=AddressPublicationsResponse)
def get_address_publications(
    addr_id: int,
    limit: int = Query(20, ge=1, le=500),
    person_id: int | None = Query(None),
    lab_id: int | None = Query(None),
    queries: AddressesQueries = Depends(addresses_queries),
) -> AddressPublicationsResponse:
    """Renvoie un échantillon de publications liées à une adresse. `person_id` restreint aux publications de la personne, `lab_id` à celles des membres du laboratoire, parues pendant leur présence ou signées avec le laboratoire ; les deux lisent les sources des classements, sur la famille « publications »."""
    raw_text = queries.get_address_raw_text(addr_id)
    if raw_text is None:
        raise HTTPException(status_code=404, detail="Adresse introuvable")
    scope = (
        person_scope(person_id)
        if person_id is not None
        else lab_members_scope(lab_id)
        if lab_id is not None
        else None
    )
    publications = queries.get_address_publications(addr_id, limit, scope=scope)
    return AddressPublicationsResponse(
        address_id=addr_id, raw_text=raw_text, publications=publications
    )


@router.post(
    "/{addr_id}/review",
    response_model=AddressReviewResponse,
    dependencies=guarded(ADDRESS_STRUCTURE_REVIEW),
)
def review_address(
    addr_id: int,
    action: ReviewAction,
    bg: BackgroundTasks,
    queries: AddressesQueries = Depends(addresses_queries),
    addresses: AddressService = Depends(address_service),
) -> AddressReviewResponse:
    """Confirme, rejette ou réinitialise le lien entre une adresse et une structure.

    Renvoie 404 sur une adresse introuvable.
    """
    if not queries.address_exists(addr_id):
        raise HTTPException(status_code=404, detail="Adresse introuvable")
    changed = addresses.review_structure_link(addr_id, action.structure_id, action.is_confirmed)
    if changed:
        bg.add_task(bg_propagate_in_perimeter, changed)
    structures = queries.get_address_structures(addr_id)
    link = queries.get_structure_link(addr_id, action.structure_id)
    return AddressReviewResponse(
        id=addr_id,
        is_confirmed=link.is_confirmed if link else None,
        is_detected=link.is_detected if link else False,
        structures=structures,
    )


# ── Attribution des pays ─────────────────────────────────────────


@router.get("/countries", response_model=AddressesCountriesResponse)
def list_addresses_countries(
    search: SearchTerm = "",
    has_country: bool | None = Query(None),
    country_code: str = Query(""),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: AddressesQueries = Depends(addresses_queries),
) -> AddressesCountriesResponse:
    """Liste les adresses pour l'attribution de pays."""
    filters = AddressCountryFilter(
        search=search,
        has_country=has_country,
        country_code=country_code,
    )
    return queries.addresses_countries(filters=filters, page=page, per_page=per_page)


@router.post(
    "/batch-country", response_model=BatchCountryResponse, dependencies=guarded(ADDRESS_COUNTRY)
)
def batch_set_country(
    body: BatchSetCountry,
    bg: BackgroundTasks,
    addresses: AddressService = Depends(address_service),
) -> BatchCountryResponse:
    """Ajoute un pays à des adresses, par identifiants ou par filtre.

    Renvoie 422 sur un code pays absent du référentiel, chaîne vide comprise, et sur un appel par filtre sans filtre (`batch_set_country_by_filter`).
    """
    modified_ids = addresses.batch_set_country(
        body.country_code,
        address_ids=body.address_ids,
        search=body.search,
        has_country=body.has_country,
        country_code_filter=body.country_code_filter,
    )
    bg.add_task(bg_propagate_countries, modified_ids)
    return BatchCountryResponse(updated=len(modified_ids))


@router.post("/{addr_id}/country", response_model=OkResponse, dependencies=guarded(ADDRESS_COUNTRY))
def set_address_country(
    addr_id: int,
    body: SetCountry,
    bg: BackgroundTasks,
    addresses: AddressService = Depends(address_service),
) -> OkResponse:
    """Saisit à la main les pays d'une adresse ; une liste vide remet l'adresse aux moyens automatiques.

    Renvoie 422 sur un code pays absent du référentiel, 404 sur une adresse introuvable (`set_country`).
    """
    addresses.set_country(addr_id, body.countries)
    bg.add_task(bg_propagate_countries, [addr_id])
    return OkResponse()

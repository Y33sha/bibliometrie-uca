"""Router des personnes : annuaire, profil, files de triage et décisions de l'administration. Sert `/api/persons/*`.

Les lectures passent par `PersonsQueries`, les écritures par le service `PersonService`. Les décisions sur les contributions sont servies par `contributions.py`.

Les chemins littéraux (`/search`, `/export.csv`, `/facets`, files de triage, registre des identifiants) précèdent tous `/{person_id}`, qui accepterait sinon n'importe lequel comme identifiant.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from application.services.persons import PersonService
from domain.merge import MergedEntity
from domain.persons.identifier_attribution import AttributionOutcome
from domain.persons.person import PersonExclusion
from infrastructure.read_models.addresses.models import (
    ScopedAddressesResponse,
    ScopedAddressSummary,
)
from infrastructure.read_models.persons.models import (
    AmbiguousNameFormsResponse,
    DistinctPersonOut,
    IdentifierConflictsResponse,
    NameDuplicatesResponse,
    NameFormContributionsResponse,
    NameFormSummaryOut,
    PersonFilters,
    PersonListResponse,
    PersonOut,
    PersonProfileResponse,
    PersonSearchResult,
    PersonsFacetsResponse,
    PersonSort,
    PersonThesesResponse,
    SharingPersonOut,
    SuspectAttributionsResponse,
)
from infrastructure.read_models.persons.queries import PersonsQueries
from infrastructure.read_models.subjects.models import SubjectFrequency
from interfaces.api.csv_export import csv_response
from interfaces.api.deps import entity_detail, person_service, persons_queries
from interfaces.api.entity_detail import EntityDetail
from interfaces.api.filters import parse_int_csv, parse_str_csv, parse_vocabulary_csv
from interfaces.api.models import (
    AddIdentifier,
    AddIdentifierResponse,
    DetachContributions,
    DetachContributionsResponse,
    IdentifierStatusResponse,
    MarkDistinctPersons,
    MergeRequest,
    MergeResponse,
    NameFormStatusResponse,
    OkResponse,
    SetPersonExclusion,
    TotalCountResponse,
    UpdateIdentifierStatus,
    UpdateNameFormStatus,
    UpdatePersonName,
)
from interfaces.api.params import (
    MAX_SEARCH_LENGTH,
    TOP_SUBJECTS_LIMIT,
    SearchTerm,
    TextParam,
    TopSubjectsLimit,
)
from interfaces.api.pipeline_guard import (
    CONTRIBUTION_REJECTION,
    DISTINCT_PERSONS,
    PERSON_EXCLUSION,
    PERSON_IDENTIFIER_ADD,
    PERSON_IDENTIFIER_STATUS,
    PERSON_MERGE,
    PERSON_NAME,
    PERSON_NAME_FORM_STATUS,
    guarded,
)
from interfaces.api.rate_limit import ExportSlot, export_rate_limit, export_slot

router = APIRouter(prefix="/api/persons", tags=["persons"])


# ── Listes et facettes ───────────────────────────────────────────

RETAINED = "none"
"""Valeur du filtre `exclusion` qui désigne les personnes retenues."""


def person_filters(
    search: SearchTerm = "",
    category: str = Query(""),
    laboratory: str = Query(""),
    has_orcid: bool | None = Query(None),
    has_idhal: bool | None = Query(None),
    has_idref: bool | None = Query(None),
    has_rh: bool | None = Query(None),
    has_pending_forms: bool | None = Query(None),
    has_pending_identifiers: bool | None = Query(None),
    exclusion: str = Query(""),
    active: bool | None = Query(None),
    lab_id: int | None = Query(None),
) -> PersonFilters:
    """Lit les filtres communs à la liste des personnes et à ses facettes.

    `category`, `laboratory` (identifiants de structures) et `exclusion` acceptent plusieurs valeurs séparées par des virgules. `laboratory` retient les personnes dont une période de présence actuelle est dans l'une des structures. `exclusion` prend des motifs d'exclusion et `none` pour les personnes retenues ; omis, il laisse tout passer, et l'annuaire public pose `exclusion=none`. `active=true` retient les personnes qui ont une contribution ou une fiche RH ; l'annuaire public le pose aussi. `lab_id` restreint aux personnes d'un laboratoire (période de présence ou contribution d'auteur), et leurs dénombrements aux contributions du laboratoire.
    """
    return PersonFilters(
        search=search,
        categories=parse_str_csv(category),
        laboratories=parse_int_csv(laboratory, param="laboratory"),
        has_orcid=has_orcid,
        has_idhal=has_idhal,
        has_idref=has_idref,
        has_rh=has_rh,
        has_pending_forms=has_pending_forms,
        has_pending_identifiers=has_pending_identifiers,
        exclusions=[
            None if v == RETAINED else PersonExclusion(v)
            for v in parse_vocabulary_csv(
                exclusion,
                allowed={RETAINED, *(e.value for e in PersonExclusion)},
                param="exclusion",
            )
        ],
        active=active,
        lab_id=lab_id,
    )


@router.get("/search", response_model=list[PersonSearchResult])
def search_persons(
    search: str = Query("", min_length=2, max_length=MAX_SEARCH_LENGTH),
    limit: int = Query(10, ge=1, le=30),
    queries: PersonsQueries = Depends(persons_queries),
) -> list[PersonSearchResult]:
    """Recherche des personnes pour l'autocomplétion."""
    return queries.search_persons(search=search, limit=limit)


@router.get("", response_model=PersonListResponse)
def list_persons(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    sort: PersonSort = Query("name_asc"),
    filters: PersonFilters = Depends(person_filters),
    queries: PersonsQueries = Depends(persons_queries),
) -> PersonListResponse:
    """Liste les personnes par page.

    L'annuaire public et la liste de l'administration appellent tous deux cette lecture, avec des filtres différents.
    """
    return queries.list_persons(filters=filters, page=page, per_page=per_page, sort=sort)


@router.get("/export.csv")
def export_persons_csv(
    sort: PersonSort = Query("name_asc"),
    filters: PersonFilters = Depends(person_filters),
    queries: PersonsQueries = Depends(persons_queries),
    _rate_limit: None = Depends(export_rate_limit),
    slot: ExportSlot = Depends(export_slot),
) -> StreamingResponse:
    """Exporte en CSV la liste des personnes, aux filtres et au tri de la liste."""
    return csv_response(
        queries.export_persons_csv(filters=filters, sort=sort),
        filename="chercheurs.csv",
        slot=slot,
    )


@router.get("/facets", response_model=PersonsFacetsResponse)
def persons_facets(
    filters: PersonFilters = Depends(person_filters),
    queries: PersonsQueries = Depends(persons_queries),
) -> PersonsFacetsResponse:
    """Renvoie les facettes dynamiques de la liste des personnes : chaque facette décompte sous les autres filtres."""
    return queries.persons_facets(filters=filters)


# ── Files de triage ──────────────────────────────────────────────


@router.get("/ambiguous-name-forms/count", response_model=TotalCountResponse)
def ambiguous_name_forms_count(
    queries: PersonsQueries = Depends(persons_queries),
) -> TotalCountResponse:
    """Renvoie le compteur de l'onglet « Formes ambiguës » (badge)."""
    return TotalCountResponse(total=queries.ambiguous_name_forms_count())


@router.get("/ambiguous-name-forms", response_model=AmbiguousNameFormsResponse)
def ambiguous_name_forms(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: PersonsQueries = Depends(persons_queries),
) -> AmbiguousNameFormsResponse:
    """Liste par page les formes de nom d'au moins deux personnes, avec au moins un lien en attente."""
    return queries.ambiguous_name_forms(page=page, per_page=per_page)


@router.get("/identifier-conflicts/count", response_model=TotalCountResponse)
def identifier_conflicts_count(
    queries: PersonsQueries = Depends(persons_queries),
) -> TotalCountResponse:
    """Renvoie le compteur de l'onglet « Conflits d'identifiant » (badge)."""
    return TotalCountResponse(total=queries.identifier_conflicts_count())


@router.get("/identifier-conflicts", response_model=IdentifierConflictsResponse)
def identifier_conflicts(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: PersonsQueries = Depends(persons_queries),
) -> IdentifierConflictsResponse:
    """Liste par page les paires de personnes partageant un identifiant brut (ORCID, IdRef, hal_person_id ou idHAL).

    Ce sont des doublons probables ou des erreurs d'attribution, tranchés par l'administration.
    """
    return queries.identifier_conflicts(page=page, per_page=per_page)


@router.get("/name-duplicates/count", response_model=TotalCountResponse)
def name_duplicates_count(
    queries: PersonsQueries = Depends(persons_queries),
) -> TotalCountResponse:
    """Renvoie le compteur de l'onglet « Doublons par nom » (badge)."""
    return TotalCountResponse(total=queries.name_duplicates_count())


@router.get("/name-duplicates", response_model=NameDuplicatesResponse)
def name_duplicates(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: PersonsQueries = Depends(persons_queries),
) -> NameDuplicatesResponse:
    """Liste par page les paires de personnes aux noms compatibles, triées par force de réseau : co-auteurs, publications co-signées, laboratoires et revues en commun.

    Les doublons probables viennent en tête, les homonymes en fin.
    """
    return queries.name_duplicates(page=page, per_page=per_page)


@router.get("/suspect-attributions/count", response_model=TotalCountResponse)
def suspect_attributions_count(
    queries: PersonsQueries = Depends(persons_queries),
) -> TotalCountResponse:
    """Renvoie le compteur de l'onglet « Attributions suspectes » (badge)."""
    return TotalCountResponse(total=queries.suspect_attributions_count())


@router.get("/suspect-attributions", response_model=SuspectAttributionsResponse)
def suspect_attributions(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: PersonsQueries = Depends(persons_queries),
) -> SuspectAttributionsResponse:
    """Liste par page les attributions suspectes en attente, groupées par personne et par motif : cluster isolé de ses publications, ou publications proches des publications rejetées pour elle.

    Chaque groupe donne les unités de la fiche RH de la personne, et chaque publication les structures rattachées à ses adresses. L'administration rejette un groupe (`detach-contributions`) ou le confirme par l'épinglage de ses contributions (`/contributions/orphans/batch-assign`).
    """
    return queries.suspect_attributions(page=page, per_page=per_page)


@router.post("/mark-distinct", response_model=OkResponse, dependencies=guarded(DISTINCT_PERSONS))
def mark_persons_distinct(
    body: MarkDistinctPersons,
    persons: PersonService = Depends(person_service),
) -> OkResponse:
    """Marque deux personnes comme distinctes : les files de triage par nom et par identifiant écartent la paire.

    Renvoie 422 sur deux identifiants égaux (`mark_distinct`).
    """
    persons.mark_distinct(body.person_id_a, body.person_id_b)
    return OkResponse()


# ── Registre des identifiants ────────────────────────────────────


@router.patch(
    "/identifiers/{ident_id}/status",
    response_model=IdentifierStatusResponse,
    dependencies=guarded(PERSON_IDENTIFIER_STATUS),
)
def update_identifier_status(
    ident_id: int,
    body: UpdateIdentifierStatus,
    persons: PersonService = Depends(person_service),
) -> IdentifierStatusResponse:
    """Met à jour le statut d'un identifiant (pending/confirmed/rejected).

    Une confirmation ou un rejet s'étend aux identifiants `pending` de la même personne présents dans les mêmes comptes HAL ; `propagated` les compte. Un rejet marque les contributions rattachées à la personne par ses identifiants rejetés : leur personne est redécidée à l'exécution suivante du pipeline.

    Renvoie 404 sur un identifiant introuvable (`update_identifier_status`).
    """
    result = persons.update_identifier_status(ident_id, body.status)
    return IdentifierStatusResponse(
        id=result.id, status=result.status, propagated=result.propagated
    )


# ── Une personne : lectures ──────────────────────────────────────


@router.get("/{person_id}", response_model=PersonProfileResponse)
def person_profile(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
    detail: EntityDetail = Depends(entity_detail(MergedEntity.PERSON)),
) -> PersonProfileResponse:
    """Renvoie le profil public complet d'une personne."""
    return detail.found(queries.person_profile(person_id))


@router.get("/{person_id}/curation", response_model=PersonOut)
def person_curation(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
) -> PersonOut:
    """Renvoie une personne sous la projection de la liste de l'administration : drapeau de rejet, identifiants avec leur statut et leur source, formes de nom avec leur état d'arbitrage.

    Alimente le panneau latéral ouvert directement par son URL, hors de la liste qui contient d'ordinaire ces données.
    """
    person = queries.person_curation(person_id)
    if person is None:
        raise HTTPException(status_code=404, detail="Personne introuvable")
    return person


@router.get("/{person_id}/theses", response_model=PersonThesesResponse)
def person_theses(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
) -> PersonThesesResponse:
    """Liste les thèses liées à cette personne par un rôle autre qu'auteur."""
    return queries.person_theses(person_id)


@router.get("/{person_id}/addresses", response_model=ScopedAddressesResponse)
def person_addresses(
    person_id: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    queries: PersonsQueries = Depends(persons_queries),
) -> ScopedAddressesResponse:
    """Liste les adresses brutes des contributions sources de cette personne, issues des sources lues par les classements, sur les publications de la famille « publications », les plus fréquentes d'abord."""
    return queries.person_addresses(person_id, page=page, per_page=per_page)


@router.get("/{person_id}/address-summary", response_model=ScopedAddressSummary)
def person_address_summary(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
) -> ScopedAddressSummary:
    """Compte, par année, les publications de cette personne de la famille « publications » avec une adresse brute dans une source lue par les classements, puis, par structure, celles dont une adresse brute est rattachée à la structure."""
    return queries.person_address_summary(person_id)


@router.get("/{person_id}/subjects", response_model=list[SubjectFrequency])
def person_subjects(
    person_id: int,
    limit: TopSubjectsLimit = TOP_SUBJECTS_LIMIT,
    queries: PersonsQueries = Depends(persons_queries),
) -> list[SubjectFrequency]:
    """Renvoie les sujets les plus fréquents des publications de cette personne (nuage de mots)."""
    return queries.person_subjects(person_id, limit=limit)


@router.get("/{person_id}/sharing-name-forms", response_model=list[SharingPersonOut])
def persons_sharing_name_form(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
) -> list[SharingPersonOut]:
    """Liste les personnes partageant au moins une forme de nom avec celle-ci, candidates à la fusion."""
    return queries.persons_sharing_name_form(person_id)


@router.get("/{person_id}/distinct-persons", response_model=list[DistinctPersonOut])
def distinct_persons(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
) -> list[DistinctPersonOut]:
    """Liste les personnes déclarées distinctes de celle-ci."""
    return queries.distinct_persons(person_id)


@router.get("/{person_id}/name-forms", response_model=list[NameFormSummaryOut])
def person_name_forms(
    person_id: int,
    queries: PersonsQueries = Depends(persons_queries),
) -> list[NameFormSummaryOut]:
    """Liste les formes de nom de la personne, avec leur état d'arbitrage.

    Servies à part de la liste : seule la fiche d'une personne les affiche.
    """
    return queries.person_name_forms(person_id)


@router.get("/{person_id}/name-form-contributions", response_model=NameFormContributionsResponse)
def name_form_contributions(
    person_id: int,
    name_form: TextParam = Query(...),
    queries: PersonsQueries = Depends(persons_queries),
) -> NameFormContributionsResponse:
    """Renvoie les contributions sources d'une forme de nom, et les autres personnes qui la partagent."""
    return queries.name_form_contributions(person_id, name_form)


# ── Une personne : identifiants ──────────────────────────────────


@router.post(
    "/{person_id}/identifiers",
    response_model=AddIdentifierResponse,
    dependencies=guarded(PERSON_IDENTIFIER_ADD),
)
def add_person_identifier(
    person_id: int,
    data: AddIdentifier,
    queries: PersonsQueries = Depends(persons_queries),
    persons: PersonService = Depends(person_service),
) -> AddIdentifierResponse:
    """Ajoute à la main un identifiant (ORCID, idHAL ou IdRef) à une personne.

    La décision (insertion, idempotence, réattribution, conflit) appartient à `add_identifier`, avec l'origine manuelle par défaut (`IdentifierOrigin.MANUAL`). Le service refuse alors les types non attribuables à la main, et vérifie l'existence de la personne.

    Renvoie 404 sur une personne absente (`NotFoundError`), 409 sur un identifiant détenu par une autre personne, 422 sur un type ou une valeur refusés (`ValidationError`).
    """
    result = persons.add_identifier(person_id, data.id_type, data.id_value)
    if result.outcome is AttributionOutcome.ALREADY_EXISTS:
        return AddIdentifierResponse(added=False, reason="already_exists")
    return AddIdentifierResponse(
        added=True,
        id_type=data.id_type,
        id_value=result.id_value,
        reassigned=result.outcome is AttributionOutcome.REASSIGNED or None,
    )


# ── Une personne : exclusion, renommage, fusion, distinction, détachement ─


@router.patch(
    "/{person_id}/exclusion", response_model=OkResponse, dependencies=guarded(PERSON_EXCLUSION)
)
def set_person_exclusion(
    person_id: int,
    body: SetPersonExclusion,
    persons: PersonService = Depends(person_service),
) -> OkResponse:
    """Exclut une personne pour le motif donné, ou la retient avec `exclusion: null`.

    Renvoie 422 sur l'exclusion d'une personne qui a une fiche RH, 404 sur une personne introuvable (`set_exclusion`).
    """
    persons.set_exclusion(person_id, body.exclusion)
    return OkResponse()


@router.patch("/{person_id}/name", response_model=OkResponse, dependencies=guarded(PERSON_NAME))
def update_person_name(
    person_id: int,
    body: UpdatePersonName,
    persons: PersonService = Depends(person_service),
) -> OkResponse:
    """Modifie le nom et le prénom d'une personne.

    Renvoie 422 sans nom de famille, 404 sur une personne introuvable (`update_name`).
    """
    persons.update_name(person_id, body.last_name, body.first_name)
    return OkResponse()


@router.post("/{person_id}/merge", response_model=MergeResponse, dependencies=guarded(PERSON_MERGE))
def merge_persons(
    person_id: int,
    body: MergeRequest,
    persons: PersonService = Depends(person_service),
) -> MergeResponse:
    """Fusionne une autre personne (source) dans celle-ci (target).

    Si seule la source a une fiche RH, les rôles s'inversent : la réponse donne les rôles appliqués. Renvoie 422 sur deux identifiants égaux, 404 sur une personne introuvable, 409 si les deux ont une fiche RH (`merge_person`).
    """
    target_id, source_id = persons.merge_person(person_id, body.source_id)
    return MergeResponse(merged=True, source_id=source_id, target_id=target_id)


@router.delete(
    "/{person_id}/distinct-persons/{other_id}",
    response_model=OkResponse,
    dependencies=guarded(DISTINCT_PERSONS),
)
def unmark_persons_distinct(
    person_id: int,
    other_id: int,
    persons: PersonService = Depends(person_service),
) -> OkResponse:
    """Annule la décision qui déclare les deux personnes distinctes : les files de triage peuvent de nouveau présenter la paire."""
    persons.unmark_distinct(person_id, other_id)
    return OkResponse()


@router.post(
    "/{person_id}/detach-contributions",
    response_model=DetachContributionsResponse,
    dependencies=guarded(CONTRIBUTION_REJECTION),
)
def detach_contributions(
    person_id: int,
    body: DetachContributions,
    persons: PersonService = Depends(person_service),
) -> DetachContributionsResponse:
    """Rejette durablement les paires (publication, personne) des publications choisies, et supprime les formes de nom devenues sans objet."""
    return DetachContributionsResponse.model_validate(
        persons.detach_contributions(person_id, body.publication_ids)
    )


@router.patch(
    "/{person_id}/name-forms/status",
    response_model=NameFormStatusResponse,
    dependencies=guarded(PERSON_NAME_FORM_STATUS),
)
def update_name_form_status(
    person_id: int,
    body: UpdateNameFormStatus,
    persons: PersonService = Depends(person_service),
) -> NameFormStatusResponse:
    """Met à jour le statut d'une forme de nom : `pending`, `confirmed` ou `rejected`.

    Une forme rejetée sort durablement du rattachement par nom. Les contributions de la personne rattachées par cette forme sont marquées : leur personne est redécidée à l'exécution suivante du pipeline. Une forme confirmée valide le lien, et corrobore les rattachements par identifiant, faits sans test du nom.
    """
    row = persons.update_name_form_status(person_id, body.name_form, body.status)
    return NameFormStatusResponse(**row)

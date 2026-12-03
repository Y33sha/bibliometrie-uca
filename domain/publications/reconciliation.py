"""Réconciliation des publications : rattachement, fusion et scission, en une seule décision.

Les enregistrements sources du voisinage se répartissent en partitions : composantes connexes de clés de confirmation, coupées par leurs clés de partition. Une clé de partition est un DOI (`partition_dois`) ou un enregistrement source d'une source à publications distinctes (`DISTINCT_PUBLICATION_SOURCES`), comme une famille de brevets OPS. Une composante à une clé de partition au plus reste entière. Dans une composante à plusieurs clés de partition, un enregistrement source d'une source à publications distinctes est sa propre clé de partition. Un autre enregistrement source rejoint la partition de son DOI `primary` ou `derived`, à défaut celle de l'unique clé de partition parmi ses DOI `secondary` (`doi_among`). Un enregistrement source dérivé suit la clé de partition de son parent, l'enregistrement source dont l'identifiant primaire est son identifiant dérivé. Les enregistrements sources restants forment des sous-composantes par leurs clés de confirmation partagées. Une sous-composante reliée à une seule clé de partition rejoint sa partition. Une sous-composante reliée à plusieurs clés de partition fait le pont entre elles : elle rejoint l'unique partition de même type de document, à défaut elle forme sa propre partition.

Un DOI appartient à une seule partition. Un DOI partagé par plusieurs partitions reste à celle qui l'a en rôle fort, et les enregistrements sources des autres le perdent. Un DOI fort dans aucune partition est retiré de toutes. Le voisinage se repartitionne ensuite sans ces DOI.

Chaque partition aboutit sur une seule publication cible : celle qui a déjà son DOI, sinon celle du plus petit enregistrement source rattaché. Une partition privée de cette publication par une autre partition reprend une autre publication de ses enregistrements sources, restée libre. La publication cible garde son identifiant, et donc les corrections faites à la main. Une partition d'enregistrements sources orphelins, sans publication, en crée une si l'un d'eux est dans le périmètre ; sinon, elle reste orpheline. Un enregistrement source écarté (`is_matchable`) ou d'un type de document exclu (`OUT_OF_SCOPE_DOC_TYPES`) n'entre dans aucune partition, et quitte sa publication. Les types de `PARTITIONED_OUT_OF_SCOPE_DOC_TYPES` entrent dans les partitions : une partition faite seulement de ces types et d'enregistrements d'agrégateurs de types génériques (`GENERIC_DOC_TYPES`) reste sans publication, et dans une autre partition ils quittent la publication.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import NamedTuple

from domain.entity_resolution import connected_components
from domain.publications.metadata import has_minimal_publication_metadata
from domain.publications.scope import (
    GENERIC_DOC_TYPES,
    OUT_OF_SCOPE_DOC_TYPES,
    PARTITIONED_OUT_OF_SCOPE_DOC_TYPES,
)
from domain.source_records.keys import Derivation, DoiKeys, doi_among, partition_dois
from domain.sources.registry import AGGREGATOR_SOURCES, DISTINCT_PUBLICATION_SOURCES

MANUAL_MERGE_KEY = "manual_merge"
"""Nom de clé des jetons de fusion manuelle, valeur de clé = identifiant de la fusion manuelle."""


class PartitionKey(NamedTuple):
    """Clé de partition : un DOI, ou un enregistrement source d'une source à publications distinctes. Deux clés de partition distinctes désignent deux publications distinctes."""

    kind: str
    """`doi` ou `record`."""
    value: str
    """DOI, ou clé de l'enregistrement source (`record_key`)."""


_DOI, _RECORD = "doi", "record"


def record_key(source: str, source_id: str) -> str | None:
    """Renvoie la clé `source:identifiant` d'un enregistrement source d'une source à publications distinctes (`DISTINCT_PUBLICATION_SOURCES`), `None` pour une autre source."""
    return f"{source}:{source_id}" if source in DISTINCT_PUBLICATION_SOURCES else None


def manual_merge_tokens(manual_merge_ids: Iterable[int]) -> frozenset[tuple[str, str]]:
    """Renvoie les jetons des fusions manuelles d'un enregistrement source. Le clustering les traite comme des clés de confirmation."""
    return frozenset(
        (MANUAL_MERGE_KEY, str(manual_merge_id)) for manual_merge_id in manual_merge_ids
    )


@dataclass(frozen=True, slots=True)
class ReconcileMember:
    """Enregistrement source du voisinage de réconciliation.

    `in_perimeter`, `title_normalized`, `publication_year` et `doc_type` servent seulement à décider la création d'une publication.
    """

    source_record_id: int
    publication_id: int | None
    """Publication de l'enregistrement source, `None` s'il est orphelin."""
    publication_doi: str | None
    """DOI de la publication, `None` pour un enregistrement source orphelin."""
    doi_keys: DoiKeys
    """DOI actifs de rôle autre que `related`, qui déterminent la partition."""
    tokens: frozenset[tuple[str, str]]
    """Clés de confirmation et jetons de fusion manuelle."""
    derivation: Derivation = Derivation()
    """Identifiants primaires et identifiant dérivé, qui relient un enregistrement source dérivé à son parent."""
    record_key: str | None = None
    """Clé `source:identifiant` d'un enregistrement source d'une source à publications distinctes (`record_key`), `None` pour un autre."""
    in_perimeter: bool = False
    title_normalized: str | None = None
    publication_year: int | None = None
    doc_type: str | None = None
    matchable: bool = True
    """L'enregistrement source entre dans la réconciliation (`is_matchable`)."""
    source: str | None = None

    @property
    def admitted(self) -> bool:
        """Vrai si l'enregistrement source entre dans les partitions : il entre dans la réconciliation (`is_matchable`), et son type de document est retenu (`OUT_OF_SCOPE_DOC_TYPES`) ou entre dans les partitions (`PARTITIONED_OUT_OF_SCOPE_DOC_TYPES`). Un erratum qui partage une clé avec l'article corrigé reste ainsi hors de sa publication."""
        return self.matchable and (
            self.doc_type not in OUT_OF_SCOPE_DOC_TYPES
            or self.doc_type in PARTITIONED_OUT_OF_SCOPE_DOC_TYPES
        )

    @property
    def partitioned_out_of_scope(self) -> bool:
        """Vrai pour un type exclu qui entre dans les partitions (`PARTITIONED_OUT_OF_SCOPE_DOC_TYPES`)."""
        return self.doc_type in PARTITIONED_OUT_OF_SCOPE_DOC_TYPES

    @property
    def generic(self) -> bool:
        """Vrai pour un enregistrement source d'un agrégateur (`AGGREGATOR_SOURCES`) de type générique (`GENERIC_DOC_TYPES`) ou sans type."""
        return self.source in AGGREGATOR_SOURCES and (
            self.doc_type is None or self.doc_type in GENERIC_DOC_TYPES
        )

    @property
    def materializable(self) -> bool:
        """Vrai si l'enregistrement source a un titre et une année."""
        return has_minimal_publication_metadata(self.title_normalized, self.publication_year)


@dataclass(frozen=True, slots=True)
class PublicationGroup:
    """Enregistrements sources à rattacher à une seule publication."""

    target_publication_id: int | None
    """Publication cible, ou `None` pour créer une publication."""
    source_record_ids: tuple[int, ...]
    doi: str | None = None
    """Clé de partition DOI de la partition."""


@dataclass(frozen=True, slots=True)
class DissolvedPublication:
    """Publication vidée de ses enregistrements sources par une fusion."""

    publication_id: int
    successor_publication_id: int
    """Publication qui reçoit son plus petit enregistrement source, et ses paiements APC."""


@dataclass(frozen=True, slots=True)
class ReconcilePlan:
    """Plan de réconciliation : groupes à rattacher, publications dissoutes, enregistrements sources à détacher de leur publication, DOI à retirer. Un enregistrement source se détache s'il est écarté, ou si sa partition perd sa publication sans pouvoir en fonder une, faute d'année."""

    groups: tuple[PublicationGroup, ...]
    dissolved: tuple[DissolvedPublication, ...]
    detached: tuple[int, ...] = ()
    doi_removals: tuple[tuple[int, str], ...] = ()
    """DOI retirés par `_unique_doi_partitions`, en couples (enregistrement source, DOI cible appliquée)."""


def _derived_partition_keys(
    members: list[ReconcileMember], own_keys: Mapping[int, PartitionKey | None]
) -> dict[int, PartitionKey]:
    """Renvoie la clé de partition suivie par chaque enregistrement source dérivé : celle de son parent. Sans parent parmi `members`, les enregistrements sources de même identifiant dérivé suivent l'unique clé de partition parmi les leurs."""
    parents = {m.derivation.primary: m for m in members if m.derivation.primary is not None}
    families: dict[tuple[str, str], list[ReconcileMember]] = defaultdict(list)
    for m in members:
        if m.derivation.derived is not None:
            families[m.derivation.derived].append(m)
    followed: dict[int, PartitionKey] = {}
    for derived, family in families.items():
        if (parent := parents.get(derived)) is not None:
            partition_key = own_keys[parent.source_record_id]
        else:
            candidates = {k for m in family if (k := own_keys[m.source_record_id]) is not None}
            partition_key = next(iter(candidates)) if len(candidates) == 1 else None
        if partition_key is not None:
            followed.update(dict.fromkeys((m.source_record_id for m in family), partition_key))
    return followed


def _components(members: list[ReconcileMember]) -> list[list[ReconcileMember]]:
    """Renvoie les composantes connexes de `members`, reliés par leurs clés partagées."""
    by_id = {m.source_record_id: m for m in members}
    components = connected_components([(m.source_record_id, m.tokens) for m in members])
    return [[by_id[source_record_id] for source_record_id in c] for c in components]


def _doc_types(members: Iterable[ReconcileMember]) -> set[str]:
    return {m.doc_type for m in members if m.doc_type is not None}


def _bridge_partition_key(
    bridge: list[ReconcileMember],
    by_partition_key: Mapping[PartitionKey, list[ReconcileMember]],
    partition_keys_by_token: Mapping[tuple[str, str], set[PartitionKey]],
) -> PartitionKey | None:
    """Renvoie la clé de partition rejointe par une sous-composante sans clé de partition : l'unique clé de partition reliée à elle par une fusion manuelle, à défaut l'unique clé de partition reliée à elle par une clé de confirmation, à défaut l'unique clé de partition reliée qui partage un type de document avec elle. `None` sans clé de partition unique."""
    merged = {
        k
        for m in bridge
        for t in m.tokens
        if t[0] == MANUAL_MERGE_KEY
        for k in partition_keys_by_token.get(t, ())
    }
    if len(merged) == 1:
        return next(iter(merged))
    linked = {k for m in bridge for t in m.tokens for k in partition_keys_by_token.get(t, ())}
    if len(linked) == 1:
        return next(iter(linked))
    doc_types = _doc_types(bridge)
    same_type = {k for k in linked if _doc_types(by_partition_key[k]) & doc_types}
    return next(iter(same_type)) if len(same_type) == 1 else None


def _own_partition_key(member: ReconcileMember, dois: frozenset[str]) -> PartitionKey | None:
    """Renvoie la clé de partition d'un enregistrement source : sa clé d'enregistrement source (`record_key`), à défaut le DOI de `dois` rejoint (`doi_among`)."""
    if member.record_key is not None:
        return PartitionKey(_RECORD, member.record_key)
    doi = doi_among(member.doi_keys, dois)
    return PartitionKey(_DOI, doi) if doi is not None else None


def _partitions(
    members: list[ReconcileMember],
) -> list[tuple[PartitionKey | None, list[ReconcileMember]]]:
    """Renvoie les partitions du voisinage, avec leur clé de partition, `None` pour une partition sans clé de partition. Dans une composante à plusieurs clés de partition, une sous-composante sans clé de partition rejoint la partition désignée par `_bridge_partition_key`."""
    partitions: list[tuple[PartitionKey | None, list[ReconcileMember]]] = []
    for comp in _components(members):
        dois = partition_dois(m.doi_keys for m in comp)
        partition_keys = {PartitionKey(_DOI, d) for d in dois} | {
            PartitionKey(_RECORD, m.record_key) for m in comp if m.record_key is not None
        }
        if len(partition_keys) <= 1:
            partitions.append((next(iter(partition_keys), None), comp))
            continue
        own_keys = {m.source_record_id: _own_partition_key(m, dois) for m in comp}
        followed = _derived_partition_keys(comp, own_keys)
        by_partition_key: dict[PartitionKey, list[ReconcileMember]] = defaultdict(list)
        without_key: list[ReconcileMember] = []
        for m in comp:
            partition_key = followed.get(m.source_record_id, own_keys[m.source_record_id])
            if partition_key is None:
                without_key.append(m)
            else:
                by_partition_key[partition_key].append(m)
        partition_keys_by_token: dict[tuple[str, str], set[PartitionKey]] = defaultdict(set)
        for partition_key, part in by_partition_key.items():
            for m in part:
                for t in m.tokens:
                    partition_keys_by_token[t].add(partition_key)
        bridges = [
            (_bridge_partition_key(bridge, by_partition_key, partition_keys_by_token), bridge)
            for bridge in _components(without_key)
        ]
        for partition_key, bridge in bridges:
            if partition_key is not None:
                by_partition_key[partition_key].extend(bridge)
        partitions.extend((k, by_partition_key[k]) for k in sorted(by_partition_key))
        partitions.extend((None, bridge) for k, bridge in bridges if k is None)
    return partitions


def _without_dois(member: ReconcileMember, dois: frozenset[str]) -> ReconcileMember:
    """Renvoie le membre privé des DOI `dois`, dans ses clés DOI et dans ses jetons."""
    keys = member.doi_keys
    return replace(
        member,
        doi_keys=DoiKeys(keys.strong - dois, keys.weak - dois, keys.doc_type),
        tokens=member.tokens - {("doi", d) for d in dois},
    )


def _shared_doi_removals(
    partitions: list[tuple[PartitionKey | None, list[ReconcileMember]]],
) -> dict[int, set[str]]:
    """Renvoie les DOI à retirer, par enregistrement source, pour qu'aucun DOI n'appartienne à deux partitions. Un DOI partagé reste à la partition de son plus petit enregistrement source qui l'a en rôle fort. Les membres des autres partitions le perdent. Un DOI fort dans aucune partition est retiré de toutes."""
    holders: dict[str, dict[int, list[ReconcileMember]]] = defaultdict(lambda: defaultdict(list))
    for index, (_, part) in enumerate(partitions):
        for m in part:
            for doi in m.doi_keys.all:
                holders[doi][index].append(m)
    removals: dict[int, set[str]] = defaultdict(set)
    for doi, by_partition in holders.items():
        if len(by_partition) < 2:
            continue
        strong = [
            (m.source_record_id, index)
            for index, part in by_partition.items()
            for m in part
            if doi in m.doi_keys.strong
        ]
        keeper = min(strong)[1] if strong else None
        for index, part in by_partition.items():
            if index != keeper:
                for m in part:
                    removals[m.source_record_id].add(doi)
    return removals


def _unique_doi_partitions(
    members: list[ReconcileMember],
) -> tuple[list[tuple[PartitionKey | None, list[ReconcileMember]]], dict[int, set[str]]]:
    """Renvoie les partitions du voisinage (`_partitions`), sans DOI commun à deux partitions, et les DOI retirés par enregistrement source (`_shared_doi_removals`). Un retrait change les liens entre enregistrements sources : le voisinage se repartitionne, jusqu'à ce qu'aucun DOI ne soit partagé. Chaque tour retire au moins un DOI."""
    removed: dict[int, set[str]] = defaultdict(set)
    while True:
        partitions = _partitions(members)
        removals = _shared_doi_removals(partitions)
        if not removals:
            return partitions, removed
        members = [
            _without_dois(m, frozenset(removals[m.source_record_id]))
            if m.source_record_id in removals
            else m
            for m in members
        ]
        for source_record_id, dois in removals.items():
            removed[source_record_id] |= dois


def _without_out_of_scope(
    partitions: list[tuple[PartitionKey | None, list[ReconcileMember]]],
) -> tuple[list[tuple[PartitionKey | None, list[ReconcileMember]]], frozenset[int]]:
    """Renvoie les partitions privées des enregistrements sources mis de côté, et ces enregistrements sources.

    Une partition faite seulement de types de `PARTITIONED_OUT_OF_SCOPE_DOC_TYPES` et d'enregistrements sources génériques (`ReconcileMember.generic`) est mise de côté entière. Dans une autre partition, seuls les enregistrements sources de `PARTITIONED_OUT_OF_SCOPE_DOC_TYPES` sont mis de côté.
    """
    kept: list[tuple[PartitionKey | None, list[ReconcileMember]]] = []
    set_aside: set[int] = set()
    for partition_key, part in partitions:
        out_of_scope = [m for m in part if m.partitioned_out_of_scope]
        if not out_of_scope:
            kept.append((partition_key, part))
            continue
        if all(m.partitioned_out_of_scope or m.generic for m in part):
            set_aside.update(m.source_record_id for m in part)
            continue
        set_aside.update(m.source_record_id for m in out_of_scope)
        kept.append((partition_key, [m for m in part if not m.partitioned_out_of_scope]))
    return kept, frozenset(set_aside)


def _doi_of(partition_key: PartitionKey | None) -> str | None:
    """Renvoie le DOI d'une clé de partition DOI, `None` pour une clé d'enregistrement source ou une partition sans clé de partition."""
    return partition_key.value if partition_key is not None and partition_key.kind == _DOI else None


class _Claim(NamedTuple):
    """Revendication d'une partition."""

    candidates: tuple[int, ...]
    """Publications revendiquées, par ordre de préférence ; vide pour une création."""
    strong: bool
    """Vrai si la première publication revendiquée a le DOI de la partition."""
    source_record_ids: tuple[int, ...]
    """Enregistrements sources de la partition, triés."""
    doi: str | None = None
    """Clé de partition DOI de la partition."""


def _claim(
    doi: str | None, part: list[ReconcileMember], existing_publication_by_doi: dict[str, int]
) -> _Claim | None:
    """Renvoie la revendication d'une partition, ou `None` si la partition reste orpheline. `doi` est sa clé de partition DOI.

    - Partition avec des enregistrements sources rattachés : la publication qui a son DOI (revendication forte), puis les publications de ses enregistrements sources, dans l'ordre de leur plus petit enregistrement source.
    - Partition d'orphelins : création, si un membre est dans le périmètre et un membre a un titre et une année.

    Une publication qui a déjà le DOI de la partition sans membre dans le voisinage (`existing_publication_by_doi`) reste la publication cible : une publication créée au même DOI heurterait la contrainte d'unicité.
    """
    ordered = sorted(part, key=lambda m: m.source_record_id)
    source_record_ids = tuple(m.source_record_id for m in ordered)
    member_publications = tuple(
        dict.fromkeys(m.publication_id for m in ordered if m.publication_id is not None)
    )
    carrier = next(
        (
            m.publication_id
            for m in ordered
            if doi and m.publication_doi == doi and m.publication_id is not None
        ),
        None,
    )
    if carrier is None and doi:
        carrier = existing_publication_by_doi.get(doi)
    if carrier is not None:
        candidates = (carrier, *(p for p in member_publications if p != carrier))
        return _Claim(candidates, True, source_record_ids, doi)
    if member_publications:
        return _Claim(member_publications, False, source_record_ids, doi)
    if any(m.materializable for m in part) and any(m.in_perimeter for m in part):
        return _Claim((), False, source_record_ids, doi)
    return None


class _Award(NamedTuple):
    """Attribution des publications aux partitions."""

    groups: tuple[PublicationGroup, ...]
    unfounded: tuple[int, ...]
    """Enregistrements sources des partitions privées de publication et incapables d'en fonder une, faute d'année."""
    awarded: frozenset[int]
    """Publications existantes attribuées à une partition."""
    target_of_source_record: dict[int, int | None]
    """Publication de chaque enregistrement source groupé, `None` pour une création."""


def _award(claims: Iterable[_Claim], admitted: list[ReconcileMember]) -> _Award:
    """Attribue les publications revendiquées : revendications fortes, puis faibles, puis créations. La première partition à revendiquer une publication en premier choix la garde. Une partition privée de son premier choix reçoit ensuite la première de ses autres publications restée libre. Une partition sans publication en crée une si l'un de ses enregistrements sources a une année."""
    by_id = {m.source_record_id: m for m in admitted}
    ordered = sorted(claims, key=lambda c: (not c.candidates, not c.strong, c.source_record_ids[0]))
    awarded: set[int] = set()
    targets: list[int | None] = [None] * len(ordered)
    for first_choice in (True, False):
        for i, claim in enumerate(ordered):
            if targets[i] is not None:
                continue
            choices = claim.candidates[:1] if first_choice else claim.candidates[1:]
            free = next((p for p in choices if p not in awarded), None)
            if free is not None:
                targets[i] = free
                awarded.add(free)
    groups: list[PublicationGroup] = []
    unfounded: list[int] = []
    target_of_source_record: dict[int, int | None] = {}
    for claim, target in zip(ordered, targets, strict=True):
        if target is None and not any(by_id[i].publication_year for i in claim.source_record_ids):
            unfounded.extend(claim.source_record_ids)
            continue
        groups.append(PublicationGroup(target, claim.source_record_ids, claim.doi))
        target_of_source_record.update(dict.fromkeys(claim.source_record_ids, target))
    return _Award(tuple(groups), tuple(unfounded), frozenset(awarded), target_of_source_record)


def _dissolutions(
    members: list[ReconcileMember],
    admitted: list[ReconcileMember],
    award: _Award,
    publication_sizes: Mapping[int, int],
) -> tuple[DissolvedPublication, ...]:
    """Renvoie les publications dissoutes : cibles d'aucun groupe, sans enregistrement source hors du voisinage (`publication_sizes`). Le successeur est la publication du groupe du plus petit enregistrement source admis. Une publication aux enregistrements sources tous écartés est sans successeur, donc absente."""
    members_per_publication = Counter(
        m.publication_id for m in members if m.publication_id is not None
    )
    kept = {p for p, n in members_per_publication.items() if publication_sizes.get(p, n) > n}
    dissolved: list[DissolvedPublication] = []
    for publication_id in sorted(members_per_publication.keys() - award.awarded - kept):
        first = min(
            (m for m in admitted if m.publication_id == publication_id),
            key=lambda m: m.source_record_id,
            default=None,
        )
        if first is None:
            continue
        successor = award.target_of_source_record.get(first.source_record_id)
        if successor is not None and successor != publication_id:
            dissolved.append(DissolvedPublication(publication_id, successor))
    return tuple(dissolved)


def plan_reconciliation(
    members: Iterable[ReconcileMember],
    *,
    existing_publication_by_doi: dict[str, int] | None = None,
    publication_sizes: Mapping[int, int] | None = None,
) -> ReconcilePlan:
    """Planifie la réconciliation du voisinage `members`.

    Une publication existante est la publication cible d'une seule partition : la revendication forte l'emporte, puis le plus petit enregistrement source. Les autres partitions reprennent une autre publication de leurs enregistrements sources, restée libre, sinon créent une publication. Une publication vidée de ses enregistrements sources est dissoute.

    Args:
        existing_publication_by_doi: publication par DOI, pour les publications qui ont un DOI sans membre dans le voisinage.
        publication_sizes: nombre total d'enregistrements sources par publication ; une publication qui en garde hors du voisinage survit.
    """
    members = list(members)
    admitted = [m for m in members if m.admitted]
    partitions, removed_dois = _unique_doi_partitions(admitted)
    partitions, set_aside = _without_out_of_scope(partitions)
    grouped = [m for _, part in partitions for m in part]
    claims = [
        claim
        for partition_key, part in partitions
        if (claim := _claim(_doi_of(partition_key), part, existing_publication_by_doi or {}))
        is not None
    ]
    award = _award(claims, grouped)
    excluded = sorted(
        m.source_record_id
        for m in members
        if (not m.admitted or m.source_record_id in set_aside) and m.publication_id is not None
    )
    return ReconcilePlan(
        groups=award.groups,
        dissolved=_dissolutions(members, grouped, award, publication_sizes or {}),
        detached=(*excluded, *award.unfounded),
        doi_removals=tuple(
            sorted(
                (source_record_id, doi)
                for source_record_id, dois in removed_dois.items()
                for doi in dois
            )
        ),
    )

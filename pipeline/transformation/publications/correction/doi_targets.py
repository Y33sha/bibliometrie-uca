"""Tâche `doi_targets` de la phase `metadata_correction` : cible du DOI des versions, des copies de repository et des pièces de dataset.

Un DOI déclaré par un enregistrement source DataCite a pour cible un autre DOI présent en base :

- version → concept (`IsVersionOf`) ;
- copie de repository → version publiée (`IsVariantFormOf`) ;
- pièce d'un dataset → dataset parent (`IsPartOf`, ou collection figshare de même titre pour un fichier complémentaire figshare).

Un DOI à suffixe de version sans cible déclarée a pour cible sa forme sans version, si c'est le DOI `primary` ou `derived` d'un enregistrement source. Sinon, sa cible est sa version la plus récente en base. La cible tient lieu du DOI pour tous les enregistrements sources ayant ce DOI. La tâche `decide_matchability` écarte de la réconciliation l'enregistrement source DataCite du DOI à cible.

La table `doi_targets` est réécrite à chaque passage : une relation disparue, ou une cible sortie de la base, retire la cible.
"""

import logging
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Set

from sqlalchemy import Connection

from domain.documents.identifiers import doi_version
from domain.source_records.metadata_correction.shared_doi import (
    DoiTarget,
    DoiTargetDeclaration,
    doi_target,
    version_targets,
)
from pipeline.runtime.observability.log_format import BRANCH, LAST_BRANCH, inflect, quantity
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.transformation.publications.correction.correction_store import (
    DoiTargetDeclarationRow,
    SourceRecordCorrectionStore,
)


def compute_doi_targets(
    rows: list[DoiTargetDeclarationRow],
    versioned_dois: Iterable[str] = (),
    strong_dois: Set[str] = frozenset(),
) -> list[DoiTarget]:
    """Calcule la cible de chaque DOI déclaré version, copie ou pièce d'un autre DOI (`doi_target`), puis de chaque DOI à suffixe de version sans cible déclarée (`version_targets`).

    Args:
        strong_dois: DOI actifs `primary` ou `derived` des enregistrements sources, parmi les formes sans version.
    """
    declarations: dict[str, list[DoiTargetDeclaration]] = defaultdict(list)
    for row in rows:
        declarations[row.doi].append(row.declaration)
    declared = [
        target
        for doi, declared in declarations.items()
        if (target := doi_target(declared, doi=doi)) is not None
    ]
    declared_dois = {t.doi for t in declared}
    return declared + [
        t for t in version_targets(versioned_dois, strong_dois) if t.doi not in declared_dois
    ]


def run(conn: Connection, logger: logging.Logger) -> PhaseMetrics:
    """Réécrit `doi_targets`. Renvoie les déclarations et DOI à suffixe de version examinés, les DOI à cible changée, et les cibles par règle."""
    store = SourceRecordCorrectionStore(conn)
    t0 = time.perf_counter()
    rows = store.fetch_doi_target_declarations()
    versioned = store.fetch_versioned_dois()
    logger.info(
        "%s%s %s, %s",
        BRANCH,
        quantity(len(rows), "déclaration"),
        inflect(len(rows), "examinée"),
        quantity(len(versioned), "DOI à suffixe de version", "DOI à suffixe de version"),
    )

    unversioned = [v.unversioned for doi in versioned if (v := doi_version(doi)) is not None]
    targets = compute_doi_targets(rows, versioned, store.fetch_strong_dois(unversioned))
    changed = store.replace_doi_targets(targets)
    logger.info(
        "%s%s, dont %s",
        BRANCH,
        quantity(len(targets), "cible"),
        quantity(changed, "modifiée", "modifiées"),
    )
    logger.info("%sTerminé en %.1fs", LAST_BRANCH, time.perf_counter() - t0)
    return PhaseMetrics(
        seen=len(rows) + len(versioned),
        updated=changed,
        extras=Counter(target.rule.value for target in targets),
    )

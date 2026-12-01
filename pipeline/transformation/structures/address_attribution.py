"""Tâche `affiliations.mark_addresses_given_to_all_authors` : marque des enregistrements sources qui donnent leurs adresses brutes à tous leurs auteurs (`source_records.addresses_given_to_all_authors`, `domain.source_records.address_attribution`)."""

import logging

from sqlalchemy import Connection, text

from domain.addresses.address_origin import AddressOrigin
from domain.source_records.address_attribution import MIN_ADDRESSES, MIN_CONTRIBUTIONS, MIN_SHARE
from pipeline.runtime.observability.log_format import BRANCH, quantity
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.runtime.observability.progress import waiting

_MARK = text(f"""
    WITH per_record AS (
        SELECT sc.source_record_id,
               count(DISTINCT sca.source_contribution_id) AS contributions,
               count(DISTINCT sca.address_id) AS addresses,
               count(*) AS links
        FROM source_contribution_addresses sca
        JOIN addresses a ON a.id = sca.address_id AND a.origin = '{AddressOrigin.RAW}'
        JOIN source_contributions sc ON sc.id = sca.source_contribution_id
        GROUP BY sc.source_record_id
    ), marked AS (
        SELECT source_record_id AS id FROM per_record
        WHERE contributions >= {MIN_CONTRIBUTIONS} AND addresses >= {MIN_ADDRESSES}
          AND links >= {MIN_SHARE} * contributions * addresses
    ), changed AS (
        UPDATE source_records sr
        SET addresses_given_to_all_authors = NOT sr.addresses_given_to_all_authors
        WHERE (sr.id IN (SELECT id FROM marked)) <> sr.addresses_given_to_all_authors
        RETURNING sr.addresses_given_to_all_authors AS marked
    )
    SELECT count(*) FILTER (WHERE marked) AS added, count(*) FILTER (WHERE NOT marked) AS removed
    FROM changed
""")  # noqa: S608 — constantes du domaine


def mark_addresses_given_to_all_authors(conn: Connection, logger: logging.Logger) -> PhaseMetrics:
    """Recalcule `addresses_given_to_all_authors` sur tous les enregistrements sources. L'appelant commite."""
    with waiting(f"{BRANCH}calcul en cours", logger) as line:
        added, removed = conn.execute(_MARK).one()
        line.erase()
    report = (
        f"{quantity(added, 'enregistrement source marqué', 'enregistrements sources marqués')},"
        f" {quantity(removed, 'marque retirée', 'marques retirées')}"
    )
    return PhaseMetrics(updated=added + removed, report=report)

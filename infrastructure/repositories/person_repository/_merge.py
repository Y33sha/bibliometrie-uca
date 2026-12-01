"""SQL de la fusion de deux personnes : une étape par donnée de la personne (`MERGE_STEPS`)."""

from sqlalchemy import Connection, text

from domain.merge import MergedEntity
from domain.persons.identifiers import AttributionStatus
from domain.persons.merge import merged_exclusion
from domain.persons.person import PersonExclusion
from infrastructure.repositories.contribution_repository import detach_rejected_contributions
from infrastructure.repositories.merge_steps import (
    MergeStep,
    merge_writes,
    record_redirect,
    transfer,
    transfer_unique,
    untouched,
    without_decision_sql,
)
from infrastructure.repositories.person_repository import _name_forms
from infrastructure.sql_fragments import DETACHED_CONTRIBUTION


def _merge_distinct_persons(conn: Connection, target_id: int, source_id: int) -> None:
    """Recopie sur la personne conservée les non-doublons de l'absorbée, sauf celui qui les oppose. Les lignes de l'absorbée disparaissent avec elle (`ON DELETE CASCADE`)."""
    conn.execute(
        text("""
            INSERT INTO distinct_persons (person_id_a, person_id_b)
            SELECT LEAST(:t, other), GREATEST(:t, other)
            FROM (
                SELECT CASE WHEN person_id_a = :s THEN person_id_b ELSE person_id_a END AS other
                FROM distinct_persons
                WHERE :s IN (person_id_a, person_id_b)
            ) o
            WHERE other <> :t
            ON CONFLICT DO NOTHING
        """),
        {"t": target_id, "s": source_id},
    )


def _merge_name_forms(conn: Connection, target_id: int, source_id: int) -> None:
    """Fusionne les formes de nom. Sur une forme commune, le statut de la conservée l'emporte, sauf s'il est en attente."""
    conn.execute(
        text(f"""
            INSERT INTO person_name_forms (name_form, person_id, sources, status)
            SELECT name_form, :t, sources, status FROM person_name_forms WHERE person_id = :s
            ON CONFLICT (name_form, person_id) DO UPDATE SET
                sources = (
                    SELECT COALESCE(array_agg(DISTINCT s ORDER BY s), '{{}}'::text[])
                    FROM unnest(person_name_forms.sources || EXCLUDED.sources) AS s
                ),
                status = CASE
                    WHEN person_name_forms.status = '{AttributionStatus.PENDING.value}'
                    THEN EXCLUDED.status
                    ELSE person_name_forms.status
                END
        """),
        {"t": target_id, "s": source_id},
    )
    conn.execute(text("DELETE FROM person_name_forms WHERE person_id = :s"), {"s": source_id})
    target = conn.execute(
        text("SELECT last_name, first_name FROM persons WHERE id = :id"),
        {"id": target_id},
    ).one()
    _name_forms.refresh_canonical_name_forms(
        conn, target_id, target.last_name, target.first_name or ""
    )


def _merge_contributions(conn: Connection, target_id: int, source_id: int) -> None:
    """Transfère les contributions de l'absorbée à la conservée. Dans une publication où la conservée a déjà une contribution, celle de l'absorbée perd sa personne."""
    conn.execute(
        text(f"""
            UPDATE contributions s SET {DETACHED_CONTRIBUTION}
            WHERE s.person_id = :s AND EXISTS (
                SELECT 1 FROM contributions t
                WHERE t.person_id = :t AND t.publication_id = s.publication_id
            )
        """),
        {"t": target_id, "s": source_id},
    )
    conn.execute(
        text("UPDATE contributions SET person_id = :t WHERE person_id = :s"),
        {"t": target_id, "s": source_id},
    )


def _merge_exclusion(conn: Connection, target_id: int, source_id: int) -> None:
    """Pose sur la conservée l'exclusion de la personne fusionnée (`merged_exclusion`). La conservée porte la fiche RH de la fusion (`merge_direction`)."""
    rows: dict[int, str | None] = {
        r.id: r.exclusion
        for r in conn.execute(
            text("SELECT id, exclusion FROM persons WHERE id IN (:t, :s)"),
            {"t": target_id, "s": source_id},
        )
    }
    target, source = (PersonExclusion(e) if e else None for e in (rows[target_id], rows[source_id]))
    has_hr_record = bool(
        conn.execute(
            text("SELECT EXISTS (SELECT 1 FROM hr_records WHERE person_id = :t)"), {"t": target_id}
        ).scalar()
    )
    exclusion = merged_exclusion(target, source, has_hr_record=has_hr_record)
    conn.execute(
        text("UPDATE persons SET exclusion = CAST(:e AS person_exclusion) WHERE id = :t"),
        {"e": exclusion.value if exclusion else None, "t": target_id},
    )


MERGE_STEPS: dict[str, MergeStep] = {
    "contributions": MergeStep((("contributions", "person_id"),), _merge_contributions),
    "rejected_contributions": transfer_unique(
        "rejected_contributions", "person_id", "source", "source_id"
    ).as_decision(),
    "confirmed_signatures": transfer("confirmed_source_contributions", "person_id").as_decision(),
    "distinct_persons": MergeStep(
        (("distinct_persons", "person_id_a"), ("distinct_persons", "person_id_b")),
        _merge_distinct_persons,
        decision=True,
    ),
    "identifiers": transfer("person_identifiers", "person_id"),
    "name_forms": MergeStep((("person_name_forms", "person_id"),), _merge_name_forms),
    # L'absorbée n'a jamais de fiche RH : celle qui en a une est conservée (`merge_direction`).
    "rh_record": untouched("hr_records", "person_id"),
    "rh_periods": untouched("hr_periods", "person_id"),
    # Les formes de nom de l'absorbée restent (`name_forms`).
    "name": untouched(
        "persons", "last_name", "first_name", "last_name_normalized", "first_name_normalized"
    ),
    "created_at": untouched("persons", "created_at"),
    # Table recalculée à chaque run : les lignes de l'absorbée disparaissent avec elle (`ON DELETE CASCADE`).
    "suspect_contributions": untouched("suspect_contributions", "person_id"),
    "exclusion": MergeStep((("persons", "exclusion"),), _merge_exclusion, decision=True),
}
"""Ordre d'exécution : les rejets et les confirmations sont transférés avant que le rejet l'emporte (`merge_into`)."""

MERGE_WRITES = merge_writes("persons", MERGE_STEPS)
"""Données écrites par la fusion de deux personnes. Le détachement des contributions rejetées écrit des tables des étapes : contributions, confirmations."""


def merge_into(conn: Connection, target_id: int, source_id: int) -> None:
    """Applique chaque étape de `MERGE_STEPS`, supprime la personne absorbée et enregistre sa redirection, dans la transaction de l'appelant.

    Après les transferts, la personne conservée peut réunir la contribution de l'une et le rejet de l'autre pour la même publication : le rejet l'emporte, comme au rejet d'une paire.
    """
    for step in MERGE_STEPS.values():
        step.apply(conn, target_id, source_id)
    detach_rejected_contributions(conn, target_id)
    conn.execute(text("DELETE FROM persons WHERE id = :id"), {"id": source_id})
    record_redirect(conn, MergedEntity.PERSON, target_id, source_id)


def person_without_decision_sql(alias: str) -> str:
    """Renvoie la condition SQL vraie quand la personne `alias` est sans décision humaine : rejet, confirmation, non-doublon, exclusion (étapes de nature décision de `MERGE_STEPS`)."""
    return without_decision_sql("persons", alias, MERGE_STEPS)

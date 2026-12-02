"""Fusion de deux revues : une étape SQL par donnée de la revue (`MERGE_STEPS`), puis la requalification des publications absorbées."""

from sqlalchemy import Connection, text

from domain.merge import MergedEntity
from domain.serials.serial import ManualField, SerialType
from infrastructure.repositories.merge_steps import (
    MergeStep,
    fill_empty_unique,
    merge_into,
    merge_writes,
    transfer,
    transfer_unique,
    untouched,
)
from pipeline.graph import Writes
from pipeline.transformation.publications import lifecycle
from pipeline.transformation.publications.store import PublicationStore
from pipeline.transformation.publishing.publication_counts import (
    refresh_serial_publication_counts,
)
from pipeline.transformation.publishing.serials.requalify_serial import (
    correct_serial_records,
    requalify_serial_publications,
)
from pipeline.transformation.publishing.serials.serial_publishers import (
    refresh_serial_publishers,
)


def _fill_empty_with_marker(
    field: ManualField, columns: tuple[str, ...], is_empty: str
) -> MergeStep:
    """Renvoie l'étape qui remplit les colonnes vides de la revue conservée, prises ensemble. Une valeur reprise de l'absorbée garde son marqueur de saisie à la main.

    Args:
        is_empty: condition SQL de vide sur la revue conservée `t`.
    """
    assignments = ", ".join(f"{c} = s.{c}" for c in columns)

    def apply(conn: Connection, target_id: int, source_id: int) -> None:
        conn.execute(
            text(f"""
                UPDATE serials t
                SET {assignments},
                    manual_fields = CASE
                        WHEN :field = ANY(s.manual_fields) AND NOT :field = ANY(t.manual_fields)
                        THEN t.manual_fields || CAST(:field AS text)
                        ELSE t.manual_fields
                    END
                FROM serials s
                WHERE t.id = :t AND s.id = :s AND {is_empty}
            """),
            {"t": target_id, "s": source_id, "field": field.value},
        )

    return MergeStep(tuple(("serials", c) for c in columns), apply)


def _recheck_in_openalex(conn: Connection, target_id: int, source_id: int) -> None:
    """Fait chercher de nouveau les métadonnées de la revue conservée au run suivant : ses ISSN comprennent ceux de l'absorbée."""
    conn.execute(
        text("UPDATE serials SET openalex_checked_at = NULL WHERE id = :t"), {"t": target_id}
    )


MERGE_STEPS: dict[str, MergeStep] = {
    "publications": transfer("publications", "serial_id"),
    "source_records": transfer("source_records", "serial_id"),
    "apc_payments": transfer("apc_payments", "serial_id"),
    "monographs": transfer("monographs", "serial_id"),
    # Les ISSN de l'absorbée, et donc son ISSN-L, passent à la revue conservée.
    "issns": transfer("serial_issns", "serial_id"),
    # Une décision de rattachement par titre qui désignait l'absorbée la suit.
    "title_decisions": transfer("serial_title_decisions", "serial_id"),
    "doi_namespaces": untouched("serial_doi_namespaces", "serial_id"),
    "title": untouched("serials", "title", "title_normalized"),
    "created_at": untouched("serials", "created_at"),
    # Éditeur calculé d'après les publications, recalculé après la fusion.
    "publisher": untouched("serials", "publisher_id"),
    "openalex_id": fill_empty_unique("serials", "openalex_id"),
    "openalex_checked_at": MergeStep((("serials", "openalex_checked_at"),), _recheck_in_openalex),
    # Réécrits par la recherche suivante dans OpenAlex.
    "openalex_open_access": untouched("serials", "openalex_is_oa", "openalex_oa_flip_year"),
    "openalex_type": untouched("serials", "openalex_type"),
    "oa_model": _fill_empty_with_marker(ManualField.OA_MODEL, ("oa_model",), "t.oa_model IS NULL"),
    "serial_type": _fill_empty_with_marker(
        ManualField.SERIAL_TYPE,
        ("serial_type",),
        f"t.serial_type = '{SerialType.UNKNOWN.value}'",
    ),
    "is_academic": untouched("serials", "is_academic"),
    "doaj_record": untouched("serials", "doaj_payload", "doaj_imported_at"),
    "list_entries": transfer_unique("serial_list_entries", "serial_id", "list_code"),
    "publication_count": untouched("serials", "publication_count"),
    # Un champ repris de l'absorbée ajoute son marqueur à `manual_fields` (`_fill_empty_with_marker`).
    "manual_fields": untouched("serials", "manual_fields"),
}


def merge_serial_into(conn: Connection, target_id: int, source_id: int) -> None:
    """Applique chaque étape de `MERGE_STEPS`, supprime la revue absorbée et enregistre sa redirection, puis recalcule le nombre de publications et l'éditeur de la revue conservée."""
    merge_into(conn, MergedEntity.SERIAL, "serials", MERGE_STEPS, target_id, source_id)

    refresh_serial_publication_counts(conn, target_id)
    refresh_serial_publishers(conn, target_id)


def merge_serials(conn: Connection, target_id: int, source_id: int) -> None:
    """Fusionne la revue `source_id` dans `target_id`, puis requalifie les publications absorbées selon le `serial_type` de la cible.

    Les corrections des enregistrements sources de la cible sont rejouées, absorbées comprises, puis les publications absorbées sont recalculées. Fusionner une revue dans un média donne à ses publications le type `media`.
    """
    store = PublicationStore(conn)
    absorbed_publication_ids = store.find_ids_by_serial_id(source_id)
    merge_serial_into(conn, target_id, source_id)
    correct_serial_records(conn, target_id)
    lifecycle.refresh(conn, absorbed_publication_ids)


class SerialRecompute:
    """Recalculs ciblés d'une revue, exposés à l'API par `pipeline/public.py`."""

    REQUALIFY_WRITES = Writes(
        lifecycle.REFRESH_WRITES, tasks=("metadata_correction.correct_source_records",)
    )
    """Écritures de `requalify_publications` : corrections des enregistrements sources de la revue, puis consolidation de ses publications."""
    MERGE_WRITES = (
        Writes(
            (
                *merge_writes("serials", MERGE_STEPS),
                "serials.publication_count",
                "serials.publisher_id",
            )
        )
        | REQUALIFY_WRITES
    )
    """Écritures de `merge_serials`."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def requalify_publications(self, serial_id: int) -> int:
        """Requalifie les publications de la revue. Renvoie le nombre de publications dont le `doc_type` change."""
        return requalify_serial_publications(self._conn, serial_id)

    def merge_serials(self, target_id: int, source_id: int) -> None:
        """Fusionne la revue `source_id` dans `target_id` et requalifie les publications absorbées."""
        merge_serials(self._conn, target_id, source_id)

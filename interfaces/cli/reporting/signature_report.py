# STATUS: recurring (reporting)
"""Données brutes de la signature des publications, par laboratoire : un fichier CSV par laboratoire membre d'un institut de l'établissement, avec une ligne par contribution.

Les contributions et leurs adresses sont celles de l'onglet « Adresses » des laboratoires : contributions des membres pendant leur période de présence, adresses brutes des sources lues par les classements, publications de la famille « publications ». Seules les contributions avec au moins une adresse figurent. Une colonne de mention vaut « oui » quand une adresse de la contribution est rattachée à la structure : l'établissement, le laboratoire ou une structure intégrée au laboratoire, un CHU. La dernière colonne vaut « oui » quand une adresse d'un auteur quelconque de la publication est rattachée à l'établissement.

Usage :
    uv run python -m interfaces.cli.reporting.signature_report [--institution CODE] [--structure CODE ...] [--from-year 2020] [--to-year AAAA] [--output-dir data/reports/signature/AAAA-MM-JJ]

Les fichiers vont dans `<output-dir>/<code de l'institut>/<code du laboratoire>.csv`. Un laboratoire membre de deux instituts figure dans les deux dossiers.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import Connection, text

from domain.dates import today
from domain.documents.doc_types import DOC_TYPE_LABELS, DocType
from domain.normalize import to_plain_text
from domain.structures.relations import StructureRelationType
from domain.structures.structure import StructureType
from infrastructure.db.engine import get_sync_engine
from infrastructure.observability.log import setup_logger
from infrastructure.read_models.addresses.scoped import (
    ContributionSignature,
    lab_members_scope,
    scoped_signatures,
)
from infrastructure.read_models.csv_export import CsvWriter

log = setup_logger("signature_report", os.path.dirname(__file__))


REPORTS_DIR = Path("data/reports/signature")
"""Dossier des fichiers, avec un sous-dossier par date de génération."""

INSTITUTION = "institution"
LABORATORY = "laboratory"
HOSPITAL = "hospital"
"""Noms des mentions passées à `scoped_signatures`."""


@dataclass(frozen=True, slots=True)
class Institution:
    id: int
    label: str


@dataclass(frozen=True, slots=True)
class Laboratory:
    id: int
    code: str
    institute_code: str
    structure_ids: list[int]
    """Le laboratoire et les structures intégrées au laboratoire."""


def institution(conn: Connection, code: str) -> Institution | None:
    row = conn.execute(
        text("SELECT id, coalesce(acronym, name) AS label FROM structures WHERE code = :code"),
        {"code": code},
    ).one_or_none()
    return Institution(row.id, row.label) if row else None


def laboratories(
    conn: Connection, institution_id: int, period: tuple[date, date], codes: Sequence[str] | None
) -> list[Laboratory]:
    """Structures membres des instituts de l'établissement, ouvertes pendant la période, ou celles désignées par `codes` parmi elles. Une structure membre de deux instituts figure deux fois."""
    rows = conn.execute(
        text("""
            SELECT l.id, l.code, i.code AS institute_code,
                   ARRAY(
                       SELECT ri.child_id FROM structure_relations ri
                       WHERE ri.parent_id = l.id AND ri.relation_type = :integrated
                   ) AS integrated_ids
            FROM structure_relations ru
            JOIN structures i ON i.id = ru.child_id AND i.structure_type = :institute
            JOIN structure_relations rm ON rm.parent_id = i.id AND rm.relation_type = :member
            JOIN structures l ON l.id = rm.child_id
            WHERE ru.parent_id = :institution_id
              AND (l.start_date IS NULL OR l.start_date <= :period_end)
              AND (l.end_date IS NULL OR l.end_date >= :period_start)
              AND (CAST(:codes AS text[]) IS NULL OR l.code = ANY(:codes))
            ORDER BY i.code, l.code
        """),
        {
            "institution_id": institution_id,
            "institute": StructureType.INSTITUT.value,
            "member": StructureRelationType.MEMBER.value,
            "integrated": StructureRelationType.INTEGRATED.value,
            "period_start": period[0],
            "period_end": period[1],
            "codes": list(codes) if codes is not None else None,
        },
    ).all()
    return [Laboratory(r.id, r.code, r.institute_code, [r.id, *r.integrated_ids]) for r in rows]


def hospital_ids(conn: Connection) -> list[int]:
    return list(
        conn.execute(
            text("SELECT id FROM structures WHERE structure_type = :chu"),
            {"chu": StructureType.CHU.value},
        ).scalars()
    )


def _yes_no(value: bool) -> str:
    return "oui" if value else "non"


def signatures_csv(signatures: Sequence[ContributionSignature], institution_label: str) -> str:
    """Fichier CSV des contributions : une ligne par contribution, adresses séparées par « | »."""
    writer = CsvWriter()
    header = writer.header(
        [
            "ID contribution",
            "Nom",
            "Prénom",
            "ID publication",
            "DOI",
            "Titre",
            "Année",
            "Type",
            "Revue",
            "Éditeur",
            "FWCI",
            "Signatures",
            f"Mention {institution_label}",
            "Mention laboratoire",
            "Mention CHU",
            f"Mention {institution_label} dans la publication",
        ]
    )
    rows = (
        writer.line(
            [
                s.contribution_id,
                s.last_name,
                s.first_name,
                s.publication_id,
                f"https://doi.org/{s.doi}" if s.doi else "",
                to_plain_text(s.title),
                s.year,
                DOC_TYPE_LABELS[DocType(s.doc_type)].singular,
                s.serial or "",
                s.publisher or "",
                "" if s.fwci is None else f"{s.fwci:.2f}",
                " | ".join(s.addresses),
                _yes_no(s.mentions[INSTITUTION]),
                _yes_no(s.mentions[LABORATORY]),
                _yes_no(s.mentions[HOSPITAL]),
                _yes_no(s.publication_mentions[INSTITUTION]),
            ]
        )
        for s in signatures
    )
    return header + "".join(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--institution", default="uca", help="code de la structure de l'établissement (uca)"
    )
    parser.add_argument(
        "--structure",
        action="append",
        dest="structures",
        metavar="CODE",
        help="code du laboratoire (option répétable) ; tous les laboratoires des instituts par défaut",
    )
    current_year = today().year
    generated_on = today().isoformat()
    parser.add_argument("--from-year", type=int, default=2020, help="première année (2020)")
    parser.add_argument(
        "--to-year", type=int, default=current_year - 1, help=f"dernière année ({current_year - 1})"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPORTS_DIR / generated_on,
        help=f"({REPORTS_DIR / generated_on})",
    )
    args = parser.parse_args()
    period = (date(args.from_year, 1, 1), date(args.to_year, 12, 31))

    with get_sync_engine().connect() as conn:
        home = institution(conn, args.institution)
        if home is None:
            log.error("Établissement inconnu : %s", args.institution)
            return 1
        labs = laboratories(conn, home.id, period, args.structures)
        unknown = set(args.structures or ()) - {lab.code for lab in labs}
        if unknown:
            log.error("Laboratoires hors des instituts : %s", ", ".join(sorted(unknown)))
            return 1
        hospitals = hospital_ids(conn)
        for lab in labs:
            signatures = scoped_signatures(
                conn,
                lab_members_scope(lab.id),
                first_year=args.from_year,
                last_year=args.to_year,
                mentions={
                    INSTITUTION: [home.id],
                    LABORATORY: lab.structure_ids,
                    HOSPITAL: hospitals,
                },
                publication_mentions={INSTITUTION: [home.id]},
            )
            path = args.output_dir / lab.institute_code / f"{lab.code}.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(signatures_csv(signatures, home.label), encoding="utf-8", newline="")
            log.info("%s : %d contributions", path, len(signatures))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

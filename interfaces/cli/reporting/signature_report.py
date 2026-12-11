# STATUS: recurring (reporting)
"""Rapports sur la signature des publications, par institut de l'établissement : un fichier CSV par unité de recherche membre d'un institut, ou fille d'une structure traitée comme un institut (`--extra-institute`), avec une ligne par contribution, et un rapport par institut, avec un tableau de synthèse et une page par unité. Une unité sans contribution est absente.

Les contributions sont celles des personnes à période de présence au laboratoire (`lab_persons_scope`) retenues par `counts`, avec les adresses brutes des sources lues par les classements, sur les publications de la famille « publications ». Seules les contributions avec au moins une adresse figurent. Une colonne de mention vaut « oui » quand une adresse de la contribution est rattachée à la structure : l'établissement, le laboratoire ou une structure intégrée au laboratoire, un CHU. La colonne « en toutes lettres » vaut « oui » quand une adresse de la contribution contient le nom de l'établissement (`Institution.named_in`). Les deux dernières colonnes lisent les adresses de tous les auteurs de la publication. L'avant-dernière vaut « oui » quand une adresse est rattachée à l'établissement, la dernière quand une adresse contient le nom de l'établissement. Le bloc des structures et le partage des publications du rapport suivent la mention en toutes lettres. Les personnes du fichier `--excluded-persons` sont absentes des fichiers.

Le rapport d'un institut existe en Markdown, avec un graphique SVG par laboratoire, et en PDF. La conversion passe par pandoc, puis par l'impression de Chrome sans interface, avec la feuille de style `signature_report.css`.

Usage :
    uv run python -m interfaces.cli.reporting.signature_report [--institution CODE] [--structure CODE ...] [--extra-institute [CODE ...]] [--from-year 2021] [--to-year AAAA] [--output-dir data/reports/signature/AAAA-MM-JJ] [--excluded-persons FICHIER] [--not-arrival AAAA-MM-JJ ...]

Les fichiers vont dans `<output-dir>` : `<institut>.md` et `<institut>.pdf`, puis, dans `<institut>/`, `<laboratoire>.csv` et `<laboratoire>.svg`, par codes de structure. Un laboratoire membre de deux instituts figure dans les deux.
"""

from __future__ import annotations

import argparse
import calendar
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import Connection, text

from domain.dates import today
from domain.documents.doc_types import DOC_TYPE_FAMILIES, DOC_TYPE_LABELS, DocType
from domain.normalize import normalize_text, to_plain_text
from domain.sources.registry import RANKING_SOURCES, source_label
from domain.structures.relations import StructureRelationType
from domain.structures.structure import StructureType
from infrastructure.db.engine import get_sync_engine
from infrastructure.observability.log import setup_logger
from infrastructure.read_models.addresses.scoped import (
    ContributionSignature,
    LabPublications,
    PresencePeriod,
    lab_member_ids,
    lab_periods,
    lab_persons_scope,
    lab_publications,
    laboratory_structure_ids,
    publication_addresses,
    scoped_signatures,
)
from infrastructure.read_models.csv_export import CsvWriter
from infrastructure.read_models.perimeters.queries import PerimetersQueries
from interfaces.cli.reporting.markdown import decimal, long_date, percent, table
from interfaces.cli.reporting.svg_charts import (
    Part,
    panels_width,
    part_color,
    year_share_panels,
)

log = setup_logger("signature_report", os.path.dirname(__file__))


REPORTS_DIR = Path("data/reports/signature")
"""Dossier des fichiers, avec un sous-dossier par date de génération."""

EXCLUDED_PERSONS = REPORTS_DIR / "excluded_persons.txt"
"""Personnes exclues par défaut (`excluded_persons`)."""

STYLESHEET = Path(__file__).with_suffix(".css")

INSTITUTION = "institution"
LABORATORY = "laboratory"
HOSPITAL = "hospital"
MENTIONS = (INSTITUTION, LABORATORY, HOSPITAL)
"""Noms des mentions passées à `scoped_signatures`, dans l'ordre des pages."""
FULL_NAME = "full_name"
"""Mention de l'établissement en toutes lettres (`Institution.named_in`)."""
TABLE_MENTIONS = (INSTITUTION, FULL_NAME, LABORATORY, HOSPITAL)
"""Mentions des tableaux, dans leur ordre."""

UNIVERSITY_WORDS = ("Université", "University", "Univ")
"""Mots qui accompagnent le nom de l'établissement dans une mention en toutes lettres (`Institution.named_in`)."""

ARRIVAL_DELAY_MONTHS = 12
"""Délai après l'arrivée d'une personne au laboratoire pendant lequel une contribution compte seulement si elle mentionne l'établissement ou le laboratoire (`counts`)."""
NOT_ARRIVAL = date(2021, 1, 1)
"""Début de période de présence sans délai après l'arrivée, par défaut."""

UNMENTIONED_MIN_SHARE = 0.05
"""Part minimale des contributions sans mention de l'établissement pour que la page du laboratoire liste les structures de leurs adresses."""
UNMENTIONED_STRUCTURES = 10
"""Nombre de structures listées."""

HOSPITAL_MIN_SHARE = 0.10
"""Part minimale des contributions qui mentionnent un CHU pour que le rapport du laboratoire montre cette mention."""


@dataclass(frozen=True, slots=True)
class Institution:
    id: int
    label: str
    name: str

    @property
    def marker(self) -> str:
        """Nom sans son premier mot : « Clermont Auvergne » pour « Université Clermont Auvergne »."""
        return self.name.split(maxsplit=1)[-1]

    @property
    def _full_name(self) -> re.Pattern[str]:
        marker = re.escape(normalize_text(self.marker))
        words = "|".join(normalize_text(w) for w in UNIVERSITY_WORDS)
        return re.compile(rf"\b(?:(?:{words})(?: (?:of|de))? {marker}|{marker} (?:{words}))\b")

    def named_in(self, addresses: Sequence[str]) -> bool:
        """Vrai quand une des adresses contient `marker` précédé d'un mot de `UNIVERSITY_WORDS`, éventuellement suivi de « of » ou « de », ou suivi d'un de ces mots : « University of Clermont Auvergne », « Clermont Auvergne Univ ». La comparaison porte sur la forme de `normalize_text`."""
        return any(self._full_name.search(normalize_text(a)) for a in addresses)


def excluded_persons(path: Path) -> set[int]:
    """Identifiants des personnes exclues des rapports, un par ligne. Le texte qui suit « # » est ignoré."""
    if not path.exists():
        return set()
    lines = (
        line.split("#", 1)[0].strip() for line in path.read_text(encoding="utf-8").splitlines()
    )
    return {int(line) for line in lines if line}


def _add_months(day: date, months: int) -> date:
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    return day.replace(
        year=year, month=month + 1, day=min(day.day, calendar.monthrange(year, month + 1)[1])
    )


def arrivals(periods: Sequence[PresencePeriod], not_arrivals: Collection[date]) -> list[date]:
    """Débuts des périodes qui suivent une absence : aucune autre période ne couvre la veille du début. Les dates de `not_arrivals` sont exclues."""
    return [
        p.start
        for p in periods
        if p.start not in not_arrivals
        and not any(
            q.start < p.start and (q.end is None or q.end >= p.start - timedelta(days=1))
            for q in periods
        )
    ]


def counts(
    signature: ContributionSignature,
    periods: Sequence[PresencePeriod],
    elsewhere: Sequence[PresencePeriod],
    not_arrivals: Collection[date],
) -> bool:
    """Vrai quand la contribution compte pour le laboratoire.

    Une contribution qui mentionne le laboratoire compte. Une contribution qui mentionne l'établissement sans le laboratoire compte, sauf quand elle paraît hors des périodes de présence au laboratoire (`periods`) et pendant une période de présence dans un autre laboratoire (`elsewhere`). Une contribution sans ces deux mentions compte quand elle paraît pendant une période de présence au laboratoire, après les `ARRIVAL_DELAY_MONTHS` mois qui suivent une arrivée (`arrivals`).
    """
    if signature.mentions[LABORATORY]:
        return True
    first, last = signature.publication_date, signature.publication_last_day
    present = any(p.covers(first, last) for p in periods)
    if signature.mentions[INSTITUTION]:
        return present or not any(p.covers(first, last) for p in elsewhere)
    return present and not any(
        arrival <= first < _add_months(arrival, ARRIVAL_DELAY_MONTHS)
        for arrival in arrivals(periods, not_arrivals)
    )


@dataclass(frozen=True, slots=True)
class Laboratory:
    id: int
    code: str
    acronym: str | None
    name: str

    @property
    def label(self) -> str:
        return self.acronym or self.name

    @property
    def title(self) -> str:
        return f"{self.acronym} — {self.name}" if self.acronym else self.name


@dataclass(slots=True)
class Institute:
    code: str
    acronym: str | None
    name: str
    laboratories: list[Laboratory] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"{self.name} ({self.acronym})" if self.acronym else self.name


def institution(conn: Connection, code: str) -> Institution | None:
    row = conn.execute(
        text(
            "SELECT id, coalesce(acronym, name) AS label, name FROM structures WHERE code = :code"
        ),
        {"code": code},
    ).one_or_none()
    return Institution(row.id, row.label, row.name) if row else None


def publications_named_in_full(
    conn: Connection, institution: Institution, publication_ids: Collection[int]
) -> set[int]:
    """Publications dont une adresse d'un auteur quelconque nomme l'établissement en toutes lettres (`Institution.named_in`). Le premier mot de `Institution.marker` filtre les adresses lues."""
    addresses = publication_addresses(
        conn, publication_ids, containing=institution.marker.split()[0]
    )
    return {p for p, texts in addresses.items() if institution.named_in(texts)}


def institutes(
    conn: Connection,
    institution_id: int,
    period: tuple[date, date],
    codes: Sequence[str] | None,
    extra_codes: Sequence[str] = (),
) -> list[Institute]:
    """Instituts de l'établissement, avec leurs unités de recherche membres ouvertes pendant la période, ou celles désignées par `codes` parmi elles. Les structures de `extra_codes` comptent comme des instituts : leurs unités sont leurs unités filles, quelle que soit la relation. Une unité de deux instituts figure dans les deux. Un institut sans unité retenue est absent."""
    rows = conn.execute(
        text("""
            WITH report_institutes AS (
                SELECT ru.child_id AS id, TRUE AS members_only
                FROM structure_relations ru
                JOIN structures i ON i.id = ru.child_id AND i.structure_type = :institute
                WHERE ru.parent_id = :institution_id
                UNION
                SELECT id, FALSE FROM structures WHERE code = ANY(:extra_codes)
            )
            SELECT DISTINCT i.code AS institute_code, i.acronym AS institute_acronym,
                   i.name AS institute_name, l.id, l.code, l.acronym, l.name
            FROM report_institutes ri
            JOIN structures i ON i.id = ri.id
            JOIN structure_relations rm
              ON rm.parent_id = i.id AND (NOT ri.members_only OR rm.relation_type = :member)
            JOIN structures l ON l.id = rm.child_id AND l.structure_type = :research_unit
            WHERE (l.start_date IS NULL OR l.start_date <= :period_end)
              AND (l.end_date IS NULL OR l.end_date >= :period_start)
              AND (CAST(:codes AS text[]) IS NULL OR l.code = ANY(:codes))
            ORDER BY i.code, l.code
        """),
        {
            "institution_id": institution_id,
            "extra_codes": list(extra_codes),
            "institute": StructureType.INSTITUT.value,
            "research_unit": StructureType.LABO.value,
            "member": StructureRelationType.MEMBER.value,
            "period_start": period[0],
            "period_end": period[1],
            "codes": list(codes) if codes is not None else None,
        },
    ).all()
    by_code: dict[str, Institute] = {}
    for r in rows:
        institute = by_code.setdefault(
            r.institute_code, Institute(r.institute_code, r.institute_acronym, r.institute_name)
        )
        institute.laboratories.append(Laboratory(r.id, r.code, r.acronym, r.name))
    return list(by_code.values())


def hospital_ids(conn: Connection) -> list[int]:
    return list(
        conn.execute(
            text("SELECT id FROM structures WHERE structure_type = :chu"),
            {"chu": StructureType.CHU.value},
        ).scalars()
    )


def last_hr_export(conn: Connection) -> date | None:
    """Date de la dernière extraction du SI RH importée."""
    return conn.execute(text("SELECT max(hr_export_date) FROM hr_records")).scalar_one()


# --- CSV ---


def _yes_no(value: bool) -> str:
    return "oui" if value else "non"


def signatures_csv(
    signatures: Sequence[ContributionSignature],
    institution: Institution,
    named_publications: Collection[int],
) -> str:
    """Fichier CSV des contributions : une ligne par contribution, adresses séparées par « | ». `named_publications` : publications qui nomment l'établissement en toutes lettres (`publications_named_in_full`)."""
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
            f"Mention {institution.label}",
            f"{institution.name} en toutes lettres",
            "Mention laboratoire",
            "Mention CHU",
            f"Mention {institution.label} dans la publication",
            f"{institution.name} en toutes lettres dans la publication",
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
                _yes_no(institution.named_in(s.addresses)),
                _yes_no(s.mentions[LABORATORY]),
                _yes_no(s.mentions[HOSPITAL]),
                _yes_no(s.publication_mentions[INSTITUTION]),
                _yes_no(s.publication_id in named_publications),
            ]
        )
        for s in signatures
    )
    return header + "".join(rows)


# --- Rapport ---


def _number(value: int) -> str:
    """Entier avec une espace fine insécable comme séparateur des milliers."""
    return f"{value:,}".replace(",", " ")


def mentions_shown(signatures: Sequence[ContributionSignature]) -> list[str]:
    """Mentions montrées dans la page du laboratoire : l'établissement, le laboratoire, puis le CHU quand au moins `HOSPITAL_MIN_SHARE` des contributions le mentionnent."""
    hospital = sum(s.mentions[HOSPITAL] for s in signatures)
    shown = [INSTITUTION, LABORATORY]
    if signatures and hospital / len(signatures) >= HOSPITAL_MIN_SHARE:
        shown.append(HOSPITAL)
    return shown


def lab_chart(summary: LabSummary, labels: dict[str, str], color: str) -> str:
    """Graphique SVG des contributions par année, avec un panneau par mention montrée."""
    parts = [Part(labels[m], summary.yearly_mentions[m]) for m in summary.shown]
    return year_share_panels(
        summary.years,
        summary.yearly_contributions,
        parts,
        color=color,
        title="Contributions par année, par mention",
    )


def _mean(values: Sequence[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


@dataclass(frozen=True, slots=True)
class LabSummary:
    """Chiffres d'un laboratoire, communs à sa page et au tableau de synthèse de l'institut."""

    persons: int
    """Personnes rattachées au laboratoire dans le SI RH pendant la période, et contributeurs."""
    contributors: int
    """Personnes avec au moins une contribution."""
    excluded: int
    """Personnes exclues (`excluded_persons`), absentes des autres chiffres."""
    lab_publications: LabPublications
    contributions: int
    mentions: dict[str, int]
    """Contributions par mention de `TABLE_MENTIONS`."""
    shown: list[str]
    """Mentions montrées dans le graphique (`mentions_shown`)."""
    years: list[int]
    yearly_contributions: list[int]
    """Contributions par année de `years`."""
    yearly_mentions: dict[str, list[int]]
    """Contributions par mention de `TABLE_MENTIONS` et par année de `years`."""
    publications: int
    without_full_name: int
    """Publications sans l'établissement en toutes lettres, tous auteurs confondus (`publications_named_in_full`)."""
    fwci_with: float | None
    """FWCI moyen des publications avec l'établissement en toutes lettres, sur les FWCI connus."""
    fwci_without: float | None
    fwci_all: float | None
    unmentioned_structures: list[tuple[str, int]]
    """Structures les plus fréquentes dans les adresses des contributions sans l'établissement en toutes lettres, avec leur nombre de contributions."""

    @property
    def listed(self) -> list[str]:
        """Mentions des tableaux : les mentions montrées, et la mention de l'établissement en toutes lettres."""
        return [m for m in TABLE_MENTIONS if m in self.shown or m == FULL_NAME]


def summarize(
    signatures: Sequence[ContributionSignature],
    years: Sequence[int],
    institution: Institution,
    members: set[int],
    excluded: int,
    lab_publications: LabPublications,
    named_publications: Collection[int],
) -> LabSummary:
    """Chiffres du laboratoire. `members` : personnes rattachées au laboratoire pendant la période (`lab_member_ids`). Les contributeurs rattachés au laboratoire hors de la période comptent aussi parmi les personnes. `named_publications` : publications qui nomment l'établissement en toutes lettres (`publications_named_in_full`)."""
    publications = list({s.publication_id: s for s in signatures}.values())
    with_full_name = [p for p in publications if p.publication_id in named_publications]
    without = [p for p in publications if p.publication_id not in named_publications]
    contributors = {s.person_id for s in signatures}
    flags = [
        (s.year, {**s.mentions, FULL_NAME: institution.named_in(s.addresses)}) for s in signatures
    ]
    structures = Counter(
        name
        for s, (_, f) in zip(signatures, flags, strict=True)
        if not f[FULL_NAME]
        for name in s.structures
    )
    return LabSummary(
        persons=len(members | contributors),
        contributors=len(contributors),
        excluded=excluded,
        lab_publications=lab_publications,
        contributions=len(signatures),
        mentions={m: sum(f[m] for _, f in flags) for m in TABLE_MENTIONS},
        shown=mentions_shown(signatures),
        years=list(years),
        yearly_contributions=[sum(s.year == y for s in signatures) for y in years],
        yearly_mentions={
            m: [sum(year == y and f[m] for year, f in flags) for y in years] for m in TABLE_MENTIONS
        },
        publications=len(publications),
        without_full_name=len(without),
        fwci_with=_mean([p.fwci for p in with_full_name]),
        fwci_without=_mean([p.fwci for p in without]),
        fwci_all=_mean([p.fwci for p in publications]),
        unmentioned_structures=sorted(structures.items(), key=lambda kv: (-kv[1], kv[0]))[
            :UNMENTIONED_STRUCTURES
        ],
    )


def _plural(count: int) -> str:
    return "s" if count > 1 else ""


def _share(part: int, whole: int) -> str:
    return percent(part, whole, decimals=0)


def lab_section(
    lab: Laboratory,
    summary: LabSummary,
    labels: dict[str, str],
    chart_path: str,
    institution_label: str,
) -> list[str]:
    """Page Markdown du laboratoire : personnes, publications qui mentionnent le laboratoire, mentions des contributions, graphique et tableau par année, publications avec et sans mention de l'établissement."""
    total = summary.contributions
    # Les panneaux gardent la même largeur d'une page à l'autre : le graphique à trois panneaux occupe toute la largeur du texte.
    chart_width = round(100 * panels_width(len(summary.shown)) / panels_width(len(MENTIONS)))
    mention_rows = [
        [labels[m], _number(summary.mentions[m]), _share(summary.mentions[m], total)]
        for m in summary.listed
    ]
    year_rows = [
        [
            str(year),
            _number(summary.yearly_contributions[i]),
            *(_number(summary.yearly_mentions[m][i]) for m in summary.listed),
        ]
        for i, year in enumerate(summary.years)
    ]
    with_full_name = summary.publications - summary.without_full_name
    publication_rows = [
        [
            f"Avec {labels[FULL_NAME]}",
            _number(with_full_name),
            _share(with_full_name, summary.publications),
            decimal(summary.fwci_with),
        ],
        [
            f"Sans {labels[FULL_NAME]}",
            _number(summary.without_full_name),
            _share(summary.without_full_name, summary.publications),
            decimal(summary.fwci_without),
        ],
        ["Total", _number(summary.publications), "", decimal(summary.fwci_all)],
    ]
    return [
        f"## {lab.title}",
        "",
        (
            f"**{_number(summary.persons)} personnes** rattachées au laboratoire dans le SI RH,"
            f" dont {_number(summary.contributors)} avec au moins une contribution."
            + (
                f" {_number(summary.excluded)} personne{_plural(summary.excluded)}"
                f" exclue{_plural(summary.excluded)}."
                if summary.excluded
                else ""
            )
        ),
        "",
        (
            f"**{_number(summary.lab_publications.total)} publications** mentionnent le laboratoire,"
            f" dont {_number(summary.lab_publications.with_hr_contributor)} avec au moins"
            f" un contributeur présent dans le SI RH {_of(institution_label)}."
        ),
        "",
        f"**{_number(total)} contributions**, sur {_number(summary.publications)} publications.",
        "",
        *table(["", "Contributions", "Part"], mention_rows),
        "",
        (
            "![Contributions par année : total en gris, part qui mentionne la structure en couleur]"
            f"({chart_path}){{width={chart_width}%}}"
        ),
        "",
        *table(["Année", "Contributions", *(labels[m] for m in summary.listed)], year_rows),
        "",
        *table(["", "Publications", "Part", "FWCI moyen"], publication_rows),
        "",
        *_unmentioned_section(summary, labels[FULL_NAME]),
    ]


def _unmentioned_section(summary: LabSummary, full_name_label: str) -> list[str]:
    """Structures les plus fréquentes dans les adresses des contributions sans l'établissement en toutes lettres. Vide sous `UNMENTIONED_MIN_SHARE`."""
    unmentioned = summary.contributions - summary.mentions[FULL_NAME]
    if not summary.contributions or unmentioned / summary.contributions < UNMENTIONED_MIN_SHARE:
        return []
    lines = [
        f"### Structures les plus fréquentes dans les adresses sans {full_name_label}",
        "",
        f"{_number(unmentioned)} contributions sans {full_name_label}.",
        "",
    ]
    if summary.unmentioned_structures:
        lines += [
            *table(
                ["Structure", "Contributions", "Part"],
                [
                    [name, _number(n), _share(n, unmentioned)]
                    for name, n in summary.unmentioned_structures
                ],
            ),
            "",
        ]
    return lines


def synthesis_table(
    rows: Sequence[tuple[Laboratory, LabSummary]], institution: Institution
) -> list[str]:
    """Tableau de synthèse de l'institut : une ligne par laboratoire. La part de la mention CHU figure seulement pour les laboratoires où elle est montrée."""
    return table(
        [
            "Laboratoire",
            "Contributions",
            f"Mention {institution.label}",
            f"{institution.name} en toutes lettres",
            "Mention laboratoire",
            "Mention CHU",
            "Publications",
            f"Sans {institution.name} en toutes lettres",
        ],
        [
            [
                lab.label,
                _number(s.contributions),
                _share(s.mentions[INSTITUTION], s.contributions),
                _share(s.mentions[FULL_NAME], s.contributions),
                _share(s.mentions[LABORATORY], s.contributions),
                _share(s.mentions[HOSPITAL], s.contributions) if HOSPITAL in s.shown else "–",
                _number(s.publications),
                _share(s.without_full_name, s.publications),
            ]
            for lab, s in rows
        ],
    )


def _the(label: str) -> str:
    """Sigle précédé de l'article élidé devant une voyelle : « l'UCA »."""
    return f"l'{label}" if label[:1].upper() in "AEIOUYÉÈÊÂÎÔÛ" else label


def _of(label: str) -> str:
    """Complément du nom introduit par « de » : « de l'UCA »."""
    return f"de {_the(label)}"


def _quoted_list(words: Sequence[str]) -> str:
    """« A », « B » ou « C »."""
    quoted = [f"« {w} »" for w in words]
    return f"{', '.join(quoted[:-1])} ou {quoted[-1]}" if len(quoted) > 1 else quoted[0]


def _criteria(
    institution: Institution, years: Sequence[int], hr_export: date | None, *, exclusions: bool
) -> list[str]:
    type_labels = [
        DOC_TYPE_LABELS[t].singular.lower() for t in DOC_TYPE_FAMILIES["publications"].types
    ]
    sources = " et ".join(sorted(source_label(s) for s in RANKING_SOURCES))
    threshold = _share(round(HOSPITAL_MIN_SHARE * 100), 100)
    export = f" (extraction du {long_date(hr_export)})" if hr_export else ""
    lines = [
        "Critères de sélection des publications :",
        "",
        f"- **type de document** : {', '.join(type_labels)} ;",
        f"- **année de publication** : {years[0]} à {years[-1]} ;",
        f"- présence d'une **signature institutionnelle** exploitable dans les métadonnées du document (sources {sources} uniquement) ;",
        f"- auteur présent dans le **SI RH** {_of(institution.label)}{export} et rattaché au laboratoire.",
        "",
        (
            f"Les contributions sans mention {_of(institution.label)} ni du laboratoire sont ignorées"
            " hors de la période de présence de l'auteur au laboratoire et dans les"
            f" {ARRIVAL_DELAY_MONTHS} mois qui suivent son arrivée."
        ),
        *(
            [
                "",
                "Les personnes exclues signent leurs publications avec un autre laboratoire que leur laboratoire de rattachement dans le SI RH.",
            ]
            if exclusions
            else []
        ),
        "",
        "Définitions :",
        "",
        "- **contribution** : participation d'un auteur du laboratoire à une publication ;",
        "- **mention d'une structure** : une adresse de la contribution nomme la structure ;",
        (
            f"- **{institution.name} en toutes lettres** : une adresse de la contribution contient"
            f" {_quoted_list([institution.marker])} précédé ou suivi de"
            f" {_quoted_list(UNIVERSITY_WORDS)} ;"
        ),
        f"- **mention CHU** : montrée pour les laboratoires où au moins {threshold} des contributions mentionnent le CHU.",
    ]
    # Espace insécable devant les deux-points et les points-virgules.
    return [line.replace(" :", " :").replace(" ;", " ;") for line in lines]


def institute_report(
    institute: Institute,
    rows: Sequence[tuple[Laboratory, LabSummary]],
    sections: Sequence[str],
    *,
    institution: Institution,
    years: Sequence[int],
    generated_on: date,
    hr_export: date | None,
) -> str:
    """Rapport Markdown de l'institut : critères, définitions, synthèse, puis une page par laboratoire."""
    lines = [
        f"# Signature des publications — {institute.title}",
        "",
        f"Données au {long_date(generated_on)}.",
        "",
        *_criteria(institution, years, hr_export, exclusions=any(s.excluded for _, s in rows)),
        "",
        "## Synthèse",
        "",
        *synthesis_table(rows, institution),
        "",
        *sections,
    ]
    return "\n".join(lines)


def markdown_to_pdf(markdown: Path, *, brand_hue: int) -> Path | None:
    """Convertit le rapport Markdown en PDF, à côté du fichier Markdown. Renvoie `None` quand pandoc ou Chrome manque."""
    pandoc = shutil.which("pandoc")
    chrome = next(
        (
            p
            for name in ("google-chrome", "chromium", "chromium-browser")
            if (p := shutil.which(name))
        ),
        None,
    )
    if pandoc is None or chrome is None:
        log.warning("PDF non produit : pandoc ou Chrome introuvable")
        return None
    pdf = markdown.with_suffix(".pdf")
    with tempfile.TemporaryDirectory() as tmp:
        header = Path(tmp) / "header.html"
        header.write_text(
            f"<style>:root {{ --brand-hue: {brand_hue}; }}</style>\n", encoding="utf-8"
        )
        html = Path(tmp) / "report.html"
        subprocess.run(  # noqa: S603 — commande écrite ici, chemins produits par le script
            [
                pandoc,
                markdown.name,
                "--from=markdown",
                "--to=html5",
                "--standalone",
                "--self-contained",
                f"--css={STYLESHEET}",
                f"--include-in-header={header}",
                "--metadata=lang:fr",
                f"--metadata=pagetitle:{markdown.stem}",
                f"--output={html}",
            ],
            cwd=markdown.parent,
            check=True,
        )
        subprocess.run(  # noqa: S603 — commande écrite ici, chemins produits par le script
            [
                chrome,
                "--headless=new",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf.resolve()}",
                html.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
    return pdf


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
    parser.add_argument(
        "--extra-institute",
        nargs="*",
        dest="extra_institutes",
        default=["inp_clermont"],
        metavar="CODE",
        help="codes des structures traitées comme des instituts, avec leurs unités filles (inp_clermont) ; sans code, aucune",
    )
    generated_on = today()
    parser.add_argument("--from-year", type=int, default=2021, help="première année (2021)")
    parser.add_argument(
        "--to-year",
        type=int,
        default=generated_on.year - 1,
        help=f"dernière année ({generated_on.year - 1})",
    )
    output_dir = REPORTS_DIR / generated_on.isoformat()
    parser.add_argument("--output-dir", type=Path, default=output_dir, help=f"({output_dir})")
    parser.add_argument(
        "--excluded-persons",
        type=Path,
        default=EXCLUDED_PERSONS,
        metavar="FICHIER",
        help=f"identifiants des personnes exclues, un par ligne ({EXCLUDED_PERSONS})",
    )
    parser.add_argument(
        "--not-arrival",
        action="append",
        dest="not_arrivals",
        type=date.fromisoformat,
        metavar="AAAA-MM-JJ",
        help=(
            "date de début de période de présence sans délai après l'arrivée"
            f" (option répétable ; {NOT_ARRIVAL} par défaut)"
        ),
    )
    args = parser.parse_args()
    not_arrivals = set(args.not_arrivals or [NOT_ARRIVAL])
    period = (date(args.from_year, 1, 1), date(args.to_year, 12, 31))

    with get_sync_engine().connect() as conn:
        home = institution(conn, args.institution)
        if home is None:
            log.error("Établissement inconnu : %s", args.institution)
            return 1
        known_extra = set(
            conn.execute(
                text("SELECT code FROM structures WHERE code = ANY(:codes)"),
                {"codes": args.extra_institutes},
            ).scalars()
        )
        if unknown_extra := set(args.extra_institutes) - known_extra:
            log.error("Structures inconnues : %s", ", ".join(sorted(unknown_extra)))
            return 1
        every = institutes(conn, home.id, period, None, args.extra_institutes)
        selected = (
            institutes(conn, home.id, period, args.structures, args.extra_institutes)
            if args.structures
            else every
        )
        found = {lab.code for i in selected for lab in i.laboratories}
        unknown = set(args.structures or ()) - found
        if unknown:
            log.error("Laboratoires hors des instituts : %s", ", ".join(sorted(unknown)))
            return 1
        hospitals = hospital_ids(conn)
        brand_hue = PerimetersQueries(conn).institution().brand_hue
        hr_export = last_hr_export(conn)
        excluded = excluded_persons(args.excluded_persons)
        signatures: dict[int, list[ContributionSignature]] = {}
        members: dict[int, set[int]] = {}
        excluded_members: dict[int, int] = {}
        publications: dict[int, LabPublications] = {}
        named_publications: dict[int, set[int]] = {}
        periods = {lab.id: lab_periods(conn, lab.id) for i in every for lab in i.laboratories}
        for lab in {lab.id: lab for i in selected for lab in i.laboratories}.values():
            rows = scoped_signatures(
                conn,
                lab_persons_scope(lab.id),
                first_year=args.from_year,
                last_year=args.to_year,
                mentions={
                    INSTITUTION: [home.id],
                    LABORATORY: laboratory_structure_ids(conn, lab.id),
                    HOSPITAL: hospitals,
                },
                publication_mentions={INSTITUTION: [home.id]},
            )
            here = periods[lab.id]
            counted = [
                s
                for s in rows
                if counts(
                    s,
                    here.get(s.person_id, ()),
                    [
                        p
                        for other, persons in periods.items()
                        if other != lab.id
                        for p in persons.get(s.person_id, ())
                    ],
                    not_arrivals,
                )
            ]
            present = lab_member_ids(conn, lab.id, first_day=period[0], last_day=period[1])
            excluded_members[lab.id] = len((present | {s.person_id for s in counted}) & excluded)
            signatures[lab.id] = [s for s in counted if s.person_id not in excluded]
            members[lab.id] = present - excluded
            publications[lab.id] = lab_publications(
                conn, lab.id, first_year=args.from_year, last_year=args.to_year
            )
            named_publications[lab.id] = publications_named_in_full(
                conn, home, {s.publication_id for s in signatures[lab.id]}
            )

    years = list(range(args.from_year, args.to_year + 1))
    color = part_color(brand_hue)
    for institute in selected:
        folder = args.output_dir / institute.code
        folder.mkdir(parents=True, exist_ok=True)
        summaries: list[tuple[Laboratory, LabSummary]] = []
        sections: list[str] = []
        for lab in institute.laboratories:
            rows = signatures[lab.id]
            log.info("%s : %d contributions", lab.code, len(rows))
            if not rows:
                continue
            labels = {
                INSTITUTION: f"Mention {home.label}",
                FULL_NAME: f"{home.name} en toutes lettres",
                LABORATORY: f"Mention {lab.label}",
                HOSPITAL: "Mention CHU",
            }
            (folder / f"{lab.code}.csv").write_text(
                signatures_csv(rows, home, named_publications[lab.id]),
                encoding="utf-8",
                newline="",
            )
            chart = folder / f"{lab.code}.svg"
            summary = summarize(
                rows,
                years,
                home,
                members[lab.id],
                excluded_members[lab.id],
                publications[lab.id],
                named_publications[lab.id],
            )
            chart.write_text(lab_chart(summary, labels, color), encoding="utf-8")
            summaries.append((lab, summary))
            sections += lab_section(
                lab, summary, labels, f"{institute.code}/{chart.name}", home.label
            )
        markdown = args.output_dir / f"{institute.code}.md"
        markdown.write_text(
            institute_report(
                institute,
                summaries,
                sections,
                institution=home,
                years=years,
                generated_on=generated_on,
                hr_export=hr_export,
            ),
            encoding="utf-8",
        )
        pdf = markdown_to_pdf(markdown, brand_hue=brand_hue)
        log.info("Rapport écrit : %s%s", markdown, f", {pdf.name}" if pdf else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

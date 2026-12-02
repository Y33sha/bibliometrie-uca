"""Tâche `persons.resolve_contributions` : rattachement des contributions sans personne à une personne (`domain.persons.contribution_matching`).

Les épinglages s'appliquent d'abord : une contribution à contribution source épinglée prend la personne épinglée (`pinned_contributions_sql`). Sinon, une contribution rattachée garde sa personne jusqu'à son entrée dans la file `Queue.CONTRIBUTION_RESOLUTION`. Une contribution entre dans cette file quand ses contributions sources changent, ou quand l'identifiant ou la forme de nom à l'origine du rattachement est invalidé.

Sont décidées :

- les contributions sans personne du périmètre, ou ayant une contribution source épinglée, ou une contribution source à identifiant fiable d'attribution confirmée ou authentifiée, à une personne non marquée hors périmètre ;
- les contributions non manuelles de la file ;
- à chaque passage, les contributions non manuelles hors du périmètre, d'une publication à indice de la publication seule ou rattachées par le nom.

Une contribution décidée garde sa personne si sa décision la désigne encore, et la perd sinon. `--rebuild-persons` met en file toutes les contributions rattachées hors épinglage. Les contributions se décident par lots de publications, contre l'index chargé en début de tâche. Le contexte d'une contribution départage les personnes candidates d'une forme de nom ambiguë (`decide_with_tie_break`). Les contributions du périmètre au nom inconnu sont traitées ensuite, une à une, contre l'index tenu à jour. Chacune rejoint une personne créée dans le même passage, ou fonde la sienne (`create_persons`).
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from itertools import batched

from sqlalchemy import Connection, Row, text

from domain.contributions.contribution_roles import ContributionRole
from domain.errors import ValidationError
from domain.normalize import normalize_text
from domain.persons.contribution_matching import (
    IDENTIFIER_ORDER,
    NAME_MATCH_REASONS,
    AlignedContribution,
    AlignedSourceContribution,
    ContributionDecision,
    ContributionMatchReason,
    ContributionOutcome,
    ContributionSkipReason,
    PersonIndex,
    decide_contribution,
    founding_name,
    identifiers_to_attribute,
    settle_publication,
)
from domain.persons.contributor_name import ContributorName
from domain.persons.identifiers import HUMAN_ATTRIBUTION_STATUSES, PersonIdentifierType
from domain.persons.person import PersonExclusion, validated_name
from domain.persons.source_contribution_matching import Namesake
from domain.persons.tie_break import break_tie
from infrastructure.db.queues import Queue, delete_processed, enqueue, snapshot
from infrastructure.repositories.person_repository import PgPersonRepository
from infrastructure.sql_fragments import (
    CONTRIBUTIONS_AND_SOURCES,
    DETACHED_CONTRIBUTION,
    PUBLICATION_ONLY_EVIDENCE_SQL,
    in_clause,
    pinned_contributions_sql,
    strong_identifier_source_contributions,
    usable_identifier,
)
from pipeline.runtime.observability.log_format import (
    BRANCH,
    LAST_BRANCH,
    breakdown,
    inflect,
    open_section,
    quantity,
)
from pipeline.runtime.observability.logging_scope import ScopedOrPlainLogger
from pipeline.runtime.observability.progress import Progress, track_progress, waiting
from pipeline.transformation.persons.first_names import complete_reduced_first_names
from pipeline.transformation.persons.metrics import IDENTIFIED_KEY
from pipeline.transformation.persons.person_writes import add_identifiers_from_contributions
from pipeline.transformation.persons.populate_person_name_forms import (
    populate as populate_person_name_forms,
)
from pipeline.transformation.persons.store import (
    fetch_anchored_persons,
    fetch_contribution_contexts,
    fetch_identifier_to_person_map,
    fetch_name_form_map,
    fetch_name_form_status_map,
    fetch_namesakes,
    fetch_person_profiles,
    fetch_rejected_person_ids_by_publication,
)

_RESOLUTION_SNAPSHOT = "contribution_resolution_snapshot"
"""Relevé de la file des contributions à redécider (`Queue.CONTRIBUTION_RESOLUTION`), pris en début de tâche."""

_CANDIDATES_TABLE = "contribution_resolution_candidates"
"""Contributions à décider et leur publication, matérialisées en début de tâche."""

_BATCH_PUBLICATIONS = 4000
"""Publications par lot de décision. Seules les contributions sources d'un lot sont en mémoire."""

_SEARCHED_IDENTIFIERS = f"""(
    SELECT pi.person_id, pi.id_type, pi.id_value
    FROM person_identifiers pi
    JOIN persons p ON p.id = pi.person_id
    WHERE p.exclusion IS DISTINCT FROM '{PersonExclusion.OUT_OF_PERIMETER}'
      AND pi.status::text IN {in_clause(HUMAN_ATTRIBUTION_STATUSES)}
)"""
"""Attributions confirmées ou authentifiées qui font décider une contribution sans personne, hors périmètre compris. Une personne marquée hors périmètre garde les contributions où elle est déjà rattachée, sans en gagner par la recherche de ses identifiants."""

_PUBLICATION_ONLY_EVIDENCE = f"""g.publication_id IN (
    SELECT sr_doc.publication_id
    FROM source_contribution_structures scs_doc
    JOIN source_contributions sc_doc ON sc_doc.id = scs_doc.source_contribution_id
    JOIN source_records sr_doc ON sr_doc.id = sc_doc.source_record_id
    WHERE scs_doc.evidence = ANY({PUBLICATION_ONLY_EVIDENCE_SQL})
      AND sc_doc.perimeter_evidence && {PUBLICATION_ONLY_EVIDENCE_SQL}
)"""
"""Condition vraie quand la publication de la contribution `g` a un indice de la publication seule (`PUBLICATION_ONLY_EVIDENCE`), porté par une contribution source. La vue `source_contribution_structures` restreint la recherche aux contributions sources atteintes par ces indices."""

_CANDIDATES_SQL = " UNION ".join(
    [
        """
        SELECT id AS contribution_id FROM contributions
        WHERE person_id IS NULL AND in_perimeter
        """,
        f"""
        SELECT g.id AS contribution_id FROM contributions g
        WHERE NOT g.in_perimeter
          AND g.resolution_mode IS DISTINCT FROM '{ContributionMatchReason.MANUAL}'
          AND ({_PUBLICATION_ONLY_EVIDENCE}
               OR g.resolution_mode::text IN {in_clause(NAME_MATCH_REASONS)})
        """,
        """
        SELECT gm.contribution_id
        FROM confirmed_source_contributions ca
        JOIN aligned_source_contributions gm ON gm.source_contribution_id = ca.source_contribution_id
        JOIN contributions g ON g.id = gm.contribution_id
        WHERE g.person_id IS NULL
        """,
        f"""
        SELECT g.id AS contribution_id
        FROM {_RESOLUTION_SNAPSHOT} q
        JOIN contributions g ON g.id = q.id
        WHERE g.resolution_mode IS DISTINCT FROM '{ContributionMatchReason.MANUAL}'
        """,
        *(
            strong_identifier_source_contributions(
                id_type,
                identifiers=_SEARCHED_IDENTIFIERS,
                select="gm.contribution_id",
                joins="""
                    JOIN aligned_source_contributions gm ON gm.source_contribution_id = sc_auth.id
                    JOIN contributions g ON g.id = gm.contribution_id
                """,
                where="g.person_id IS NULL",
            )
            for id_type in IDENTIFIER_ORDER
        ),
    ]
)
"""`contributions.in_perimeter` réunit les indices de périmètre de ses contributions sources (`propagate_contribution_attributes_sql`). Une contribution hors du périmètre est décidée de nouveau à chaque exécution dans une publication à indice de la publication seule, ou si elle est rattachée par le nom."""

_IDENTIFIERS_OBJECT = ", ".join(
    f"'{t.value}', {usable_identifier(repr(t.value), source_contribution='sc')}"
    for t in PersonIdentifierType
)


def _members_sql(restriction: str) -> str:
    """Renvoie la requête des contributions sources des contributions retenues par `restriction` (jointures et clause `WHERE` sur `g`)."""
    return f"""
        SELECT g.id AS contribution_id, g.publication_id, g.in_perimeter, g.roles,
               {_PUBLICATION_ONLY_EVIDENCE} AS publication_only_evidence,
               sc.source::text AS source, sc.raw_author_name, sc.raw_last_name, sc.raw_first_name,
               jsonb_strip_nulls(jsonb_build_object({_IDENTIFIERS_OBJECT})) AS identifiers,
               (SELECT ca.person_id FROM confirmed_source_contributions ca
                WHERE ca.source_contribution_id = sc.id) AS pinned_person_id
        FROM {CONTRIBUTIONS_AND_SOURCES}
        {restriction}
        ORDER BY g.id
    """


_CANDIDATE_MEMBERS_SQL = _members_sql(f"""
    JOIN {_CANDIDATES_TABLE} c ON c.contribution_id = g.id
    WHERE c.publication_id = ANY(:publications)
""")

_CONTRIBUTION_MEMBERS_SQL = _members_sql("WHERE g.id = ANY(:contributions)")

_MARK_ALL_SQL = f"""
    SELECT id FROM contributions
    WHERE person_id IS NOT NULL AND resolution_mode IS DISTINCT FROM '{ContributionMatchReason.MANUAL}'
"""
"""Contributions rattachées hors épinglage, mises en file par `--rebuild-persons`."""

_TAKEN_SQL = """
    SELECT publication_id, array_agg(person_id) AS person_ids
    FROM contributions
    WHERE person_id IS NOT NULL AND publication_id = ANY(:publications) AND id <> ALL(:contributions)
    GROUP BY publication_id
"""
"""Personnes rattachées à une contribution de chaque publication, hors des contributions à décider."""

_WRITE_SQL = text("""
    UPDATE contributions g
    SET person_id = u.person_id, resolution_mode = CAST(u.mode AS resolution_mode)
    FROM unnest(CAST(:ids AS integer[]), CAST(:persons AS integer[]), CAST(:modes AS text[]))
        AS u(id, person_id, mode)
    WHERE g.id = u.id
      AND (g.person_id, g.resolution_mode::text) IS DISTINCT FROM (u.person_id, u.mode)
    RETURNING g.id, old.person_id IS DISTINCT FROM new.person_id AS person_changed
""")
"""Seules les contributions dont la personne ou le mode change sont écrites."""

_RELEASE_SQL = text(f"""
    UPDATE contributions g SET {DETACHED_CONTRIBUTION}
    FROM unnest(CAST(:ids AS integer[]), CAST(:persons AS integer[])) AS u(id, person_id)
    WHERE g.id = u.id AND g.person_id IS NOT NULL AND g.person_id IS DISTINCT FROM u.person_id
""")
"""Contributions décidées rattachées à une autre personne que celle désignée par leur décision : elles perdent leur personne."""


def load_index(conn: Connection, conflicting: frozenset[int] = frozenset()) -> PersonIndex:
    """Renvoie l'index complet des personnes : identifiants attribués, formes de nom, verdicts des formes, homonymes par nom de famille.

    Args:
        conflicting: personnes au prénom réduit, auxquelles les contributions donnent plusieurs prénoms pleins (`Namesake.conflicting`).
    """
    namesakes: dict[str, list[Namesake]] = defaultdict(list)
    for namesake in fetch_namesakes(conn):
        namesakes[normalize_text(namesake.last_name)].append(
            namesake._replace(conflicting=namesake.person_id in conflicting)
        )
    return PersonIndex(
        identifiers={t: fetch_identifier_to_person_map(conn, t) for t in IDENTIFIER_ORDER},
        name_forms=fetch_name_form_map(conn),
        name_form_status=fetch_name_form_status_map(conn),
        namesakes=namesakes,
        anchored=fetch_anchored_persons(conn),
    )


def mark_all_for_resolution(conn: Connection) -> int:
    """Met en file de redécision (`Queue.CONTRIBUTION_RESOLUTION`) les contributions rattachées hors épinglage. Renvoie le nombre de contributions marquées."""
    return enqueue(conn, Queue.CONTRIBUTION_RESOLUTION, _MARK_ALL_SQL, {})


def prepare_candidates(conn: Connection) -> list[int]:
    """Matérialise les contributions à décider et renvoie leurs publications, triées.

    Les contributions à décider sont les contributions sans personne et les contributions non manuelles de la file. La file est relevée (`snapshot`). `resolve_contributions` supprime ensuite de la file les marquages relevés.

    La table temporaire est analysée : l'estimation du nombre de contributions guide la jointure avec leurs contributions sources.
    """
    snapshot(conn, Queue.CONTRIBUTION_RESOLUTION, _RESOLUTION_SNAPSHOT)
    conn.execute(text(f"DROP TABLE IF EXISTS pg_temp.{_CANDIDATES_TABLE}"))
    conn.execute(
        text(f"""
            CREATE TEMP TABLE {_CANDIDATES_TABLE} AS
            SELECT c.contribution_id, g.publication_id
            FROM ({_CANDIDATES_SQL}) c
            JOIN contributions g ON g.id = c.contribution_id
        """)
    )
    conn.execute(text(f"ALTER TABLE {_CANDIDATES_TABLE} ADD PRIMARY KEY (contribution_id)"))
    conn.execute(text(f"CREATE INDEX ON {_CANDIDATES_TABLE} (publication_id)"))
    conn.execute(text(f"ANALYZE {_CANDIDATES_TABLE}"))
    return list(
        conn.execute(
            text(f"SELECT DISTINCT publication_id FROM {_CANDIDATES_TABLE} ORDER BY 1")
        ).scalars()
    )


def candidate_batches(publication_ids: list[int]) -> Iterator[tuple[int, ...]]:
    """Découpe les publications des contributions à décider en lots de `_BATCH_PUBLICATIONS`."""
    return batched(publication_ids, _BATCH_PUBLICATIONS, strict=False)


Candidates = dict[int, dict[int, AlignedContribution]]
"""Contributions à décider, par publication puis par identifiant de contribution."""


def load_candidate_contributions(conn: Connection, publication_ids: Sequence[int]) -> Candidates:
    """Renvoie les contributions à décider des publications `publication_ids`. Suit `prepare_candidates`."""
    return _aligned_contributions(
        conn.execute(text(_CANDIDATE_MEMBERS_SQL), {"publications": list(publication_ids)})
    )


def load_contributions(conn: Connection, contribution_ids: Sequence[int]) -> Candidates:
    """Renvoie les contributions `contribution_ids`."""
    return _aligned_contributions(
        conn.execute(text(_CONTRIBUTION_MEMBERS_SQL), {"contributions": list(contribution_ids)})
    )


def _aligned_contributions(rows: Iterable[Row[tuple[object, ...]]]) -> Candidates:
    members: dict[int, dict[int, list[AlignedSourceContribution]]] = defaultdict(
        lambda: defaultdict(list)
    )
    attributes: dict[int, tuple[bool, tuple[str, ...], bool]] = {}
    for r in rows:
        attributes[r.contribution_id] = (
            r.in_perimeter,
            tuple(r.roles or ()),
            r.publication_only_evidence,
        )
        members[r.publication_id][r.contribution_id].append(
            AlignedSourceContribution(
                source=r.source,
                name=ContributorName.from_columns(
                    r.raw_author_name, r.raw_last_name, r.raw_first_name
                ),
                identifiers=r.identifiers,
                pinned_person_id=r.pinned_person_id,
            )
        )
    return {
        publication_id: {
            contribution_id: AlignedContribution(
                tuple(contribution_members), *attributes[contribution_id]
            )
            for contribution_id, contribution_members in by_contribution.items()
        }
        for publication_id, by_contribution in members.items()
    }


def taken_persons(conn: Connection, candidates: Candidates) -> dict[int, frozenset[int]]:
    """Renvoie, pour chaque publication des contributions à décider, les personnes rattachées à une autre contribution."""
    rows = conn.execute(
        text(_TAKEN_SQL),
        {
            "publications": list(candidates),
            "contributions": [
                contribution_id
                for by_contribution in candidates.values()
                for contribution_id in by_contribution
            ],
        },
    )
    return {r.publication_id: frozenset(r.person_ids) for r in rows}


def decide_with_tie_break(
    conn: Connection,
    candidates: Candidates,
    index: PersonIndex,
    rejected: dict[int, frozenset[int]],
) -> dict[int, ContributionDecision]:
    """Renvoie la décision de chaque contribution (`decide_contribution`), avant l'arbitrage entre les contributions d'une publication. Le contexte de la contribution départage les personnes candidates d'une forme de nom ambiguë (`break_tie`)."""
    decisions = {
        contribution_id: decide_contribution(
            contribution, index, rejected.get(publication_id, frozenset())
        )
        for publication_id, by_contribution in candidates.items()
        for contribution_id, contribution in by_contribution.items()
    }
    ambiguous = [
        contribution_id
        for contribution_id, decision in decisions.items()
        if decision.reason == ContributionSkipReason.AMBIGUOUS_NAME_FORM
    ]
    if ambiguous:
        contexts = fetch_contribution_contexts(conn, ambiguous)
        profiles = fetch_person_profiles(
            conn,
            {p for contribution_id in ambiguous for p in decisions[contribution_id].candidates},
        )
        for contribution_id in ambiguous:
            decisions[contribution_id] = break_tie(
                decisions[contribution_id], contexts[contribution_id], profiles
            )
    return decisions


def settle_contributions(
    candidates: Candidates,
    decisions: dict[int, ContributionDecision],
    taken: dict[int, frozenset[int]],
    progress: Progress | None = None,
) -> dict[int, ContributionDecision]:
    """Renvoie la décision de chaque contribution, avec au maximum une personne par publication (`settle_publication`).

    Args:
        progress: avance d'une contribution décidée ; retient les contributions rattachées.
    """
    settled_decisions: dict[int, ContributionDecision] = {}
    for publication_id, by_contribution in candidates.items():
        decided = {
            contribution_id: (decisions[contribution_id], len(contribution.members))
            for contribution_id, contribution in by_contribution.items()
        }
        settled = settle_publication(decided, taken.get(publication_id, frozenset()))
        if progress is not None:
            for decision in settled.values():
                progress.advance()
                if decision.outcome == ContributionOutcome.MATCH:
                    progress.keep()
        settled_decisions |= settled
    return settled_decisions


def release_contributions(conn: Connection, decisions: dict[int, ContributionDecision]) -> int:
    """Retire leur personne aux contributions rattachées par leur décision à une autre personne, à une personne à créer ou à aucune. Précède toute écriture : une publication compte au maximum une personne, et la personne retirée peut revenir à une autre contribution de la publication. Renvoie le nombre de contributions concernées."""
    if not decisions:
        return 0
    return conn.execute(
        _RELEASE_SQL,
        {
            "ids": list(decisions),
            "persons": [
                d.person_id if d.outcome == ContributionOutcome.MATCH else None
                for d in decisions.values()
            ],
        },
    ).rowcount


def write_decisions(
    conn: Connection, decisions: dict[int, ContributionDecision]
) -> tuple[int, set[int]]:
    """Écrit la personne et le mode des contributions rattachées, quand ils changent. Renvoie le nombre de contributions écrites, et celles dont la personne change."""
    matched = [
        (contribution_id, d.person_id, str(d.reason))
        for contribution_id, d in decisions.items()
        if d.outcome == ContributionOutcome.MATCH
    ]
    if not matched:
        return 0, set()
    ids, persons, modes = zip(*matched, strict=True)
    rows = conn.execute(
        _WRITE_SQL, {"ids": list(ids), "persons": list(persons), "modes": list(modes)}
    ).all()
    return len(rows), {row.id for row in rows if row.person_changed}


def attribute_identifiers(
    conn: Connection,
    candidates: Candidates,
    decisions: dict[int, ContributionDecision],
) -> None:
    """Attribue en attente, à la personne de chaque contribution rattachée par la décision, les identifiants fiables de ses contributions sources (`identifiers_to_attribute`)."""
    members_by_contribution = {
        contribution_id: contribution.members
        for by_contribution in candidates.values()
        for contribution_id, contribution in by_contribution.items()
    }
    repo = PgPersonRepository(conn)
    for contribution_id, decision in decisions.items():
        if decision.outcome != ContributionOutcome.MATCH or decision.person_id is None:
            continue
        add_identifiers_from_contributions(
            decision.person_id,
            identifiers_to_attribute(members_by_contribution[contribution_id], decision),
            repo=repo,
        )


def create_persons(
    conn: Connection,
    candidates: Candidates,
    decisions: dict[int, ContributionDecision],
    index: PersonIndex,
    rejected: dict[int, frozenset[int]],
    taken: dict[int, frozenset[int]],
    progress: Progress | None = None,
) -> int:
    """Traite une à une les contributions à décision de création, contre l'index tenu à jour. Met `decisions` à jour et renvoie le nombre de personnes créées.

    Une contribution désignée par une personne créée dans le même passage rejoint cette personne. Sinon, une personne est créée depuis son nom (`founding_name`) et enregistrée dans l'index. Une personne déjà rattachée à une autre contribution de la publication reste à cette autre contribution. Les noms des contributions sources d'une contribution rattachée deviennent des formes de nom de sa personne dans l'index, comme le fait `populate_person_name_forms` en base.

    Args:
        progress: avance d'une contribution traitée ; retient les personnes créées.
    """
    repo = PgPersonRepository(conn)
    created = 0
    for publication_id in sorted(candidates):
        by_contribution = candidates[publication_id]
        taken_here = set(taken.get(publication_id, frozenset())) | {
            decisions[contribution_id].person_id
            for contribution_id in by_contribution
            if decisions[contribution_id].outcome == ContributionOutcome.MATCH
        }
        for contribution_id in sorted(by_contribution):
            if decisions[contribution_id].outcome != ContributionOutcome.CREATE:
                continue
            contribution = by_contribution[contribution_id]
            members = contribution.members
            if progress is not None:
                progress.advance()
            decision = decide_with_tie_break(
                conn, {publication_id: {contribution_id: contribution}}, index, rejected
            )[contribution_id]
            if decision.outcome == ContributionOutcome.CREATE:
                try:
                    last_name, first_name = validated_name(*founding_name(members))
                except ValidationError:
                    continue
                person_id = repo.create(last_name, first_name)
                identifiers = identifiers_to_attribute(members, decision)
                index.register(
                    person_id,
                    last_name,
                    first_name,
                    {k: v for attributed in identifiers for k, v in attributed.items()},
                )
                created += 1
                if progress is not None:
                    progress.keep()
                decision = ContributionDecision(
                    ContributionOutcome.CREATE,
                    person_id,
                    ContributionMatchReason.NAME,
                    decision.refused,
                )
            elif decision.outcome == ContributionOutcome.MATCH and decision.person_id in taken_here:
                decision = ContributionDecision(
                    ContributionOutcome.SKIP,
                    reason=ContributionSkipReason.PERSON_IN_OTHER_CONTRIBUTION,
                    refused=decision.refused,
                )
            decisions[contribution_id] = decision
            if decision.person_id is None or decision.outcome == ContributionOutcome.SKIP:
                continue
            conn.execute(
                _WRITE_SQL,
                {
                    "ids": [contribution_id],
                    "persons": [decision.person_id],
                    "modes": [str(decision.reason)],
                },
            )
            add_identifiers_from_contributions(
                decision.person_id, identifiers_to_attribute(members, decision), repo=repo
            )
            index.add_name_forms(
                decision.person_id, (m.name_forms[0] for m in members if m.name_forms)
            )
            taken_here.add(decision.person_id)
    return created


def apply_pins(conn: Connection) -> int:
    """Rattache à la personne épinglée les contributions à contribution source épinglée (`pinned_contributions_sql`). Renvoie le nombre de contributions rattachées."""
    release, attach = pinned_contributions_sql("SELECT id FROM contributions")
    conn.execute(text(release))
    return conn.execute(text(attach)).rowcount


_MODE_LABELS: dict[ContributionMatchReason, str] = {
    ContributionMatchReason.MANUAL: "par épinglage",
    ContributionMatchReason.ORCID: "par ORCID",
    ContributionMatchReason.HAL_PERSON_ID: "par compte HAL",
    ContributionMatchReason.IDREF: "par IdRef",
    ContributionMatchReason.NAME: "par nom sans homonymie",
    ContributionMatchReason.COMPATIBLE_NAME: "par initiales compatibles",
    ContributionMatchReason.COAUTHORS: "par nom ambigu, départagé par les coauteurs",
    ContributionMatchReason.LABORATORY: "par nom ambigu, départagé par le laboratoire",
    ContributionMatchReason.HAL_STRUCTURE: "par nom ambigu, départagé par la structure HAL",
    ContributionMatchReason.SERIAL: "par nom ambigu, départagé par la revue",
    ContributionMatchReason.ACTIVITY_YEARS: "par nom ambigu, départagé par les années d'activité",
}
"""Libellés des modes de rattachement dans le journal."""


def identified_by_mode(
    decisions: dict[int, ContributionDecision], changed: set[int], pinned: int
) -> Counter[ContributionMatchReason]:
    """Compte les contributions dont la personne change, par mode de rattachement. Les épinglages appliqués avant la décision comptent dans le mode `manual`."""
    by_mode: Counter[ContributionMatchReason] = Counter(
        d.reason
        for contribution_id, d in decisions.items()
        if contribution_id in changed
        and d.outcome == ContributionOutcome.MATCH
        and isinstance(d.reason, ContributionMatchReason)
    )
    by_mode[ContributionMatchReason.MANUAL] += pinned
    return by_mode


def _log_identified(logger: ScopedOrPlainLogger, by_mode: Counter[ContributionMatchReason]) -> None:
    """Journalise les contributions dont la personne change, par mode de rattachement, nombres alignés à droite."""
    total = sum(by_mode.values())
    breakdown(
        logger,
        f"{quantity(total, 'contribution')} {inflect(total, 'identifiée')}, dont",
        ((by_mode[mode], label) for mode, label in _MODE_LABELS.items()),
    )


def unidentified_orphans(
    candidates: Candidates,
    decisions: dict[int, ContributionDecision],
) -> list[ContributionDecision]:
    """Décisions des contributions laissées sans personne parmi les contributions orphelines : contributions du périmètre, sous le rôle `author`."""
    return [
        decisions[contribution_id]
        for by_contribution in candidates.values()
        for contribution_id, contribution in by_contribution.items()
        if decisions[contribution_id].outcome != ContributionOutcome.MATCH
        and contribution.in_perimeter
        and ContributionRole.AUTHOR in contribution.roles
    ]


def resolve_contributions(
    conn: Connection, logger: ScopedOrPlainLogger, *, rebuild: bool = False
) -> dict[str, int]:
    """Rattache les contributions aux personnes et crée les personnes manquantes. Renvoie les compteurs par issue et par motif.

    Étapes, dans l'ordre :

    - avec `rebuild`, mise en file des contributions rattachées hors épinglage (`mark_all_for_resolution`) ;
    - application des épinglages ;
    - complétion des prénoms réduits (`complete_reduced_first_names`) ;
    - par lot de publications : décision des contributions sans personne et des contributions en file, retrait des personnes non désignées par la décision (`release_contributions`), écriture des rattachements ;
    - formes de nom tirées des contributions rattachées (`populate_person_name_forms`), puis rechargement de l'index ;
    - nouvelle décision des contributions du périmètre au nom inconnu, et création des personnes des noms encore inconnus (`create_persons`).
    """
    if rebuild:
        marked = mark_all_for_resolution(conn)
        logger.info("%s%s à redécider", BRANCH, quantity(marked, "contribution"))
    pinned = apply_pins(conn)
    completion = complete_reduced_first_names(conn, repo=PgPersonRepository(conn))
    logger.info(
        "%s%s d'après les contributions",
        BRANCH,
        quantity(completion.completed, "prénom complété", "prénoms complétés"),
    )
    # Le chargement est long : une ligne d'attente le signale.
    with waiting(f"{BRANCH}chargement des personnes", logger) as line:
        publication_ids = prepare_candidates(conn)
        index = load_index(conn, completion.conflicting)
        rejected = fetch_rejected_person_ids_by_publication(conn)
        total = conn.execute(text(f"SELECT count(*) FROM {_CANDIDATES_TABLE}")).scalar_one()
        line.conclude(f"{BRANCH}{quantity(total, 'contribution')} à examiner")
    decisions: dict[int, ContributionDecision] = {}
    unidentified: list[ContributionDecision] = []
    # Publications à décision de création : leurs contributions et les personnes rattachées hors des contributions à décider.
    to_create: Candidates = {}
    taken_to_create: dict[int, frozenset[int]] = {}
    released = written = 0
    changed: set[int] = set()
    with track_progress(total, BRANCH.rstrip(), logger, count_kept=True) as progress:
        for batch in candidate_batches(publication_ids):
            candidates = load_candidate_contributions(conn, batch)
            taken = taken_persons(conn, candidates)
            batch_decisions = settle_contributions(
                candidates,
                decide_with_tie_break(conn, candidates, index, rejected),
                taken,
                progress,
            )
            released += release_contributions(conn, batch_decisions)
            batch_written, batch_changed = write_decisions(conn, batch_decisions)
            written += batch_written
            changed |= batch_changed
            attribute_identifiers(conn, candidates, batch_decisions)
            unidentified += unidentified_orphans(candidates, batch_decisions)
            for publication_id, by_contribution in candidates.items():
                if any(
                    batch_decisions[contribution_id].outcome == ContributionOutcome.CREATE
                    for contribution_id in by_contribution
                ):
                    to_create[publication_id] = by_contribution
                    taken_to_create[publication_id] = taken.get(publication_id, frozenset())
            decisions |= batch_decisions
    identified = identified_by_mode(decisions, changed, pinned)
    _log_identified(logger, identified)

    # Les noms des contributions rattachées dans ce passage deviennent des formes de nom de leur personne avant la création.
    with waiting(f"{BRANCH}formes de nom des contributions rattachées", logger) as line:
        populate_person_name_forms(conn)
        index = load_index(conn, completion.conflicting)
        line.erase()

    open_section(logger, "Création de nouvelles personnes")
    undecidable = sum(1 for d in unidentified if d.outcome == ContributionOutcome.SKIP)
    creations = sum(1 for d in decisions.values() if d.outcome == ContributionOutcome.CREATE)
    logger.info(
        "%s%s d'auteur du périmètre %s",
        BRANCH,
        quantity(len(unidentified), "contribution"),
        inflect(len(unidentified), "non identifiée"),
    )
    logger.info("%s%s", BRANCH, quantity(undecidable, "indécidable"))
    with track_progress(creations, BRANCH.rstrip(), logger, count_kept=True) as progress:
        created = create_persons(
            conn, to_create, decisions, index, rejected, taken_to_create, progress
        )
    logger.info("%s%s %s", LAST_BRANCH, quantity(created, "personne"), inflect(created, "créée"))
    delete_processed(conn, Queue.CONTRIBUTION_RESOLUTION, _RESOLUTION_SNAPSHOT)
    counts: Counter[str] = Counter(
        f"{d.outcome}:{d.reason}" if d.reason is not None else str(d.outcome)
        for d in decisions.values()
    )
    return {
        "pinned": pinned,
        "first_names_completed": completion.completed,
        "groups": len(decisions),
        "written": written,
        "created": created,
        "released": released,
        **counts,
        **{f"{IDENTIFIED_KEY}:{mode}": count for mode, count in identified.items()},
    }

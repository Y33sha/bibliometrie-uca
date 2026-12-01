"""Branches adresse, liste d'adresses, `ror`, `hal_structure`, thèse et brevet de la vue `source_contribution_structures`, appartenance au périmètre à la date de publication et héritières."""

import itertools
import json

from sqlalchemy import text

from pipeline.ingestion.hal.structures import parse_hal_structure
from pipeline.transformation.structures.hal_structures import HalStructureStore
from pipeline.transformation.structures.idref_resolution import resolve_thesis_partners
from pipeline.transformation.structures.perimeter import refresh_perimeter_structures
from tests.integration.helpers.addresses import insert_address, insert_address_structure
from tests.integration.helpers.config import set_config
from tests.integration.helpers.sources import (
    insert_source_contribution,
    insert_source_contribution_address,
    insert_source_record,
)
from tests.integration.helpers.structures import (
    insert_filiation,
    insert_persons_perimeter,
    insert_structure,
    insert_structure_name_form,
    insert_tutelle,
)

_UNIV_ROR, _LAB_ROR = "01a8ajp46", "03vgfxd91"


def _hal(docid: int, *, parents=(), aliases=(), ror=None):
    structure = parse_hal_structure(
        {
            "docid": str(docid),
            "name_s": f"S{docid}",
            "type_s": "laboratory",
            "valid_s": "VALID",
            "parentDocid_i": [str(p) for p in parents],
            "aliasDocid_i": list(aliases),
            "ror_s": [f"https://ror.org/{ror}"] if ror else [],
        }
    )
    assert structure is not None
    return structure


def _perimeter(conn) -> tuple[int, int]:
    """Insère l'université et le laboratoire du périmètre, avec leur ROR ; référentiel HAL : équipe 3 → laboratoire 2 (alias 9) → université 1."""
    univ = insert_persons_perimeter(conn)
    lab = insert_structure(conn, "LAB")
    insert_tutelle(conn, univ, child_id=lab)
    for structure_id, ror in ((univ, _UNIV_ROR), (lab, _LAB_ROR)):
        conn.execute(
            text("UPDATE structures SET ror_id = :r WHERE id = :i"), {"r": ror, "i": structure_id}
        )
    set_config(conn, "perimeter_extraction", "uca")
    refresh_perimeter_structures(conn)
    HalStructureStore(conn).save(
        [
            _hal(1, ror=_UNIV_ROR),
            _hal(2, parents=[1], aliases=[9], ror=_LAB_ROR),
            _hal(3, parents=[2]),
        ],
        {9: 2},
    )
    HalStructureStore(conn).rebuild_relations()
    return univ, lab


def _source_contribution(
    conn, record: int, position: int, *, hal_structures=(), ror=None, address_id=None
) -> int:
    source_contribution = insert_source_contribution(conn, record, author_position=position)
    for hal_structure_id in hal_structures:
        conn.execute(
            text("INSERT INTO source_contribution_hal_structures VALUES (:s, :h)"),
            {"s": source_contribution, "h": hal_structure_id},
        )
    if ror:
        conn.execute(
            text(
                "INSERT INTO source_contribution_rors (source_contribution_id, ror_id, address_id) VALUES (:s, :r, :a)"
            ),
            {"s": source_contribution, "r": ror, "a": address_id},
        )
    return source_contribution


def _reached(conn) -> set[tuple[int, int, str]]:
    conn.execute(text("REFRESH MATERIALIZED VIEW source_contribution_structures"))
    return {
        (r.source_contribution_id, r.structure_id, r.evidence)
        for r in conn.execute(
            text(
                "SELECT source_contribution_id, structure_id, evidence::text FROM source_contribution_structures"
            )
        )
    }


def test_structure_hal_remonte_jusqu_a_la_premiere_correspondance(sa_sync_conn):
    _, lab = _perimeter(sa_sync_conn)
    # L'équipe 3, sans correspondance, remonte au laboratoire ; l'université, tutelle de l'équipe, est écartée.
    record = insert_source_record(sa_sync_conn)
    equipe = _source_contribution(sa_sync_conn, record, 0, hal_structures=[3, 1])
    # L'alias 9 se ramène au laboratoire 2.
    alias = _source_contribution(sa_sync_conn, record, 1, hal_structures=[9])

    assert _reached(sa_sync_conn) == {
        (equipe, lab, "hal_structure"),
        (alias, lab, "hal_structure"),
    }


def test_ror_sans_adresse_seulement(sa_sync_conn):
    univ, lab = _perimeter(sa_sync_conn)
    record = insert_source_record(sa_sync_conn)
    seul = _source_contribution(sa_sync_conn, record, 0, ror=_LAB_ROR)
    hors = _source_contribution(
        sa_sync_conn, record, 1, ror=_LAB_ROR, address_id=insert_address(sa_sync_conn, "Ailleurs")
    )
    # L'adresse, résolue vers l'université, fait autorité : le ROR du laboratoire est écarté.
    univ_address = insert_address(sa_sync_conn, "Université")
    insert_address_structure(sa_sync_conn, univ_address, structure_id=univ)
    dans = _source_contribution(sa_sync_conn, record, 2, ror=_LAB_ROR, address_id=univ_address)
    insert_source_contribution_address(sa_sync_conn, dans, address_id=univ_address)

    reached = _reached(sa_sync_conn)

    assert (seul, lab, "ror") in reached
    assert not any(source_contribution == hors for source_contribution, _, _ in reached)
    assert {(s, structure, e) for s, structure, e in reached if s == dans} == {
        (dans, univ, "address")
    }


def test_adresse_concatenee_indice_address_list(sa_sync_conn):
    """Une adresse concaténée résolue vers une structure du périmètre donne l'indice `address_list` à toutes les contributions sources de l'enregistrement source. Une adresse non examinée reste un indice `address`."""
    univ, _ = _perimeter(sa_sync_conn)
    record = insert_source_record(sa_sync_conn)
    reached_by = {}
    for position, flag in enumerate((True, False, None)):
        address_id = insert_address(sa_sync_conn, f"Université {position}")
        sa_sync_conn.execute(
            text("UPDATE addresses SET is_concatenated = :f WHERE id = :id"),
            {"f": flag, "id": address_id},
        )
        insert_address_structure(sa_sync_conn, address_id, structure_id=univ)
        source_contribution = _source_contribution(sa_sync_conn, record, position)
        insert_source_contribution_address(sa_sync_conn, source_contribution, address_id=address_id)
        reached_by[flag] = source_contribution

    assert _reached(sa_sync_conn) == {
        (reached_by[False], univ, "address"),
        (reached_by[None], univ, "address"),
        *(
            (source_contribution, univ, "address_list")
            for source_contribution in reached_by.values()
        ),
    }


def test_adresses_donnees_a_tous_les_auteurs(sa_sync_conn):
    """Dans un enregistrement source marqué `addresses_given_to_all_authors`, des adresses du périmètre minoritaires donnent l'indice `address_list` à toutes ses contributions sources, à la place de l'indice `address`. Majoritaires, elles restent des indices `address`."""
    univ, _ = _perimeter(sa_sync_conn)

    def marked_record(source_id: str, perimeter_addresses: int) -> list[int]:
        record = insert_source_record(sa_sync_conn, source_id=source_id)
        sa_sync_conn.execute(
            text("UPDATE source_records SET addresses_given_to_all_authors = true WHERE id = :id"),
            {"id": record},
        )
        addresses = [insert_address(sa_sync_conn, f"{source_id} adresse {n}") for n in range(4)]
        for address_id in addresses[:perimeter_addresses]:
            insert_address_structure(sa_sync_conn, address_id, structure_id=univ)
        source_contributions = []
        for position in range(4):
            source_contribution = _source_contribution(sa_sync_conn, record, position)
            for address_id in addresses:
                insert_source_contribution_address(
                    sa_sync_conn, source_contribution, address_id=address_id
                )
            source_contributions.append(source_contribution)
        return source_contributions

    minority = marked_record("h1", 1)
    majority = marked_record("h2", 3)

    reached = _reached(sa_sync_conn)

    assert {r for r in reached if r[0] in minority} == {(s, univ, "address_list") for s in minority}
    assert {r for r in reached if r[0] in majority} == {(s, univ, "address") for s in majority}


def test_ror_sans_adresse_ecarte_pour_une_contribution_source_a_adresse(sa_sync_conn):
    """Les structures d'une contribution source se déduisent de ses adresses, à défaut de ses ROR sans adresse."""
    _perimeter(sa_sync_conn)
    record = insert_source_record(sa_sync_conn)
    ailleurs = _source_contribution(sa_sync_conn, record, 0, ror=_LAB_ROR)
    insert_source_contribution_address(
        sa_sync_conn, ailleurs, address_id=insert_address(sa_sync_conn, "Ailleurs")
    )

    assert not any(s == ailleurs for s, _, _ in _reached(sa_sync_conn))


def test_structure_hal_rattachee_explicitement(sa_sync_conn):
    _, lab = _perimeter(sa_sync_conn)
    # Une fiche hors de la hiérarchie, sans ROR, rattachée au laboratoire par `structure_id`.
    HalStructureStore(sa_sync_conn).save([_hal(5)], {})
    sa_sync_conn.execute(
        text("UPDATE hal_structures SET structure_id = :lab WHERE hal_structure_id = 5"),
        {"lab": lab},
    )
    record = insert_source_record(sa_sync_conn)
    ancienne = _source_contribution(sa_sync_conn, record, 0, hal_structures=[5])

    assert _reached(sa_sync_conn) == {(ancienne, lab, "hal_structure")}


def test_structures_d_une_these(sa_sync_conn):
    """L'établissement de soutenance rattache toutes les contributions sources ; le laboratoire partenaire, reconnu par son PPN et son nom, le seul doctorant."""
    univ, lab = _perimeter(sa_sync_conn)
    sa_sync_conn.execute(
        text("UPDATE structures SET api_ids = CAST(:ids AS jsonb) WHERE id = :id"),
        {"ids": json.dumps({"theses": ["196200032"]}), "id": univ},
    )
    insert_structure_name_form(sa_sync_conn, lab, form_text="laboratoire de test")
    record = insert_source_record(sa_sync_conn, source="theses", source_id="2021CLFAC001")
    sa_sync_conn.execute(
        text(
            "UPDATE source_records SET source_extras = CAST(:source_extras AS jsonb) WHERE id = :id"
        ),
        {
            "source_extras": json.dumps(
                {
                    "etablissement_ppn": "196200032",
                    "partenaires": [{"nom": "Laboratoire de test", "ppn": "123456789"}],
                }
            ),
            "id": record,
        },
    )
    doctorant = insert_source_contribution(
        sa_sync_conn, record, source="theses", author_position=0, roles=["author"]
    )
    jury = insert_source_contribution(
        sa_sync_conn, record, source="theses", author_position=None, roles=["jury_member"]
    )

    resolve_thesis_partners(sa_sync_conn)

    assert _reached(sa_sync_conn) == {
        (doctorant, univ, "thesis_institution"),
        (jury, univ, "thesis_institution"),
        (doctorant, lab, "thesis_partner"),
    }


def test_deposant_d_un_brevet(sa_sync_conn):
    """Un déposant reconnu par la forme de comparaison de son nom rattache tous les inventeurs ; un déposant hors du périmètre, aucun."""
    univ, _ = _perimeter(sa_sync_conn)
    sa_sync_conn.execute(
        text("UPDATE structures SET api_ids = CAST(:ids AS jsonb) WHERE id = :id"),
        {"ids": json.dumps({"ops": ["univ clermont auvergne"]}), "id": univ},
    )

    def family(source_id: str, form: str) -> int:
        record = insert_source_record(sa_sync_conn, source="ops", source_id=source_id)
        sa_sync_conn.execute(
            text(
                "UPDATE source_records SET source_extras = CAST(:source_extras AS jsonb) WHERE id = :id"
            ),
            {"source_extras": json.dumps({"patent_applicant_forms": [form, "cnrs"]}), "id": record},
        )
        return record

    own = family("FR1", "univ clermont auvergne")
    partner = family("FR2", "univ grenoble alpes")
    inventors = [
        insert_source_contribution(
            sa_sync_conn, own, source="ops", author_position=p, roles=["inventor"]
        )
        for p in (1, 2)
    ]
    insert_source_contribution(
        sa_sync_conn, partner, source="ops", author_position=1, roles=["inventor"]
    )

    assert _reached(sa_sync_conn) == {(i, univ, "patent_applicant") for i in inventors}


_signed = itertools.count()


def _signed_by(conn, structure_id: int, year: int | None) -> int:
    """Insère une contribution source signée d'une adresse rattachée à `structure_id`, publiée en `year`, et renvoie son `id`."""
    n = next(_signed)
    record = insert_source_record(conn, source_id=f"dated-{n}", publication_year=year)
    source_contribution = insert_source_contribution(conn, record)
    address_id = insert_address(conn, f"Adresse datée {n}")
    insert_address_structure(conn, address_id, structure_id=structure_id)
    insert_source_contribution_address(conn, source_contribution, address_id=address_id)
    return source_contribution


def _set_dates(conn, table: str, row_id: int, start: str | None, end: str | None) -> None:
    conn.execute(
        text(f"UPDATE {table} SET start_date = :s, end_date = :e WHERE id = :id"),  # noqa: S608 — table choisie par le test
        {"s": start, "e": end, "id": row_id},
    )


def _merge(conn, origins: list[int], successor: int, effective: str) -> None:
    for origin in origins:
        insert_filiation(conn, origin, successor, "merger", effective)


def test_tutelle_datee(sa_sync_conn):
    """Une publication compte pour le périmètre si la tutelle couvre sa date de publication ; une publication sans date compte."""
    univ = insert_persons_perimeter(sa_sync_conn)
    lab = insert_structure(sa_sync_conn, "LAB_DATE")
    _set_dates(
        sa_sync_conn,
        "structure_relations",
        insert_tutelle(sa_sync_conn, univ, child_id=lab),
        "2027-01-01",
        None,
    )
    set_config(sa_sync_conn, "perimeter_extraction", "uca")
    refresh_perimeter_structures(sa_sync_conn)
    _signed_by(sa_sync_conn, lab, 2020)
    after = _signed_by(sa_sync_conn, lab, 2027)
    undated = _signed_by(sa_sync_conn, lab, None)

    assert _reached(sa_sync_conn) == {(after, lab, "address"), (undated, lab, "address")}


def test_heritiere_d_une_fusion(sa_sync_conn):
    """Une publication postérieure à la fusion, signée d'un ancien laboratoire, va à l'unité issue de la fusion ; une publication antérieure reste à l'ancien laboratoire."""
    univ = insert_persons_perimeter(sa_sync_conn)
    old_a = insert_structure(sa_sync_conn, "OLD_A")
    old_b = insert_structure(sa_sync_conn, "OLD_B")
    merged = insert_structure(sa_sync_conn, "MERGED")
    for structure in (old_a, old_b, merged):
        insert_tutelle(sa_sync_conn, univ, child_id=structure)
    for structure in (old_a, old_b):
        _set_dates(sa_sync_conn, "structures", structure, None, "2026-12-31")
    _set_dates(sa_sync_conn, "structures", merged, "2027-01-01", None)
    _merge(sa_sync_conn, [old_a, old_b], merged, "2027-01-01")
    set_config(sa_sync_conn, "perimeter_extraction", "uca")
    refresh_perimeter_structures(sa_sync_conn)
    before = _signed_by(sa_sync_conn, old_a, 2022)
    after_a = _signed_by(sa_sync_conn, old_a, 2028)
    after_b = _signed_by(sa_sync_conn, old_b, 2028)

    assert _reached(sa_sync_conn) == {
        (before, old_a, "address"),
        (after_a, merged, "address"),
        (after_b, merged, "address"),
    }


def test_date_ramenee_dans_la_validite_de_la_structure(sa_sync_conn):
    """Une publication antérieure à l'ouverture d'une structure, ou postérieure à la fermeture d'une structure sans héritière, compte selon le périmètre à l'ouverture ou à la fermeture."""
    univ = insert_persons_perimeter(sa_sync_conn)
    opened = insert_structure(sa_sync_conn, "OPENED")
    closed = insert_structure(sa_sync_conn, "CLOSED")
    insert_tutelle(sa_sync_conn, univ, child_id=opened)
    insert_tutelle(sa_sync_conn, univ, child_id=closed)
    _set_dates(sa_sync_conn, "structures", opened, "2027-01-01", None)
    _set_dates(sa_sync_conn, "structures", closed, None, "2020-12-31")
    set_config(sa_sync_conn, "perimeter_extraction", "uca")
    refresh_perimeter_structures(sa_sync_conn)
    early = _signed_by(sa_sync_conn, opened, 2026)
    late = _signed_by(sa_sync_conn, closed, 2023)

    assert _reached(sa_sync_conn) == {(early, opened, "address"), (late, closed, "address")}

"""Périodes de présence lues à travers les filiations : une période s'arrête à la fermeture de sa structure, sa suite désigne les héritières."""

import datetime

from infrastructure.read_models.persons.laboratories import laboratories_of, person_periods
from infrastructure.read_models.persons.models import PersonFilters, PersonLaboratoryOut
from infrastructure.read_models.persons.queries import PersonsQueries
from tests.integration.helpers.persons import insert_hr_period, insert_person
from tests.integration.helpers.structures import (
    insert_filiation,
    insert_relation,
    insert_structure,
)

D = datetime.date


def _segments(conn, person_id):
    return [
        (p.structure_id, p.start_date, p.end_date, p.current)
        for p in person_periods(conn, [person_id])[person_id]
    ]


def _listed(conn, lab_id):
    page = PersonsQueries(conn).list_persons(
        filters=PersonFilters(laboratories=[lab_id]), page=1, per_page=200, sort="name_asc"
    )
    return {p.id for p in page.persons}


def test_periode_suivie_dans_l_unite_issue_de_la_fusion(sa_sync_conn):
    conn = sa_sync_conn
    old = insert_structure(conn, "HR-OLD", end_date="2020-12-31")
    merged = insert_structure(conn, "HR-MERGED", start_date="2021-01-01")
    insert_filiation(conn, old, merged, "merger", "2021-01-01")
    member = insert_person(conn, "Membre")
    insert_hr_period(conn, member, unit_label="OLD", structure_id=old, start_date=D(2015, 1, 1))
    departed = insert_person(conn, "Parti")
    insert_hr_period(
        conn,
        departed,
        unit_label="OLD",
        structure_id=old,
        start_date=D(2015, 1, 1),
        end_date=D(2019, 6, 30),
    )

    assert _segments(conn, member) == [
        (merged, D(2021, 1, 1), None, True),
        (old, D(2015, 1, 1), D(2020, 12, 31), False),
    ]
    assert _segments(conn, departed) == [(old, D(2015, 1, 1), D(2019, 6, 30), False)]
    assert member in _listed(conn, merged)
    assert member not in _listed(conn, old)
    assert laboratories_of(person_periods(conn, [member])[member]) == [
        PersonLaboratoryOut(id=merged, label="HR-MERGED", current=True)
    ]


def test_periode_suivie_d_heritiere_en_heritiere(sa_sync_conn):
    conn = sa_sync_conn
    first = insert_structure(conn, "HR-A", end_date="2017-12-31")
    second = insert_structure(conn, "HR-B", start_date="2018-01-01", end_date="2020-12-31")
    last = insert_structure(conn, "HR-C", start_date="2021-01-01")
    insert_filiation(conn, first, second, "succession", "2018-01-01")
    insert_filiation(conn, second, last, "merger", "2021-01-01")
    member = insert_person(conn, "Membre")
    insert_hr_period(conn, member, unit_label="A", structure_id=first, start_date=D(2010, 1, 1))

    assert _segments(conn, member) == [
        (last, D(2021, 1, 1), None, True),
        (second, D(2018, 1, 1), D(2020, 12, 31), False),
        (first, D(2010, 1, 1), D(2017, 12, 31), False),
    ]


def test_periode_bornee_par_la_fermeture_sans_heritiere(sa_sync_conn):
    conn = sa_sync_conn
    closed = insert_structure(conn, "HR-CLOSED", end_date="2020-12-31")
    member = insert_person(conn, "Membre")
    insert_hr_period(
        conn, member, unit_label="CLOSED", structure_id=closed, start_date=D(2015, 1, 1)
    )

    assert _segments(conn, member) == [(closed, D(2015, 1, 1), D(2020, 12, 31), False)]
    assert member not in _listed(conn, closed)


def test_periode_d_un_laboratoire_devenu_equipe_lue_dans_la_structure_qui_l_integre(sa_sync_conn):
    conn = sa_sync_conn
    lab = insert_structure(conn, "HR-LAB", end_date="2020-12-31")
    team = insert_structure(conn, "HR-TEAM", structure_type="equipe", start_date="2021-01-01")
    host = insert_structure(conn, "HR-HOST")
    insert_filiation(conn, lab, team, "succession", "2021-01-01")
    insert_relation(conn, host, child_id=team, relation_type="integrated", start_date="2021-01-01")
    member = insert_person(conn, "Membre")
    insert_hr_period(conn, member, unit_label="LAB", structure_id=lab, start_date=D(2015, 1, 1))

    assert _segments(conn, member) == [
        (host, D(2021, 1, 1), None, True),
        (lab, D(2015, 1, 1), D(2020, 12, 31), False),
    ]
    assert member in _listed(conn, host)
    assert member not in _listed(conn, team)

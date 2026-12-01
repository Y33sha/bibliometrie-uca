"""Semis des revues, de leurs ISSN, des éditeurs et des monographies, sur la connexion SQLAlchemy (`sa_sync_conn`)."""

from collections.abc import Iterable
from types import SimpleNamespace
from typing import Any

from sqlalchemy import Connection, text

from tests.integration.helpers.rows import insert_row


def insert_publisher(
    conn: Connection,
    name: str = "X",
    *,
    name_normalized: str | None = None,
    openalex_id: str | None = None,
    publisher_type: str | None = None,
) -> int:
    """Insère un éditeur et renvoie son `id`. Le nom normalisé vaut par défaut le nom en minuscules."""
    return insert_row(
        conn,
        "publishers",
        {
            "name": name,
            "name_normalized": name_normalized if name_normalized is not None else name.lower(),
            "openalex_id": openalex_id,
            "publisher_type": publisher_type,
        },
        {"publisher_type": "publisher_type"},
    )


def insert_serial(
    conn: Connection,
    title: str = "X",
    *,
    title_normalized: str | None = None,
    publisher_id: int | None = None,
    openalex_id: str | None = None,
    serial_type: str | None = None,
    is_in_doaj: bool = False,
    oa_model: str | None = None,
    openalex_is_oa: bool | None = None,
    openalex_oa_flip_year: int | None = None,
    openalex_type: str | None = None,
    openalex_checked_at: object = None,
    doaj_imported_at: object = None,
) -> int:
    """Insère une revue et renvoie son `id`. Le titre normalisé vaut par défaut le titre en minuscules. Une colonne facultative laissée à `None` prend la valeur par défaut du schéma. `is_in_doaj` ajoute la revue à la liste `doaj`."""
    serial_id = insert_row(
        conn,
        "serials",
        {
            "title": title,
            "title_normalized": title_normalized if title_normalized is not None else title.lower(),
            "publisher_id": publisher_id,
            "openalex_id": openalex_id,
            "serial_type": serial_type,
            "oa_model": oa_model,
            "openalex_is_oa": openalex_is_oa,
            "openalex_oa_flip_year": openalex_oa_flip_year,
            "openalex_type": openalex_type,
            "openalex_checked_at": openalex_checked_at,
            "doaj_imported_at": doaj_imported_at,
        },
        {"serial_type": "serial_type", "oa_model": "oa_model"},
    )
    if is_in_doaj:
        add_to_serial_list(conn, serial_id, "doaj")
    return serial_id


def add_to_serial_list(conn: Connection, serial_id: int, list_code: str) -> None:
    """Ajoute la revue `serial_id` à la liste `list_code`."""
    conn.execute(
        text("INSERT INTO serial_list_entries (serial_id, list_code) VALUES (:s, :c)"),
        {"s": serial_id, "c": list_code},
    )


def insert_serial_issn(
    conn: Connection,
    serial_id: int | None,
    *,
    issn: str,
    support: str | None = None,
    issnl: str | None = None,
    status: str | None = None,
    sudoc_checked: bool = False,
    sudoc_title: str | None = None,
) -> int:
    """Insère un ISSN de la revue `serial_id` et renvoie son `id`. `sudoc_checked` date la vérification Sudoc de l'instant de la transaction."""
    checked_at = conn.execute(text("SELECT now()")).scalar_one() if sudoc_checked else None
    return insert_row(
        conn,
        "serial_issns",
        {
            "issn": issn,
            "serial_id": serial_id,
            "support": support,
            "issnl": issnl,
            "status": status,
            "sudoc_title": sudoc_title,
            "sudoc_checked_at": checked_at,
        },
        {"support": "issn_support", "status": "issn_status"},
    )


def insert_serial_with_issns(
    conn: Connection,
    title: str = "X",
    *,
    issn: str | None = None,
    eissn: str | None = None,
    issnl: str | None = None,
    rejected: Iterable[str] = (),
    rejected_status: str = "unverified",
    sudoc_checked: bool = False,
    **columns: Any,
) -> int:
    """Insère une revue avec ses ISSN et renvoie son `id`.

    `issn` est papier, `eissn` électronique, `issnl` est l'ISSN-L de chacun ; un `issnl` distinct des deux autres forme son propre ISSN. Chaque valeur de `rejected` forme un ISSN de statut `rejected_status`. `sudoc_checked` s'applique à tous les ISSN. Les autres mots-clés vont à `insert_serial`.
    """
    serial_id = insert_serial(conn, title, **columns)
    rows = []
    if issn:
        rows.append({"issn": issn, "support": "print", "issnl": issnl})
    if eissn and eissn != issn:
        rows.append({"issn": eissn, "support": "electronic", "issnl": issnl})
    if issnl and issnl not in (issn, eissn):
        rows.append({"issn": issnl, "issnl": issnl})
    rows += [{"issn": value, "status": rejected_status} for value in rejected]
    for row in rows:
        insert_serial_issn(conn, serial_id, sudoc_checked=sudoc_checked, **row)
    return serial_id


def insert_monograph(
    conn: Connection,
    title: str = "X",
    *,
    title_normalized: str | None = None,
    proceedings: bool | None = None,
    publisher_id: int | None = None,
    serial_id: int | None = None,
    isbn: str | None = None,
) -> int:
    """Insère une monographie et renvoie son `id`. Le titre normalisé vaut par défaut le titre en minuscules."""
    return insert_row(
        conn,
        "monographs",
        {
            "title": title,
            "title_normalized": title_normalized if title_normalized is not None else title.lower(),
            "proceedings": proceedings,
            "publisher_id": publisher_id,
            "serial_id": serial_id,
            "isbn": isbn,
        },
    )


def insert_doi_prefix(
    conn: Connection,
    prefix: str,
    *,
    ra: str,
    publisher_id: int | None = None,
    crossref_member_id: int | None = None,
    checked: bool = False,
) -> None:
    """Insère le préfixe DOI `prefix` de l'agence `ra`. `checked` date la réponse de cette agence de l'instant de la transaction."""
    checked_at = conn.execute(text("SELECT now()")).scalar_one() if checked else None
    insert_row(
        conn,
        "doi_prefixes",
        {
            "prefix": prefix,
            "ra": ra,
            "publisher_id": publisher_id,
            "crossref_member_id": crossref_member_id,
            "crossref_checked_at": checked_at if ra == "Crossref" else None,
            "datacite_checked_at": checked_at if ra == "DataCite" else None,
        },
        returning=False,
    )


def insert_serial_doi_namespace(
    conn: Connection, namespace: str, *, serial_id: int, dois: int, share: float
) -> None:
    """Insère l'espace de noms DOI `namespace` appris pour la revue `serial_id`."""
    insert_row(
        conn,
        "serial_doi_namespaces",
        {"namespace": namespace, "serial_id": serial_id, "dois": dois, "share": share},
        returning=False,
    )


def mark_checked_in_sudoc(conn, serial_id: int) -> None:
    conn.execute(
        text("UPDATE serial_issns SET sudoc_checked_at = now() WHERE serial_id = :id"),
        {"id": serial_id},
    )


def issn_columns(conn, serial_id: int) -> SimpleNamespace:
    """Renvoie les premiers ISSN papier et électronique actifs, ISSN-L, autres valeurs, et date de vérification si tous les ISSN sont vérifiés."""
    rows = conn.execute(
        text(
            "SELECT issn, support::text AS support, issn = issnl AS linking, status::text AS status, "
            "sudoc_checked_at FROM serial_issns WHERE serial_id = :id ORDER BY id"
        ),
        {"id": serial_id},
    ).all()

    def first(support):
        return next((r.issn for r in rows if r.status == "active" and r.support == support), None)

    issn, eissn = first("print"), first("electronic")
    issnl = next((r.issn for r in rows if r.linking), None)
    checked = [r.sudoc_checked_at for r in rows]
    return SimpleNamespace(
        issn=issn,
        eissn=eissn,
        issnl=issnl,
        rejected_issns=sorted(r.issn for r in rows if r.issn not in (issn, eissn, issnl)),
        sudoc_checked_at=min(checked) if checked and all(checked) else None,
    )

"""Configuration pytest des tests d'intégration.

Avant la session, recrée la base `bibliometrie_test` par `alembic upgrade head` et y crée les rôles de connexion. Les fixtures fournissent des connexions dont la transaction est annulée à la fin de chaque test, après la vérification des contraintes différées.

Tout passe par psycopg, sans commande shell (dropdb, createdb, psql) : la configuration fonctionne en local comme dans Docker.
"""

import pathlib
from collections.abc import Generator
from contextlib import contextmanager

import psycopg
import pytest
from alembic.config import Config
from psycopg.rows import dict_row
from sqlalchemy import Connection, create_engine

from alembic import command
from tests.integration.helpers.db import (
    DB_HOST,
    DB_NAME,
    DB_OWNER_PASSWORD,
    DB_OWNER_USER,
    DB_PORT,
    database_url,
)

PROJECT_ROOT = pathlib.Path(__file__).parent.parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"


def _admin_connect_args() -> dict:
    """Renvoie les paramètres de connexion à la base `postgres`, pour créer et supprimer des bases."""
    args = {"dbname": "postgres", "user": DB_OWNER_USER, "host": DB_HOST, "port": DB_PORT}
    if DB_OWNER_PASSWORD:
        args["password"] = DB_OWNER_PASSWORD
    return args


def _db_connect_args() -> dict:
    """Renvoie les paramètres de connexion à la base de test sous le rôle du pipeline.

    Les fixtures qui posent et lisent des données passent par ce rôle, comme le pipeline en production : une écriture hors de ses droits échoue dans les tests, avant le déploiement. La création de la base et les migrations passent par le propriétaire du schéma.
    """
    from infrastructure.settings import settings

    args = {
        "dbname": DB_NAME,
        "user": settings.db_pipeline_user,
        "host": DB_HOST,
        "port": DB_PORT,
    }
    mot_de_passe = settings.db_pipeline_password.get_secret_value()
    if mot_de_passe:
        args["password"] = mot_de_passe
    return args


def _create_test_db():
    """Recrée la base de test et applique les migrations Alembic."""
    conn = psycopg.connect(**_admin_connect_args())
    conn.autocommit = True
    cur = conn.cursor()

    # Ferme les connexions ouvertes sur la base, puis la recrée.
    cur.execute(f"""
        SELECT pg_terminate_backend(pid)
        FROM pg_stat_activity
        WHERE datname = '{DB_NAME}' AND pid <> pg_backend_pid()
    """)
    cur.execute(f"DROP DATABASE IF EXISTS {DB_NAME}")
    cur.execute(f"CREATE DATABASE {DB_NAME}")
    cur.close()
    conn.close()

    # Alembic fait foi pour le schéma ; `schema.sql` est un snapshot descriptif, régénéré par `python -m interfaces.cli.dev.dump_schema`.
    command.upgrade(_alembic_config(), "head")
    _apply_role_grants()


def _apply_role_grants() -> None:
    """Crée les rôles de connexion sur la base de test et leur accorde les droits de `grants.sql`.

    Les tests se connectent sous ces rôles, comme les processus en production : les tests d'API sous celui de l'API, ceux du pipeline sous le sien. Une écriture hors des droits accordés lève une erreur de permission dans les tests, avant le déploiement.
    """
    from psycopg import sql

    from infrastructure.db.grants import grant_statements
    from infrastructure.settings import settings

    ordres = grant_statements()
    roles = [
        ("app", settings.db_app_user, settings.db_app_password),
        ("pipeline", settings.db_pipeline_user, settings.db_pipeline_password),
    ]
    for identite, nom, _ in roles:
        if not nom:
            variable = f"DB_{identite.upper()}_USER"
            raise RuntimeError(
                f"{variable} est requis : les tests se connectent sous les rôles de "
                f"production, et celui du {identite} n'est pas renseigné. Le poser dans "
                "l'environnement (cf. `.env.example`) ou dans le job d'intégration."
            )
    args = _admin_connect_args()
    args["dbname"] = DB_NAME
    conn = psycopg.connect(**args)
    conn.autocommit = True
    with conn.cursor() as cur:
        for _, nom, mot_de_passe in roles:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (nom,))
            if cur.fetchone() is None:
                # `CREATE ROLE` est une instruction utilitaire, sans paramètres côté PostgreSQL : la valeur est donc composée et échappée.
                cur.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(nom), sql.Literal(mot_de_passe.get_secret_value())
                    )
                )
        for ordre in ordres:
            cur.execute(ordre)
    conn.close()


def _alembic_config() -> Config:
    """Renvoie la configuration Alembic pointée sur la base de test.

    L'URL passe par `set_main_option`, qui la range dans un `configparser` où `%` ouvre une interpolation. Le rendu d'une URL encode en `%XX` les caractères non alphanumériques d'un mot de passe : doubler `%` le rend littéral.

    `configure_logger` à faux empêche `env.py` d'appeler `fileConfig`, pour tout usage d'Alembic dans une session de test. `fileConfig` désactive les loggers déjà créés et absents d'`alembic.ini`, donc ceux de l'application : un test qui observe le journal le trouverait vide.
    """
    cfg = Config(str(ALEMBIC_INI))
    url = database_url(identity="owner").render_as_string(hide_password=False)
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    return cfg


def pytest_configure(config):
    """Crée la base de test avant la collecte, donc avant l'import des modules de test."""
    _create_test_db()


def _check_deferred_constraints(conn: psycopg.Connection) -> None:
    """Vérifie les contraintes différées, comme le ferait un commit. Une transaction en erreur est laissée telle quelle : le test a déjà échoué."""
    if conn.info.transaction_status is psycopg.pq.TransactionStatus.INTRANS:
        conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


@contextmanager
def _rolled_back_connection(identity: str) -> Generator[Connection]:
    """Ouvre une connexion SQLAlchemy sous le rôle `identity`, dans une transaction. À la sortie, vérifie les contraintes différées, puis annule la transaction."""
    engine = create_engine(database_url(identity=identity))
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            yield conn
            _check_deferred_constraints(conn.connection.dbapi_connection)
        finally:
            trans.rollback()
    engine.dispose()


@pytest.fixture
def db():
    """Fournit un curseur psycopg sur la base de test, sous le rôle du pipeline ; la transaction est annulée à la fin du test, après la vérification des contraintes différées."""
    conn = psycopg.connect(**_db_connect_args(), row_factory=dict_row)
    conn.autocommit = False
    cur = conn.cursor()
    try:
        yield cur
        _check_deferred_constraints(conn)
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    """Renvoie la configuration Alembic pointée sur la base de test, montée à `head` par `pytest_configure`."""
    return _alembic_config()


@pytest.fixture
def sa_sync_conn_owner():
    """Fournit une connexion SQLAlchemy sous le propriétaire du schéma ; la transaction est annulée à la fin du test.

    Sert aux rares tests qui, dans une même transaction, posent des données créées par un processus et exercent une opération conduite par un autre. Les droits se vérifient dans les tests connectés sous le rôle de l'opération.
    """
    with _rolled_back_connection("owner") as conn:
        yield conn


@pytest.fixture
def sa_sync_conn_app():
    """Fournit une connexion SQLAlchemy sous le rôle de l'API ; la transaction est annulée à la fin du test.

    Sert aux tests d'une opération réservée à l'API, comme l'écriture de la trace d'audit.
    """
    with _rolled_back_connection("app") as conn:
        yield conn


@pytest.fixture
def sa_engine_app():
    """Fournit un engine SQLAlchemy sous le rôle de l'API, avec les garde-fous de production.

    Sert aux tests d'une dépendance qui ouvre elle-même sa connexion, comme `db_conn`.
    """
    from infrastructure.db.engine import install_engine_guards

    engine = create_engine(database_url(identity="app"))
    install_engine_guards(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def sa_engine_pipeline():
    """Fournit l'engine du pipeline sur la base de test, installé comme engine global le temps du test.

    Sert aux tests qui exercent un composant ouvrant lui-même sa connexion par `get_sync_engine`.
    """
    from infrastructure.db.engine import set_sync_engine

    engine = create_engine(database_url())
    set_sync_engine(engine)
    yield engine
    set_sync_engine(None)
    engine.dispose()


@pytest.fixture
def sa_sync_conn():
    """Fournit une connexion SQLAlchemy sous le rôle du pipeline ; la transaction est annulée à la fin du test."""
    with _rolled_back_connection("pipeline") as conn:
        yield conn

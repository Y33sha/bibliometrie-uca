"""Modèle SQLAlchemy des tables PostgreSQL : tables, colonnes, contraintes uniques, CHECK et commentaires.

Il sert à composer les requêtes de SQLAlchemy Core (`select(config.c.key)…`), et de référence à `alembic revision --autogenerate`.

Les migrations Alembic (`alembic/versions/`, écrites à la main) font foi sur le schéma. `infrastructure/db/schema.sql` est un instantané du schéma, régénéré par `python -m interfaces.cli.dev.dump_schema`. Ce fichier suit la base à la main. `tests/integration/infrastructure/db/test_sqlalchemy_smoke.py` contrôle l'accord par `alembic check`, sur une base construite par les migrations.

Le modèle couvre les tables et leurs colonnes. Index, clés étrangères et vues matérialisées (`contribution_structures`, `publication_author_alignment`, `publication_rors`, `publication_structures`, `source_contribution_structures`, `subject_cooccurrences`, `subject_labels`) relèvent des seules migrations : le filtre `include_object` d'`alembic/env.py` les écarte de la comparaison. Le code lit les vues matérialisées en SQL par leur nom, et les rafraîchit (`REFRESH`).
"""

from datetime import date

from sqlalchemy import (
    CHAR,
    REAL,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    Date,
    DateTime,
    Float,
    Identity,
    Integer,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, DATERANGE, ENUM as PgEnum

from domain.addresses.address_origin import AddressOrigin
from domain.addresses.country_detection import CountryDetectionMethod
from domain.config import (
    CAP_BOUNDS,
    CAP_KEYS,
    DELAY_BOUNDS,
    DELAY_BY_SOURCE_KEYS,
    DELAY_KEYS,
    ConfigKey,
    integer_bounds,
)
from domain.contributions.author_grouping import GroupingMethod
from domain.contributions.author_positions import AuthorPosition
from domain.countries import NO_COUNTRY_CODE, PlaceNameKind
from domain.documents.dates import DatePrecision
from domain.documents.doc_types import DocType
from domain.documents.licenses import License
from domain.merge import MergedEntity
from domain.persons.contribution_matching import ContributionMatchReason
from domain.persons.identifiers import AttributionStatus
from domain.persons.person import PersonExclusion
from domain.persons.suspect_attributions import SuspectReason
from domain.platforms.platform import PlatformType
from domain.publications.oa_status import OaStatus
from domain.publications.relations import RelationType
from domain.publishers.publisher import PublisherType
from domain.serials.issn_facts import IssnLinkType
from domain.serials.issns import IssnStatus, IssnSupport
from domain.serials.serial import OaModel, SerialType
from domain.source_records.identifiers import (
    SOURCE_IDENTIFIER_ROLE_DEFINITIONS,
    SourceIdentifierRole,
    SourceIdentifierType,
)
from domain.sources.lookups import LOOKUP_ID_TYPES
from domain.sources.registry import Source
from domain.sources.staging import StagingEntryMode
from domain.structures.filiations import FiliationType
from domain.structures.hal_structures import HalStructureStatus
from domain.structures.perimeter_evidence import PerimeterEvidence
from domain.structures.relations import StructureRelationType
from domain.structures.ror import RorStatus, RorType
from domain.structures.structure import StructureType
from domain.subjects.subject import SubjectVocabulary
from infrastructure.db.jsonb import Jsonb

metadata = MetaData()


audit_log = Table(
    "audit_log",
    metadata,
    Column(
        "id",
        BigInteger,
        primary_key=True,
    ),
    Column(
        "event_type",
        Text,
        nullable=False,
        comment=(
            "Type d'événement, notation pointée : person.merged, "
            "publication.excluded, structure.deleted, etc."
        ),
    ),
    Column(
        "entity_type",
        Text,
        nullable=False,
        comment=(
            "Type de l'entité affectée : address, config, perimeter, person, publication, publisher, serial, structure."
        ),
    ),
    Column(
        "entity_id",
        Integer,
        comment=(
            "ID de l'entité affectée, NULL si l'entité a été supprimée et "
            "n'a pas d'équivalent survivant."
        ),
    ),
    Column(
        "payload",
        Jsonb,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        comment=(
            "Données utiles pour l'audit : source_id d'une fusion, champs modifiés, raison, etc."
        ),
    ),
    Column(
        "user_id",
        Text,
        comment=(
            "Utilisateur admin authentifié ayant déclenché l'opération "
            "(middleware auth). NULL théoriquement impossible quand l'entrée "
            "est écrite."
        ),
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    comment=(
        "Trace des opérations destructives/décisionnelles déclenchées via "
        "l'admin HTTP. Les opérations du pipeline ne sont pas auditées."
    ),
    schema="ops",
)


_YEAR_BOUNDS = integer_bounds(ConfigKey.PIPELINE_START_YEAR_FULL)
_HUE_BOUNDS = integer_bounds(ConfigKey.BRAND_HUE)

config = Table(
    "config",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Jsonb, nullable=False),
    Column("description", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    # `value` est jsonb : la forme attendue dépend de la clé. Le domaine énumère les clés.
    CheckConstraint(
        f"key NOT IN ({', '.join(repr(key) for key in sorted(CAP_KEYS))}) "
        f"OR (jsonb_typeof(value) = 'number' AND (value)::numeric >= {CAP_BOUNDS[0]} "
        "AND (value)::numeric = trunc((value)::numeric))",
        name="config_cap_is_non_negative_integer",
    ),
    CheckConstraint(
        f"key <> '{ConfigKey.PIPELINE_START_YEAR_FULL}' OR jsonb_typeof(value) = 'null' "
        f"OR (jsonb_typeof(value) = 'number' "
        f"AND (value)::numeric BETWEEN {_YEAR_BOUNDS[0]} AND {_YEAR_BOUNDS[1]} "
        "AND (value)::numeric = trunc((value)::numeric))",
        name="config_year_is_in_range",
    ),
    CheckConstraint(
        f"key NOT IN ({', '.join(repr(key) for key in sorted(DELAY_KEYS))}) "
        f"OR (jsonb_typeof(value) = 'number' AND (value)::numeric >= {DELAY_BOUNDS[0]} "
        "AND (value)::numeric = trunc((value)::numeric))",
        name="config_delay_is_positive_integer",
    ),
    # Le domaine contrôle les sources et les bornes de chaque délai.
    CheckConstraint(
        f"key NOT IN ({', '.join(repr(key) for key in sorted(DELAY_BY_SOURCE_KEYS))}) "
        "OR jsonb_typeof(value) = 'object'",
        name="config_delay_by_source_is_object",
    ),
    CheckConstraint(
        f"key <> '{ConfigKey.SITE_TITLE}' OR jsonb_typeof(value) = 'string'",
        name="config_site_title_is_text",
    ),
    CheckConstraint(
        f"key <> '{ConfigKey.BRAND_HUE}' OR (jsonb_typeof(value) = 'number' "
        f"AND (value)::numeric BETWEEN {_HUE_BOUNDS[0]} AND {_HUE_BOUNDS[1]} "
        "AND (value)::numeric = trunc((value)::numeric))",
        name="config_brand_hue_is_angle",
    ),
    CheckConstraint(
        f"key <> '{ConfigKey.INSTITUTION_COUNTRY}' OR (jsonb_typeof(value) = 'string' "
        "AND value #>> '{}' ~ '^[a-z]{2}$' "
        f"AND value #>> '{{}}' <> '{NO_COUNTRY_CODE}')",
        name="config_institution_country_is_code",
    ),
    comment="Réglages du pipeline : périmètres en service, années moissonnées…",
    schema="ops",
)


users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True),
    Column(
        "login",
        Text,
        nullable=False,
        comment=(
            "Identifiant de connexion : identifiant CAS, ou ADMIN_USER pour la connexion "
            "par mot de passe."
        ),
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    UniqueConstraint("login", name="users_login_key"),
    comment="Utilisateurs autorisés à ouvrir une session.",
    schema="ops",
)


roles = Table(
    "roles",
    metadata,
    Column("code", Text, primary_key=True),
    Column("label", Text, nullable=False),
    comment="Rôles que le code connaît (domain.users.Role).",
    schema="ops",
)


user_roles = Table(
    "user_roles",
    metadata,
    Column("user_id", Integer, nullable=False),
    Column("role_code", Text, nullable=False),
    PrimaryKeyConstraint("user_id", "role_code", name="user_roles_pkey"),
    comment="Rôles attribués à chaque utilisateur.",
    schema="ops",
)


merge_redirects = Table(
    "merge_redirects",
    metadata,
    Column(
        "entity",
        PgEnum(*MergedEntity, name="merged_entity", create_type=False),
        primary_key=True,
    ),
    Column("absorbed_id", Integer, primary_key=True),
    Column("kept_id", Integer, nullable=False),
    Column("merged_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    comment=(
        "Identifiant d'une entité absorbée par une fusion, et identifiant de l'entité conservée. "
        "Une redirection en chaîne mène directement à la dernière entité conservée."
    ),
)


perimeters = Table(
    "perimeters",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("code", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "root_structure_ids",
        ARRAY(Integer),
        nullable=False,
        server_default=text("'{}'::integer[]"),
        comment="Structures racines du périmètre.",
    ),
    UniqueConstraint("code", name="perimeters_code_key"),
    comment="Ensemble de structures, désigné par ses racines.",
    schema="structures",
)


# Structures de chaque périmètre : ses racines et leurs descendantes par les relations qui étendent un périmètre, une ligne par intervalle de validité, recalculées par `refresh_perimeter_structures`.
perimeter_structures = Table(
    "perimeter_structures",
    metadata,
    Column("perimeter_id", Integer, nullable=False),
    Column("structure_id", Integer, nullable=False),
    Column(
        "validity",
        DATERANGE,
        nullable=False,
        server_default=text("'(,)'::daterange"),
        comment=(
            "Intervalle de validité de la structure dans le périmètre : intersection des "
            "validités des structures et des relations du chemin depuis une racine."
        ),
    ),
    PrimaryKeyConstraint(
        "perimeter_id",
        "structure_id",
        "validity",
        name="perimeter_structures_pkey",
    ),
    schema="structures",
)


# Les enums PostgreSQL déclarent leur type côté SQLAlchemy : un paramètre lié prend le type de l'enum (un paramètre VARCHAR échoue), et la lecture reconnaît la valeur.
# Le domaine déclare le vocabulaire ; `create_type=False` laisse les migrations créer le type. `TestPgEnumsMatchDb` vérifie l'accord des trois.
structure_type_enum = PgEnum(*StructureType, name="structure_type", create_type=False)
structure_relation_type_enum = PgEnum(
    *StructureRelationType, name="structure_relation_type", create_type=False
)
structure_filiation_type_enum = PgEnum(
    *FiliationType, name="structure_filiation_type", create_type=False
)

publisher_type_enum = PgEnum(*PublisherType, name="publisher_type", create_type=False)

person_exclusion_enum = PgEnum(*PersonExclusion, name="person_exclusion", create_type=False)

serial_type_enum = PgEnum(*SerialType, name="serial_type", create_type=False)

oa_model_enum = PgEnum(*OaModel, name="oa_model", create_type=False)
issn_support_enum = PgEnum(*IssnSupport, name="issn_support", create_type=False)
issn_status_enum = PgEnum(*IssnStatus, name="issn_status", create_type=False)
issn_link_type_enum = PgEnum(*IssnLinkType, name="issn_link_type", create_type=False)


structures = Table(
    "structures",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("code", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("acronym", Text),
    Column("structure_type", structure_type_enum, nullable=False),
    Column("ror_id", Text),
    Column(
        "rnsr_ids",
        ARRAY(Text),
        comment="Numéros RNSR de la structure : un par période de contrat quand un renouvellement en change.",
    ),
    Column("hal_collection", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("api_ids", Jsonb),
    Column(
        "start_date", Date, comment="Début de validité de la structure. Vide : depuis toujours."
    ),
    Column("end_date", Date, comment="Fin d'activité de la structure. Vide : structure ouverte."),
    UniqueConstraint("code", name="structures_code_key"),
    UniqueConstraint("ror_id", name="structures_ror_id_key"),
    CheckConstraint("start_date <= end_date", name="structures_validity"),
    comment="Établissement, laboratoire, équipe, site ou service administratif.",
    schema="structures",
)


structure_relations = Table(
    "structure_relations",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("parent_id", Integer, nullable=False),
    Column("child_id", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("relation_type", structure_relation_type_enum, nullable=False),
    Column("start_date", Date, comment="Début de validité de la relation. Vide : depuis toujours."),
    Column("end_date", Date, comment="Fin de validité de la relation. Vide : relation en cours."),
    UniqueConstraint(
        "parent_id",
        "child_id",
        "relation_type",
        "start_date",
        name="structure_relations_key",
        postgresql_nulls_not_distinct=True,
    ),
    CheckConstraint("parent_id <> child_id", name="structure_relations_no_self_reference"),
    CheckConstraint("start_date <= end_date", name="structure_relations_validity"),
    comment=(
        "Relation d'une structure (child_id) à sa structure parente (parent_id) : tutelle, "
        "participation, intégration, regroupement. Les types suivent le cadre de référence des "
        "structures de la recherche (RNeST)."
    ),
    schema="structures",
)


structure_filiations = Table(
    "structure_filiations",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("origin_id", Integer, nullable=False),
    Column("successor_id", Integer, nullable=False),
    Column("filiation_type", structure_filiation_type_enum, nullable=False),
    Column("effective_date", Date, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint("origin_id", "successor_id", name="structure_filiations_key"),
    CheckConstraint("origin_id <> successor_id", name="structure_filiations_no_self_reference"),
    comment=(
        "Filiation d'une structure d'origine à une structure issue, à une date d'effet : "
        "succession, intégration, fusion, essaimage, éclatement. Les types suivent le cadre de "
        "référence des structures de la recherche (RNeST)."
    ),
    schema="structures",
)


structure_name_forms = Table(
    "structure_name_forms",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("structure_id", Integer, nullable=False),
    Column("form_text", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "is_word_boundary",
        Boolean,
        nullable=False,
        server_default="false",
        comment="La forme compte seulement entourée de caractères non alphabétiques.",
    ),
    Column(
        "requires_context_of",
        ARRAY(Integer),
        comment=(
            "La forme compte seulement si l'une de ces structures est aussi reconnue dans "
            "l'adresse."
        ),
    ),
    Column(
        "is_excluding",
        Boolean,
        nullable=False,
        server_default="false",
        comment=(
            "La forme empêche la reconnaissance de sa structure dans l'adresse qui la contient."
        ),
    ),
    UniqueConstraint("structure_id", "form_text", name="uq_snf_structure_form"),
    # Une forme courte se reconnaît seulement aux frontières de mot. Sinon, un acronyme de quelques lettres se trouverait au milieu de n'importe quel mot d'une adresse.
    CheckConstraint(
        "char_length(form_text) > 6 OR is_word_boundary",
        name="ck_structure_name_forms_short_word_boundary",
    ),
    comment="Formes de nom qui désignent une structure dans une adresse.",
    schema="structures",
)


ror_status_enum = PgEnum(*RorStatus, name="ror_status", create_type=False)
ror_type_enum = PgEnum(*RorType, name="ror_type", create_type=False)

ror_organizations = Table(
    "ror_organizations",
    metadata,
    Column("ror_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("country_code", CHAR(2), nullable=False),
    Column("types", ARRAY(ror_type_enum), nullable=False),
    Column("status", ror_status_enum, nullable=False),
    comment=(
        "Organisations du Research Organization Registry, chargées depuis son dump. "
        "Référentiel externe en lecture seule : structures.ror_id le relie au référentiel interne."
    ),
    schema="ref",
)


ror_relations = Table(
    "ror_relations",
    metadata,
    Column("parent_ror_id", Text, nullable=False),
    Column("child_ror_id", Text, nullable=False),
    PrimaryKeyConstraint("parent_ror_id", "child_ror_id", name="ror_relations_pkey"),
    CheckConstraint("parent_ror_id <> child_ror_id", name="ror_relations_no_self_reference"),
    comment="Relations parent/enfant entre organisations du Research Organization Registry.",
    schema="ref",
)


hal_structure_status_enum = PgEnum(
    *HalStructureStatus, name="hal_structure_status", create_type=False
)

hal_structures = Table(
    "hal_structures",
    metadata,
    Column("hal_structure_id", Integer, primary_key=True, autoincrement=False),
    Column("name", Text, nullable=False),
    Column("acronym", Text),
    Column("structure_type", Text, nullable=False),
    Column("country_code", CHAR(2)),
    Column("status", hal_structure_status_enum, nullable=False),
    Column("ror_id", Text),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("parent_ids", ARRAY(Integer), nullable=False, server_default="{}"),
    Column("fetched_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # Structure interne, quand le ROR ne relie pas la structure HAL au référentiel interne.
    Column("structure_id", Integer),
    comment=(
        "Structures du référentiel HAL (ref/structure). Référentiel externe : son ROR, ou "
        "structure_id, le relie au référentiel interne."
    ),
    schema="ref",
)


hal_structure_relations = Table(
    "hal_structure_relations",
    metadata,
    Column("parent_id", Integer, nullable=False),
    Column("child_id", Integer, nullable=False),
    PrimaryKeyConstraint("parent_id", "child_id", name="hal_structure_relations_pkey"),
    CheckConstraint("parent_id <> child_id", name="hal_structure_relations_no_self_reference"),
    comment="Relations parent/enfant entre structures du référentiel HAL.",
    schema="ref",
)


hal_structure_aliases = Table(
    "hal_structure_aliases",
    metadata,
    Column("alias_id", Integer, primary_key=True, autoincrement=False),
    Column("hal_structure_id", Integer, nullable=False),
    comment="Fiches en double du référentiel HAL, fondues dans une structure conservée.",
    schema="ref",
)


ror_dump_imports = Table(
    "ror_dump_imports",
    metadata,
    Column("version", Text, primary_key=True),
    Column("imported_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    comment="Imports du dump ROR : nom de l'archive importée et date de l'import.",
    schema="ref",
)


serials = Table(
    "serials",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("title", Text, nullable=False),
    Column("title_normalized", Text, nullable=False),
    Column(
        "publisher_id",
        Integer,
        comment=(
            "Éditeur des publications les plus récentes de la publication en série "
            "(phase finalize)."
        ),
    ),
    Column("openalex_id", Text),
    Column(
        "openalex_checked_at",
        DateTime(timezone=True),
        comment=(
            "Date de la dernière recherche des métadonnées de la revue dans OpenAlex. "
            "NULL : jamais cherchées."
        ),
    ),
    Column(
        "openalex_is_oa",
        Boolean,
        comment=(
            "Revue en open access intégral d'après OpenAlex (`is_oa`). "
            "NULL : revue absente d'OpenAlex ou jamais cherchée."
        ),
    ),
    Column(
        "openalex_oa_flip_year",
        SmallInteger,
        comment=(
            "Année du passage de la revue à l'open access intégral d'après OpenAlex "
            "(`oa_flip_year`). NULL pour une revue née en open access intégral."
        ),
    ),
    Column(
        "openalex_type",
        Text,
        comment=(
            "Type de la source OpenAlex de la revue (`journal`, `conference`, `book series`…). "
            "NULL : revue absente d'OpenAlex ou jamais cherchée."
        ),
    ),
    Column("oa_model", oa_model_enum),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("serial_type", serial_type_enum, server_default="unknown"),
    Column("is_academic", Boolean, server_default="true"),
    Column("doaj_payload", Jsonb),
    Column("doaj_imported_at", DateTime(timezone=True)),
    # Nombre de publications du périmètre de la revue, tenu à jour par le pipeline et les fusions de l'administration. Filtres, tris et affichage se passent ainsi de parcourir les publications.
    Column("publication_count", Integer, nullable=False, server_default="0"),
    # Champs saisis à la main (`domain.serials.serial.ManualField`) : le pipeline les laisse en l'état.
    Column("manual_fields", ARRAY(Text), nullable=False, server_default="{}"),
    UniqueConstraint("openalex_id", name="serials_openalex_id_key"),
    comment="Publication en série : revue, collection d'ouvrages, recueil d'actes, média.",
    schema="publishing",
)


serial_issns = Table(
    "serial_issns",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("issn", Text, nullable=False, comment="ISSN, forme normalisée."),
    Column(
        "issnl",
        Text,
        comment=(
            "ISSN-L de l'ISSN d'après la table de l'ISSN International Centre. "
            "NULL : ISSN absent de la table au dernier import, ou ajouté depuis."
        ),
    ),
    Column(
        "issnl_checked_at",
        DateTime(timezone=True),
        comment="Date du dernier import de la table ISSN-L qui a lu l'ISSN. NULL : jamais lu.",
    ),
    Column(
        "serial_id",
        Integer,
        comment="Revue de l'ISSN-L de l'ISSN, calculée par la phase publishing.",
    ),
    Column("support", issn_support_enum, comment="Support de l'ISSN. NULL : inconnu."),
    Column(
        "status",
        issn_status_enum,
        nullable=False,
        server_default="active",
        comment="active ; cancelled (ISSN annulé) ; unverified (sans notice Sudoc).",
    ),
    Column(
        "sudoc_title",
        Text,
        comment="Titre de la notice Sudoc de l'ISSN. NULL : sans notice, ou ISSN jamais vérifié.",
    ),
    Column(
        "sudoc_checked_at",
        DateTime(timezone=True),
        comment="Date de la vérification de l'ISSN au Sudoc. NULL : jamais vérifié.",
    ),
    UniqueConstraint("issn", name="uq_serial_issns_issn"),
    comment="ISSN valides, une ligne par ISSN, et revue de leur ISSN-L.",
    schema="publishing",
)


issn_links = Table(
    "issn_links",
    metadata,
    Column("issn", Text, primary_key=True),
    Column("linked_issn", Text, primary_key=True),
    Column("link_type", issn_link_type_enum, primary_key=True),
    comment=(
        "Liens entre ISSN lus dans le Sudoc, une ligne par lien : continued_by, titre précédent "
        "vers titre suivant ; supplement, revue principale vers supplément ; replaced_by, ISSN "
        "annulé vers l'ISSN de la notice Sudoc qui l'annule."
    ),
    schema="publishing",
)


serial_title_decisions = Table(
    "serial_title_decisions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("title_normalized", Text, nullable=False),
    Column("serial_id", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("title_normalized", name="uq_serial_title_decisions"),
    comment=(
        "Fusions décidées par l'administration : une série sans ISSN de ce titre normalisé est "
        "rattachée à la revue."
    ),
    schema="publishing",
)


serial_doi_namespaces = Table(
    "serial_doi_namespaces",
    metadata,
    Column("namespace", Text, primary_key=True),
    Column("serial_id", Integer, nullable=False),
    Column("dois", Integer, nullable=False),
    Column(
        "share",
        Float,
        nullable=False,
        comment="Part des DOI de l'espace de noms qui désignent la publication en série.",
    ),
    comment="Espaces de noms DOI qui désignent une publication en série.",
    schema="publishing",
)


serial_lists = Table(
    "serial_lists",
    metadata,
    Column(
        "code",
        Text,
        primary_key=True,
        comment="Code de la liste dans OpenAlex (`listed_in`), ou code du classement.",
    ),
    Column("ranking_code", Text, comment="Classement du niveau."),
    Column("label", Text, nullable=False),
    Column("display_order", Integer, nullable=False),
    Column("maintainer", Text, comment="Organisme qui publie la liste, d'après OpenAlex."),
    Column("url", Text),
    Column("edition", Date, comment="Date de l'édition de la liste chargée par OpenAlex."),
    comment=(
        "Listes de revues. Un classement à niveaux est une ligne sans appartenances, parente de "
        "ses niveaux."
    ),
    schema="publishing",
)


serial_list_entries = Table(
    "serial_list_entries",
    metadata,
    Column("serial_id", Integer, primary_key=True),
    Column("list_code", Text, primary_key=True),
    comment="Appartenance d'une publication en série à une liste, d'après OpenAlex.",
    schema="publishing",
)


monographs = Table(
    "monographs",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("title", Text, nullable=False),
    Column("title_normalized", Text, nullable=False),
    Column(
        "proceedings",
        Boolean,
        nullable=False,
        server_default="false",
        comment="Vrai pour un volume d'actes de congrès, faux pour un livre.",
    ),
    Column(
        "year",
        Integer,
        comment="Année de publication. Elle classe les volumes d'actes d'un même congrès.",
    ),
    Column("isbn", Text),
    Column("eisbn", Text),
    Column("publisher_id", Integer),
    Column(
        "serial_id",
        Integer,
        comment="Collection dont la monographie fait partie, quand cette collection porte un ISSN.",
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint("isbn", name="monographs_isbn_key"),
    UniqueConstraint("eisbn", name="monographs_eisbn_key"),
    comment="Livre ou volume d'actes.",
    schema="publishing",
)


publishers = Table(
    "publishers",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", Text, nullable=False),
    Column("name_normalized", Text, nullable=False),
    Column("openalex_id", Text),
    Column("country", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "publisher_type",
        publisher_type_enum,
        nullable=False,
        server_default="unknown",
    ),
    # Nombre de publications du périmètre de l'éditeur, somme des nombres de ses revues, tenu à jour par le pipeline et les fusions de l'administration (comme `serials.publication_count`).
    Column("publication_count", Integer, nullable=False, server_default="0"),
    UniqueConstraint("openalex_id", name="publishers_openalex_id_key"),
    comment="Éditeur des documents, qui reçoit les frais de publication.",
    schema="publishing",
)


publisher_name_forms = Table(
    "publisher_name_forms",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("publisher_id", Integer, nullable=False),
    Column("form_normalized", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint("form_normalized", name="publisher_name_forms_form_normalized_key"),
    comment="Formes de nom normalisées qui désignent un éditeur.",
    schema="publishing",
)


doi_prefixes = Table(
    "doi_prefixes",
    metadata,
    Column("prefix", Text, primary_key=True),
    Column("ra", Text, nullable=False),
    Column(
        "publisher_id",
        Integer,
        comment="Titulaire du préfixe : membre Crossref ou client DataCite.",
    ),
    Column("publisher_name_raw", Text),
    Column("publisher_name_normalized", Text),
    Column("crossref_member_id", Integer),
    Column("client_name_raw", Text),
    Column("client_name_normalized", Text),
    Column("datacite_client_symbol", Text),
    Column("fetched_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("crossref_checked_at", DateTime(timezone=True)),
    Column("datacite_checked_at", DateTime(timezone=True)),
    comment=(
        "Agence d'enregistrement d'un préfixe DOI et son titulaire : membre Crossref ou client "
        "DataCite."
    ),
    schema="publishing",
)


# ── Enums Postgres communs ────────────────────────────────────────


identifier_status_enum = PgEnum(*AttributionStatus, name="identifier_status", create_type=False)

# Provenance d'un identifiant : posé par une utilisatrice, ou promu depuis les contributions sources. Seul ce module déclare le vocabulaire.
identifier_origin_enum = PgEnum(
    "manual",
    "auto",
    name="identifier_origin",
    create_type=False,
)

source_type_enum = PgEnum(*Source, name="source_type", create_type=False)
lookup_source_enum = PgEnum(*Source, name="lookup_source", create_type=False)

oa_type_enum = PgEnum(*OaStatus, name="oa_type", create_type=False)

license_type_enum = PgEnum(*License, name="license_type", create_type=False)

platform_type_enum = PgEnum(*PlatformType, name="platform_type", create_type=False)

perimeter_evidence_enum = PgEnum(*PerimeterEvidence, name="perimeter_evidence", create_type=False)

doc_type_enum = PgEnum(*DocType, name="doc_type", create_type=False)
date_precision_enum = PgEnum(*DatePrecision, name="date_precision", create_type=False)


def publication_date_columns(*, nullable: bool) -> tuple[Column[date], Column[str], Column[int]]:
    """Renvoie les colonnes de la date de publication, de sa précision et de son année, communes aux enregistrements sources et aux publications."""
    return (
        Column(
            "publication_date",
            Date,
            nullable=nullable,
            comment="Date de publication. À l'année : 1er janvier ; au mois : 1er du mois.",
        ),
        Column(
            "publication_date_precision",
            date_precision_enum,
            nullable=nullable,
            comment="Précision de publication_date : year, month ou day.",
        ),
        Column(
            "publication_year",
            SmallInteger,
            Computed("EXTRACT(YEAR FROM publication_date)::smallint", persisted=True),
            comment="Année de publication_date.",
        ),
    )


def _lowercase_doi(table: str, column: str = "doi") -> CheckConstraint:
    """Renvoie la contrainte d'une colonne de DOI : en minuscules, comme la forme normalisée d'un DOI (`domain.documents.identifiers.DOI`)."""
    return CheckConstraint(f"{column} = lower({column})", name=f"{table}_{column}_lowercase")


_UPPERCASE_IDENTIFIER_TYPES = (
    SourceIdentifierType.NNT,
    SourceIdentifierType.PATENT_PUBLICATION_NUMBER,
    SourceIdentifierType.PATENT_APPLICATION_NUMBER,
)


def _identifier_case(table: str) -> CheckConstraint:
    """Renvoie la contrainte d'une colonne `id_value` d'identifiants de publication, typés par `id_type` : casse de leur forme normalisée, en majuscules pour un NNT et un numéro de brevet, en minuscules pour les autres."""
    uppercase = ", ".join(f"'{t.value}'" for t in _UPPERCASE_IDENTIFIER_TYPES)
    return CheckConstraint(
        f"id_value = CASE WHEN id_type::text IN ({uppercase}) "
        "THEN upper(id_value) ELSE lower(id_value) END",
        name=f"{table}_id_value_case",
    )


# ── Adresses ──────────────────────────────────────────────────────


address_origin_enum = PgEnum(*AddressOrigin, name="address_origin", create_type=False)

addresses = Table(
    "addresses",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("raw_text", Text, nullable=False),
    Column("normalized_text", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "publication_count",
        Integer,
        server_default="0",
        comment="Nombre de publications dont un enregistrement source cite l'adresse.",
    ),
    Column(
        "countries",
        ARRAY(CHAR(2)),
        comment=(
            "Pays retenus pour l'adresse, d'après ses pays candidats (address_country_candidates)."
        ),
    ),
    Column(
        "origin",
        address_origin_enum,
        comment=(
            "Origine du texte : adresse brute, libellé HAL ou nom seul. La phase affiliations"
            " la pose sur les adresses sans origine."
        ),
    ),
    Column(
        "is_concatenated",
        Boolean,
        comment=(
            "Vrai si le texte réunit plusieurs affiliations, chacune suivie des initiales de ses"
            " auteurs. Une adresse concaténée est sans indice de périmètre. La phase affiliations"
            " la pose sur les adresses non examinées."
        ),
    ),
    comment=(
        "Texte d'affiliation donné par une source pour une contribution source, une ligne par "
        "texte normalisé."
    ),
    schema="structures",
)


country_detection_method_enum = PgEnum(
    *CountryDetectionMethod, name="country_detection_method", create_type=False
)

address_country_candidates = Table(
    "address_country_candidates",
    metadata,
    Column("address_id", Integer, primary_key=True),
    Column("country_code", CHAR(2), primary_key=True),
    Column("method", country_detection_method_enum, primary_key=True),
    Column("detected_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="structures",
    comment=(
        "Pays proposé pour une adresse par un moyen de détection. addresses.countries en dérive"
        " par la préséance du domaine."
    ),
)


place_name_forms = Table(
    "place_name_forms",
    metadata,
    Column("id", Integer, primary_key=True),
    # `iso_code` en minuscules (comme countries.code et addresses.countries).
    Column("iso_code", CHAR(2), nullable=False),
    Column("form_normalized", Text, nullable=False),
    # `country` : nom de pays, détecté en fin d'adresse ; `institution`, `city` : lieu détecté n'importe où. Le défaut est le cas principal, `country`.
    Column("kind", Text, nullable=False, server_default=PlaceNameKind.COUNTRY.value),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint("form_normalized", name="place_name_forms_form_normalized_key"),
    CheckConstraint(
        f"kind IN ({', '.join(repr(kind.value) for kind in PlaceNameKind)})",
        name="place_name_forms_kind_check",
    ),
    comment="Noms de pays, d'institutions et de villes, avec le pays désigné.",
    schema="ref",
)


address_structures = Table(
    "address_structures",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("address_id", Integer, nullable=False),
    Column("structure_id", Integer, nullable=False),
    Column(
        "matched_form_id",
        Integer,
        comment="Forme de nom détectée. Vide pour un rattachement saisi à la main.",
    ),
    Column(
        "is_confirmed",
        Boolean,
        comment="Vide : en attente ; vrai : confirmé ; faux : rejeté par l'administration.",
    ),
    UniqueConstraint(
        "address_id", "structure_id", name="address_structures_address_id_structure_id_key"
    ),
    comment=(
        "Rattachement d'une adresse à une structure : détecté par une forme de nom, ou saisi à "
        "la main."
    ),
    schema="structures",
)


idref_structures = Table(
    "idref_structures",
    metadata,
    Column("idref_ppn", Text, nullable=False),
    Column("structure_id", Integer, nullable=False),
    Column("matched_form_id", Integer),
    Column("is_confirmed", Boolean),
    PrimaryKeyConstraint("idref_ppn", "structure_id", name="idref_structures_pkey"),
    comment=(
        "Structure interne d'un PPN IdRef de laboratoire partenaire de thèse : détectée par une "
        "forme de nom (matched_form_id), confirmée ou infirmée par l'administration (is_confirmed)."
    ),
    schema="structures",
)


# ── Contributions et contributions sources alignées ──────────────────────────


# `contribution_structures` (vue matérialisée) relie une contribution rattachée à une personne non exclue aux structures de ses contributions sources.
# `publication_structures` (vue matérialisée) : liens sans doublon entre publication et structure, dérivés des contributions et de `contribution_structures`. Elle sert la facette des laboratoires (COUNT par structure sans DISTINCT) ; le pipeline la rafraîchit après `contribution_structures`.


rejected_contributions = Table(
    "rejected_contributions",
    metadata,
    Column("person_id", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("source", source_type_enum, nullable=False),
    Column("source_id", Text, nullable=False),
    PrimaryKeyConstraint("source", "source_id", "person_id", name="rejected_contributions_pkey"),
    comment=(
        "Couples (enregistrement source, personne) rejetés par l'administration, "
        "par clé naturelle de l'enregistrement source. Le rejet d'un enregistrement source "
        "disparu de sa source s'applique à son retour."
    ),
    schema="persons",
)


suspect_reason_enum = PgEnum(*SuspectReason, name="suspect_reason", create_type=False)

suspect_contributions = Table(
    "suspect_contributions",
    metadata,
    Column("contribution_id", Integer, primary_key=True),
    Column(
        "person_id",
        Integer,
        nullable=False,
        comment="Personne rattachée à la contribution au moment du calcul.",
    ),
    Column("reason", suspect_reason_enum, nullable=False),
    Column(
        "cluster",
        SmallInteger,
        comment="Numéro du cluster signalé parmi ceux de la personne. NULL pour le motif `rejected_publications`.",
    ),
    CheckConstraint(
        "(cluster IS NULL) = (reason = 'rejected_publications')",
        name="suspect_contributions_cluster_by_reason",
    ),
    comment=(
        "Contributions rattachées à une personne et probablement signées par un homonyme : "
        "publication d'un cluster isolé (`cluster`), ou plus proche des publications rejetées "
        "pour la personne que de ses autres publications (`rejected_publications`). "
        "Recalculée à chaque run."
    ),
    schema="persons",
)


grouping_method_enum = PgEnum(*GroupingMethod, name="grouping_method", create_type=False)

resolution_mode_enum = PgEnum(*ContributionMatchReason, name="resolution_mode", create_type=False)

author_position_enum = PgEnum(*AuthorPosition, name="author_position", create_type=False)

contributions = Table(
    "contributions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("publication_id", Integer, nullable=False),
    Column("person_id", Integer),
    Column(
        "resolution_mode",
        resolution_mode_enum,
        comment=(
            "Mode de rattachement à la personne. Renseigné si et seulement si la personne l'est."
        ),
    ),
    Column(
        "reference_position",
        SmallInteger,
        comment=("Position de l'auteur dans la liste d'auteurs la plus longue de la publication."),
    ),
    Column(
        "author_positions",
        ARRAY(author_position_enum),
        nullable=False,
        server_default="{}",
        comment=(
            "Positions d'auteur : correspondant, premier ou dernier auteur. La phase"
            " author_grouping les calcule depuis les listes d'auteurs de la publication."
        ),
    ),
    Column("roles", ARRAY(Text), comment="Union des rôles des contributions sources alignées."),
    # Indices de l'entrée dans le périmètre, union de ceux des contributions sources ; `in_perimeter` en découle.
    Column(
        "perimeter_evidence",
        ARRAY(perimeter_evidence_enum),
        nullable=False,
        server_default="{}",
    ),
    Column(
        "in_perimeter",
        Boolean,
        Computed("cardinality(perimeter_evidence) > 0", persisted=True),
        nullable=False,
    ),
    UniqueConstraint("publication_id", "person_id", name="contributions_publication_person_uq"),
    CheckConstraint(
        "(person_id IS NULL) = (resolution_mode IS NULL)",
        name="contributions_resolution_mode_with_person",
    ),
    comment=(
        "Contributions sources d'un même auteur dans une publication, avec au maximum une "
        "contribution source par enregistrement source. reference_position : position dans la "
        "liste la plus longue. Une personne a au maximum une contribution par publication."
    ),
    schema="publications",
    # Place gardée dans chaque page pour les mises à jour HOT des attributs et de `reference_position`.
    postgresql_with={"fillfactor": 90},
)


aligned_source_contributions = Table(
    "aligned_source_contributions",
    metadata,
    Column("source_contribution_id", Integer, primary_key=True),
    Column("contribution_id", Integer, nullable=False),
    Column("source_record_id", Integer, nullable=False),
    Column("method", grouping_method_enum, nullable=False),
    UniqueConstraint(
        "contribution_id",
        "source_record_id",
        name="aligned_source_contributions_contribution_record_uq",
    ),
    comment="Appartenance d'une contribution source à sa contribution. method : origine du lien.",
    schema="publications",
)

# `publication_author_alignment` (vue matérialisée) : recouvrement des listes d'auteurs de chaque publication à plusieurs enregistrements sources, dérivé des contributions. Elle sert la file des fusions suspectes ; la tâche `author_grouping` la rafraîchit.


# Informations du contributeur sans doublon : la clé (nom et prénom normalisés, identifiants) vient des contributions sources, une ligne pour 35 contributions sources environ.
# L'unicité est `NULLS NOT DISTINCT` : les lignes sans identifiant se confondent sur leur nom, sans valeur sentinelle `'{}'`.
contributor_information = Table(
    "contributor_information",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("last_name_normalized", Text, nullable=False),
    Column("first_name_normalized", Text),
    Column("identifiers", Jsonb),
    # Forme normalisée « prénom nom », parties vides omises.
    Column(
        "author_name_normalized",
        Text,
        Computed(
            "CASE WHEN coalesce(first_name_normalized, '') = '' THEN last_name_normalized"
            " WHEN last_name_normalized = '' THEN first_name_normalized"
            " ELSE first_name_normalized || ' ' || last_name_normalized END",
            persisted=True,
        ),
    ),
    # Empreinte de la clé des informations du contributeur : la recherche passe par son index et traite NULL comme une valeur (un `=` écarte les NULL, un `IS NOT DISTINCT FROM` se passe d'index).
    # Les sentinelles E'\x01' (NULL) et E'\x1f' (séparateur) sont absentes des noms normalisés et du texte JSON. Alignée sur `key_hash_sql` (`pipeline/ingestion/common/source_contribution_store.py`).
    Column(
        "key_hash",
        Text,
        Computed(
            r"md5(coalesce((last_name_normalized)::text, E'\x01') || E'\x1f' "
            r"|| coalesce((first_name_normalized)::text, E'\x01') || E'\x1f' "
            r"|| coalesce((identifiers)::text, E'\x01'))",
            persisted=True,
        ),
    ),
    UniqueConstraint(
        "last_name_normalized",
        "first_name_normalized",
        "identifiers",
        name="contributor_information_key",
        postgresql_nulls_not_distinct=True,
    ),
    # Casse de la forme normalisée des identifiants de personne (`domain.persons.identifiers`) : idHAL en minuscules, ORCID et IdRef en majuscules.
    CheckConstraint(
        "identifiers->>'orcid' = upper(identifiers->>'orcid')"
        " AND identifiers->>'idref' = upper(identifiers->>'idref')"
        " AND identifiers->>'idhal' = lower(identifiers->>'idhal')",
        name="contributor_information_identifiers_case",
    ),
    comment=(
        "Nom normalisé et identifiants d'un contributeur, partagés par les contributions sources "
        "qui ont les mêmes."
    ),
    schema="sources",
)


# Arbitrages de l'administration au grain de la contribution source : la paire (contribution source, personne), lue comme une donnée fixe par la phase `persons`.
confirmed_source_contributions = Table(
    "confirmed_source_contributions",
    metadata,
    Column("source_contribution_id", Integer, nullable=False),
    Column("person_id", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    PrimaryKeyConstraint("source_contribution_id", name="confirmed_source_contributions_pkey"),
    schema="persons",
)


source_contributions = Table(
    "source_contributions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source", source_type_enum, nullable=False),
    Column("source_record_id", Integer, nullable=False),
    Column("author_position", SmallInteger),
    # Indices de l'entrée dans le périmètre ; `in_perimeter` en découle.
    Column(
        "perimeter_evidence",
        ARRAY(perimeter_evidence_enum),
        nullable=False,
        server_default="{}",
    ),
    Column(
        "in_perimeter",
        Boolean,
        Computed("cardinality(perimeter_evidence) > 0", persisted=True),
        nullable=False,
    ),
    Column(
        "countries",
        ARRAY(Text),
        comment=(
            "Pays de la contribution source : pays retenus de ses adresses, de ses organisations ROR "
            "sans adresse et de ses structures HAL."
        ),
    ),
    Column(
        "collective",
        Boolean,
        nullable=False,
        server_default="false",
        comment=(
            "Contribution source collective (collaboration, consortium, groupe d'étude…), posée par "
            "la normalisation d'après le signal de la source ou d'après le nom."
        ),
    ),
    Column(
        "duplicate_of",
        Integer,
        comment=(
            "Doublon d'auteur : contribution source qui répète, dans la liste d'auteurs de son "
            "enregistrement source, la contribution source référencée. Écrite par la phase "
            "author_grouping."
        ),
    ),
    Column("is_corresponding", Boolean, server_default="false"),
    Column("roles", ARRAY(Text), server_default="{author}"),
    # Nom tel que la source le donne : nom et prénom séparés, ou chaîne brute (contrainte `source_contributions_name_form`).
    Column("raw_author_name", Text),
    Column("raw_last_name", Text),
    Column("raw_first_name", Text),
    # Informations du contributeur de la contribution source. Comme les autres, la clé étrangère est déclarée seulement dans les migrations.
    Column("contributor_information_id", Integer, nullable=False),
    Column(
        "neutralized_identifiers",
        Jsonb,
        comment=(
            "Identifiants des informations du contributeur que la résolution des personnes ignore "
            'pour cette contribution source, avec leur motif : {"orcid": "shared"}.'
        ),
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "content_hash",
        Text,
        comment="Empreinte des champs écrits par la normalisation, adresses comprises.",
    ),
    CheckConstraint(
        "num_nonnulls(raw_author_name, raw_last_name) = 1"
        " AND (raw_first_name IS NULL OR raw_last_name IS NOT NULL)",
        name="source_contributions_name_form",
    ),
    # Vérifiée en fin d'instruction : la mise à jour des contributions sources d'un enregistrement source permute des positions en une seule instruction.
    UniqueConstraint(
        "source_record_id",
        "author_position",
        name="source_contributions_record_position_key",
        deferrable=True,
        initially="IMMEDIATE",
    ),
    comment="Personne nommée par la source dans un enregistrement source, avec son rôle.",
    schema="sources",
    # Place gardée dans chaque page pour les mises à jour HOT de `countries`, `perimeter_evidence` et `neutralized_identifiers`.
    postgresql_with={"fillfactor": 90},
)


source_contribution_addresses = Table(
    "source_contribution_addresses",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source_contribution_id", Integer, nullable=False),
    Column("address_id", Integer, nullable=False),
    UniqueConstraint(
        "source_contribution_id",
        "address_id",
        name="source_contribution_addresses_key",
    ),
    schema="sources",
)


source_contribution_hal_structures = Table(
    "source_contribution_hal_structures",
    metadata,
    Column("source_contribution_id", Integer, nullable=False),
    Column("hal_structure_id", Integer, nullable=False),
    PrimaryKeyConstraint(
        "source_contribution_id", "hal_structure_id", name="source_contribution_hal_structures_pkey"
    ),
    comment="Structures HAL attribuées par la source à une contribution source.",
    schema="sources",
)


source_contribution_rors = Table(
    "source_contribution_rors",
    metadata,
    Column("source_contribution_id", Integer, nullable=False),
    Column("ror_id", Text, nullable=False),
    Column("address_id", Integer),
    UniqueConstraint(
        "source_contribution_id",
        "ror_id",
        "address_id",
        name="source_contribution_rors_key",
        postgresql_nulls_not_distinct=True,
    ),
    comment=(
        "ROR attribués par la source à une contribution source, rattachés à l'adresse de leur "
        "affiliation, ou à la seule contribution source quand l'affiliation est sans texte "
        "(address_id vide). ror_id est sans clé étrangère vers ror_organizations : une source "
        "peut citer un ROR absent du dump importé."
    ),
    schema="sources",
)


# `source_contribution_structures` (vue matérialisée) : liens des contributions sources aux structures du périmètre, dérivés de `source_contribution_addresses`, `address_structures` et `perimeter_structures`.


# ── Personnes ─────────────────────────────────────────────────────


persons = Table(
    "persons",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("last_name", Text, nullable=False),
    Column("first_name", Text, nullable=False),
    Column("last_name_normalized", Text, nullable=False),
    Column("first_name_normalized", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "exclusion",
        person_exclusion_enum,
        comment=(
            "Motif d'exclusion décidé à la main : not_a_person (fausse entité), "
            "out_of_perimeter (personne réelle rattachée au périmètre par erreur). "
            "Nul pour une personne retenue."
        ),
    ),
    comment=(
        "Personne réelle, identifiée à travers les sources. Une personne a au moins une "
        "contribution du périmètre, une fiche RH ou une décision humaine."
    ),
    schema="persons",
)


hr_records = Table(
    "hr_records",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("person_id", Integer, nullable=False),
    Column("email", Text),
    Column("hr_export_date", Date),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("siham_id", Text),
    Column("staff_category", Text),
    Column("employment_status", Text),
    Column("corps", Text),
    Column("grade", Text),
    UniqueConstraint("person_id", name="hr_records_person_id_key"),
    UniqueConstraint("siham_id", name="hr_records_siham_id_key"),
    comment=(
        "Fiche d'une personne présente dans le SI RH. La fiche empêche la suppression de la personne."
    ),
    schema="persons",
)


# Période de présence d'une personne dans une unité, d'après le SI RH. `structure_id` est renseigné quand l'unité est un laboratoire de `structures`.
hr_periods = Table(
    "hr_periods",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("person_id", Integer, nullable=False),
    Column("unit_label", Text, nullable=False),
    Column("structure_id", Integer),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint(
        "person_id",
        "unit_label",
        "start_date",
        name="hr_periods_person_unit_start_key",
        postgresql_nulls_not_distinct=True,
    ),
    schema="persons",
)


person_identifiers = Table(
    "person_identifiers",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("person_id", Integer, nullable=False),
    Column("id_type", Text, nullable=False),
    Column("id_value", Text, nullable=False),
    Column(
        "source",
        identifier_origin_enum,
        nullable=False,
        comment=(
            "auto : identifiant lu par le pipeline ; manual : identifiant saisi par "
            "l'administration."
        ),
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "status",
        identifier_status_enum,
        nullable=False,
        server_default="pending",
        comment=(
            "pending à l'entrée par le pipeline, puis confirmed ou rejected par l'administration. "
            "Seul l'import des ORCID authentifiés pose authenticated, statut définitif."
        ),
    ),
    UniqueConstraint("id_type", "id_value", name="person_identifiers_id_type_id_value_key"),
    # Casse de la forme normalisée (`domain.persons.identifiers`) : idHAL en minuscules, ORCID et IdRef en majuscules.
    CheckConstraint(
        "id_value = CASE id_type WHEN 'idhal' THEN lower(id_value) ELSE upper(id_value) END",
        name="person_identifiers_id_value_case",
    ),
    comment="Identifiants d'une personne : ORCID, idHAL, IdRef, compte HAL.",
    schema="persons",
)


# Formes de nom d'une personne. `name_form` est une chaîne « prénom nom » normalisée, au format de `contributor_information.author_name_normalized`.
person_name_forms = Table(
    "person_name_forms",
    metadata,
    Column("name_form", Text, nullable=False),
    Column("person_id", Integer, nullable=False),
    Column("sources", ARRAY(Text), nullable=False, server_default="{}"),
    Column(
        "status",
        identifier_status_enum,
        nullable=False,
        server_default="pending",
        comment=(
            "pending, confirmed ou rejected. Un rejet renvoie en redécision les contributions "
            "rattachées par la forme."
        ),
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    PrimaryKeyConstraint("name_form", "person_id", name="person_name_forms_pkey"),
    schema="persons",
)


# ── Publications ──────────────────────────────────────────────────


publications = Table(
    "publications",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("title", Text, nullable=False),
    Column("title_normalized", Text),
    Column("doc_type", doc_type_enum, server_default="other"),
    *publication_date_columns(nullable=False),
    Column("doi", Text),
    Column(
        "doi_prefix",
        Text,
        Computed("split_part(doi, '/', 1)", persisted=True),
        comment="Préfixe du DOI, pour les jointures sur doi_prefixes.",
    ),
    Column("oa_status", oa_type_enum, server_default="unknown"),
    # Licence de la version éditeur, et licence du fichier déposé dans HAL.
    Column("license", license_type_enum),
    Column("deposit_license", license_type_enum),
    Column(
        "best_copy_url",
        Text,
        comment="Adresse de la meilleure copie ouverte, parmi les localisations des enregistrements sources.",
    ),
    Column("serial_id", Integer),
    Column("monograph_id", Integer),
    Column(
        "publisher_id",
        Integer,
        comment="Éditeur à la date de publication : titulaire du préfixe du DOI Crossref, à défaut éditeur des enregistrements sources.",
    ),
    Column(
        "container_title",
        Text,
        comment=(
            "Titre du conteneur donné par une source sans série : nom du congrès d'une "
            "communication, titre du livre d'un chapitre."
        ),
    ),
    Column("language", Text),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
    Column("countries", ARRAY(Text)),
    Column(
        "sources",
        ARRAY(source_type_enum),
        nullable=False,
        server_default="{}",
        comment="Sources qui décrivent la publication.",
    ),
    Column("source_extras", Jsonb),
    Column(
        "corrections",
        Jsonb,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        comment=(
            "Correction du type de document rejouée après l'arbitrage entre sources, avec le "
            "type arbitré et la règle de correction."
        ),
    ),
    Column("is_retracted", Boolean, nullable=False, server_default="false"),
    Column(
        "impact",
        Jsonb,
        comment="Indicateurs de citation de l'enregistrement source OpenAlex retenu par la consolidation.",
    ),
    # Résumé, mots-clés et numérotation sont dans `publications_detail` (1:1), lu seulement par la page de détail. `publications` reste étroite pour les listes et les facettes.
    # Indices des contributions de personnes non exclues, maintenus par la phase `finalize` et à l'exclusion d'une personne. `in_perimeter` en découle ; le filtre de périmètre des listes le lit.
    Column(
        "perimeter_evidence",
        ARRAY(perimeter_evidence_enum),
        nullable=False,
        server_default="{}",
    ),
    Column(
        "in_perimeter",
        Boolean,
        Computed("cardinality(perimeter_evidence) > 0", persisted=True),
        nullable=False,
    ),
    # Date de la dernière ingestion des sujets, posée par la phase `subjects`, que la publication ait des sujets ou non ; NULL : à ingérer. Le recalcul d'une publication depuis ses sources la remet à NULL.
    Column("subjects_ingested_at", DateTime(timezone=True)),
    CheckConstraint(
        "jsonb_typeof(corrections) = 'object'",
        name="publications_corrections_is_object",
    ),
    CheckConstraint(
        "impact IS NULL OR jsonb_typeof(impact) = 'object'",
        name="publications_impact_is_object",
    ),
    _lowercase_doi("publications"),
    # Vérifiée au commit : un DOI passe d'une publication à une autre dans n'importe quel ordre d'écriture.
    UniqueConstraint("doi", name="publications_doi_key", deferrable=True, initially="DEFERRED"),
    comment=(
        "Document unique : réunit les enregistrements sources qui le décrivent, toutes sources "
        "confondues. Métadonnées consolidées depuis ces enregistrements sources."
    ),
    schema="publications",
)


# Colonnes lourdes de la page de détail, sorties de `publications` (1:1, ON DELETE CASCADE en base). La page de détail et `find_by_id` les lisent, `PublicationStore.save` les écrit.
publications_detail = Table(
    "publications_detail",
    metadata,
    Column("publication_id", Integer, primary_key=True),
    Column("abstract", Text),
    Column("keywords", ARRAY(Text)),
    Column("biblio", Jsonb),
    schema="publications",
)


manual_merges = Table(
    "manual_merges",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    comment="Fusions de publications décidées par l'administration.",
    schema="publications",
)


# La clé naturelle maintient le verdict quand un enregistrement source disparaît puis réapparaît.
manual_merge_source_records = Table(
    "manual_merge_source_records",
    metadata,
    Column("manual_merge_id", Integer, nullable=False),
    Column("source", source_type_enum, nullable=False),
    Column("source_id", Text, nullable=False),
    PrimaryKeyConstraint(
        "manual_merge_id", "source", "source_id", name="manual_merge_source_records_pkey"
    ),
    comment=(
        "Enregistrements sources d'une fusion manuelle, par clé naturelle. "
        "La réconciliation les réunit dans une même publication."
    ),
    schema="publications",
)


source_records = Table(
    "source_records",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source", source_type_enum, nullable=False),
    Column("source_id", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("title_normalized", Text),
    *publication_date_columns(nullable=True),
    Column("doc_type", doc_type_enum),
    Column(
        "raw_doc_type",
        Text,
        comment="Type de document donné par la source, dans son vocabulaire.",
    ),
    Column("publication_id", Integer),
    Column("staging_id", Integer),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "updated_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("clock_timestamp()"),
    ),
    Column("countries", ARRAY(Text)),
    Column("hal_collections", ARRAY(Text)),
    Column("urls", ARRAY(Text)),
    Column("impact", Jsonb),
    Column("serial_id", Integer),
    Column("monograph_id", Integer),
    Column(
        "publisher_id",
        Integer,
        comment="Éditeur que nomme la source. Nul pour une production hébergée sans être publiée.",
    ),
    # Licence normalisée de l'enregistrement source ; la forme brute reste dans `source_extras`.
    Column("license", license_type_enum),
    Column("language", Text),
    Column(
        "raw_language",
        Text,
        comment="Langue donnée par la source, dans son vocabulaire.",
    ),
    Column("container_title", Text),
    Column("is_retracted", Boolean),
    Column("abstract", Text),
    Column("keywords", ARRAY(Text)),
    Column("biblio", Jsonb),
    Column("source_extras", Jsonb),
    Column(
        "corrections",
        Jsonb,
        nullable=False,
        server_default=text("'{}'::jsonb"),
        comment="Valeur d'origine de chaque métadonnée corrigée, avec sa règle de correction.",
    ),
    Column(
        "authors_hash",
        Text,
        comment=(
            "Empreinte de la partie auteurs du payload source, à la dernière synchronisation des "
            "contributions sources."
        ),
    ),
    Column(
        "author_count",
        Integer,
        nullable=False,
        server_default="0",
        comment=(
            "Contributions sources de l'enregistrement source qui ont un rôle d'auteur "
            "(is_author_role) et ne sont pas collectives, telles que la source les donne."
        ),
    ),
    Column(
        "distinct_author_count",
        Integer,
        nullable=False,
        server_default="0",
        comment=(
            "Noms complets normalisés distincts parmi les contributions sources comptées par "
            "author_count."
        ),
    ),
    Column(
        "is_matchable",
        Boolean,
        nullable=False,
        server_default=text("true"),
        comment="Faux pour un enregistrement source écarté de la réconciliation.",
    ),
    Column(
        "addresses_given_to_all_authors",
        Boolean,
        nullable=False,
        server_default=text("false"),
        comment=(
            "Vrai si l'enregistrement source donne chacune de ses adresses brutes à tous ses "
            "auteurs, sans attribution. La phase affiliations le pose."
        ),
    ),
    UniqueConstraint("source", "source_id", name="source_records_source_source_id_key"),
    CheckConstraint(
        "impact IS NULL OR jsonb_typeof(impact) = 'object'",
        name="source_records_impact_is_object",
    ),
    CheckConstraint(
        "jsonb_typeof(corrections) = 'object'",
        name="source_records_corrections_is_object",
    ),
    comment=(
        "Description d'un document par une source. Les métadonnées sont celles de la source, "
        "après correction (phase metadata_correction)."
    ),
    schema="sources",
)


source_identifier_type_enum = PgEnum(
    *SourceIdentifierType, name="source_identifier_type", create_type=False
)
source_identifier_role_enum = PgEnum(
    *SourceIdentifierRole, name="source_identifier_role", create_type=False
)

source_record_identifiers = Table(
    "source_record_identifiers",
    metadata,
    Column("source_record_id", Integer, nullable=False),
    Column("id_type", source_identifier_type_enum, nullable=False),
    Column("id_value", Text, nullable=False, comment="Forme normalisée de l'identifiant."),
    Column(
        "role",
        source_identifier_role_enum,
        nullable=False,
        comment=" ".join(
            f"{role} : {definition}"
            for role, definition in SOURCE_IDENTIFIER_ROLE_DEFINITIONS.items()
        ),
    ),
    Column(
        "removed_by",
        Text,
        comment="Règle de correction qui retire l'identifiant. NULL : identifiant actif.",
    ),
    Column(
        "added_by",
        Text,
        comment="Règle de correction qui ajoute l'identifiant. NULL : identifiant donné par la source.",
    ),
    PrimaryKeyConstraint(
        "source_record_id", "id_type", "id_value", name="source_record_identifiers_pkey"
    ),
    _identifier_case("source_record_identifiers"),
    comment="Identifiants d'un enregistrement source, réécrits à chaque normalisation.",
    schema="sources",
)


doi_targets = Table(
    "doi_targets",
    metadata,
    Column(
        "doi",
        Text,
        primary_key=True,
        comment="DOI d'une version, d'une copie de repository ou d'une pièce de dataset.",
    ),
    Column(
        "target_doi",
        Text,
        nullable=False,
        comment="DOI de la publication, présent en base : concept, version publiée ou dataset parent.",
    ),
    Column("rule", Text, nullable=False, comment="Règle de correction qui relie les deux DOI."),
    _lowercase_doi("doi_targets"),
    _lowercase_doi("doi_targets", "target_doi"),
    comment="Cible d'un DOI, réécrite par la tâche `doi_targets`. La cible tient lieu du DOI pour la réconciliation et la consolidation.",
    schema="sources",
)


platforms = Table(
    "platforms",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", Text, nullable=False),
    Column("name_normalized", Text, nullable=False),
    Column("platform_type", platform_type_enum, nullable=False, server_default="unknown"),
    Column(
        "openalex_id",
        Text,
        comment="Source OpenAlex de la plateforme, dont elle prend le nom.",
    ),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("openalex_id", name="platforms_openalex_id_key"),
    schema="publishing",
    comment="Lieux qui hébergent des publications : entrepôts, serveurs de preprints, plateformes d'éditeurs.",
)


source_record_locations = Table(
    "source_record_locations",
    metadata,
    Column("source_record_id", Integer, primary_key=True),
    Column("url", Text, primary_key=True),
    Column("pdf_url", Text),
    Column("oai_id", Text, comment="Identifiant OAI-PMH de la copie, que déclare l'entrepôt."),
    Column(
        "version",
        Text,
        comment="Version de la copie dans le vocabulaire de la source (submittedVersion, acceptedVersion, publishedVersion).",
    ),
    Column("license", license_type_enum),
    Column("is_oa", Boolean),
    Column("platform_id", Integer),
    schema="sources",
    comment="Localisations d'un enregistrement source, réécrites à chaque normalisation.",
)


embargoes = Table(
    "embargoes",
    metadata,
    Column("source_record_id", Integer, primary_key=True),
    Column(
        "until",
        Date,
        comment="Date de fin d'embargo. Nulle quand la source déclare un embargo sans date.",
    ),
    schema="sources",
    comment="Embargo déclaré par un enregistrement source : fichier déposé dans HAL, thèse de theses.fr.",
)


source_record_subjects = Table(
    "source_record_subjects",
    metadata,
    Column("source_record_id", Integer, primary_key=True),
    Column("subject_id", Integer, primary_key=True),
    Column("score", REAL, comment="Score OpenAlex du topic. Nul pour les autres sources."),
    schema="sources",
    comment="Sujets donnés par un enregistrement source. Leurs ancêtres découlent de subjects.parent_id.",
)


distinct_persons = Table(
    "distinct_persons",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("person_id_a", Integer, nullable=False),
    Column("person_id_b", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    CheckConstraint("person_id_a < person_id_b", name="distinct_persons_ordered"),
    UniqueConstraint(
        "person_id_a",
        "person_id_b",
        name="distinct_persons_person_id_a_person_id_b_key",
    ),
    comment="Paires de personnes déclarées distinctes par l'administration.",
    schema="persons",
)


# Paiements de frais de publication (Article Processing Charges), une ligne par paiement, importés d'exports comptables à plat ; `source_file` garde le fichier d'origine.
# Publication, revue, éditeur et structures se rattachent après l'import.
apc_payments = Table(
    "apc_payments",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("lab_name", Text),
    Column("publisher_name", Text),
    Column("journal_name", Text),
    Column("issn", Text),
    Column("doi", Text),
    Column("amount_eur_ht", Numeric(12, 2)),
    Column("billing_year", SmallInteger),
    Column("publication_year", SmallInteger),
    Column("budget", Text),
    Column("institution", Text),
    Column("coman_id", Integer),
    Column("source_file", Text),
    Column("remarks", Text),
    Column("publication_id", Integer),
    Column("serial_id", Integer),
    Column("publisher_id", Integer),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("budget_structure_id", Integer),
    Column("lab_structure_id", Integer),
    Column(
        "open_access_fee",
        Boolean,
        nullable=False,
        comment=(
            "Vrai pour un frais d'open access (Open APC), faux pour un autre frais de "
            "publication (enquête, frais hors OA)."
        ),
    ),
    UniqueConstraint(
        "doi", "institution", "amount_eur_ht", "open_access_fee", name="apc_payments_payment_key"
    ),
    _lowercase_doi("apc_payments"),
    comment="Paiement de frais de publication, importé d'un fichier.",
    schema="publishing",
)


countries = Table(
    "countries",
    metadata,
    Column("code", CHAR(2), primary_key=True),
    Column("name", Text, nullable=False),
    schema="ref",
)


languages = Table(
    "languages",
    metadata,
    Column("code", Text, primary_key=True),
    Column("name", Text, nullable=False),
    comment=(
        "Référentiel des langues. code : ISO 639-1, ou ISO 639-3 pour une langue sans code "
        "à deux lettres. name : nom français, affiché."
    ),
    schema="ref",
)


language_forms = Table(
    "language_forms",
    metadata,
    Column("form_normalized", Text, primary_key=True),
    Column("language_code", Text, nullable=False),
    comment=(
        "Formes sous lesquelles les sources désignent une langue, en minuscules : codes à deux "
        "et trois lettres, nom anglais."
    ),
    schema="ref",
)


staging = Table(
    "staging",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source", source_type_enum, nullable=False),
    Column("source_id", Text, nullable=False),
    Column("doi", Text),
    Column("raw_data", Jsonb, nullable=False),
    Column("imported_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "raw_hash",
        Text,
        comment=(
            "Empreinte md5 servant de clé de détection de changement à l'UPSERT. "
            "Calculée via `change_detection_hash`, qui neutralise le bruit volatil "
            "propre à la source avant l'empreinte (HAL : horodatage de génération "
            "du TEI `label_xml`) — le payload stocké reste, lui, fidèle à la source. "
            "L'empreinte ne coïncide donc pas avec `md5(raw_data)` pour les sources "
            "normalisées. Cas particulier OpenAlex : `fetch_truncated` n'écrit PAS "
            "`raw_hash` quand il complète les authorships d'une publication tronquée "
            "à 100 — la ligne garde le hash du payload bulk pour que le bulk suivant "
            "ne déclenche pas de réécriture inutile."
        ),
    ),
    Column(
        "last_seen_at",
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date du dernier moissonnage qui a renvoyé le document.",
    ),
    Column(
        "disappeared_at",
        DateTime(timezone=True),
        comment="Date de disparition du document de sa source.",
    ),
    # OpenAlex : une réponse de liste plafonne les auteurs à 100, le work est peut-être tronqué. Posé au moissonnage, effacé par `fetch_truncated`.
    Column("authors_truncated", Boolean, nullable=False, server_default="false"),
    # Provenance d'entrée : vocabulaire `StagingEntryMode`.
    Column("entry_mode", Text, nullable=False, server_default=StagingEntryMode.BULK.value),
    UniqueConstraint("source", "source_id", name="staging_source_source_id_key"),
    _lowercase_doi("staging"),
    CheckConstraint(
        "entry_mode = ANY (ARRAY["
        + ", ".join(f"'{mode.value}'::text" for mode in StagingEntryMode)
        + "])",
        name="staging_entry_mode_check",
    ),
    comment=(
        "Documents moissonnés, en transit vers les tables sources. Une ligne à normaliser est "
        "dans queues.staging_normalization_queue ; la normalisation vide raw_data."
    ),
    schema="sources",
)


failed_lookups = Table(
    "failed_lookups",
    metadata,
    Column("source", lookup_source_enum, nullable=False),
    Column("id_type", Text, nullable=False),
    Column("id_value", Text, nullable=False),
    Column("not_found_at", DateTime(timezone=True), nullable=False),
    PrimaryKeyConstraint("source", "id_type", "id_value"),
    CheckConstraint(
        "id_type = ANY (ARRAY["
        + ", ".join(f"'{id_type.value}'::text" for id_type in LOOKUP_ID_TYPES)
        + "])",
        name="failed_lookups_id_type_check",
    ),
    _identifier_case("failed_lookups"),
    comment=(
        "Identifiants cherchés en vain par la phase fetch_missing dans une source. L'échec est "
        "définitif pour un identifiant absent de son registre (hal-id dans HAL, NNT dans "
        "theses.fr). Les autres recherches reprennent quand not_found_at date de plus que le délai "
        "fetch_missing_retry_after_days."
    ),
    schema="sources",
)


dois = Table(
    "dois",
    metadata,
    Column("doi", Text, primary_key=True),
    Column(
        "unpaywall_oa_status",
        oa_type_enum,
        comment="Statut open access donné par Unpaywall. NULL avec une date : DOI absent d'Unpaywall.",
    ),
    Column(
        "unpaywall_checked_at",
        DateTime(timezone=True),
        comment=(
            "Date du verdict d'Unpaywall. Le DOI est réinterrogé au-delà du délai "
            "unpaywall_recheck_after_days."
        ),
    ),
    Column(
        "registered_url",
        Text,
        comment=(
            "URL de résolution du DOI, lue dans l'API des handles de doi.org. NULL pour un DOI "
            "inconnu, ou connu sans URL."
        ),
    ),
    Column("resolved_at", DateTime(timezone=True), comment="Date de la réponse de doi.org."),
    Column(
        "registered",
        Boolean,
        comment=(
            "Réponse de doi.org : TRUE pour un DOI connu, FALSE pour un DOI inconnu. "
            "NULL sans réponse."
        ),
    ),
    CheckConstraint(
        "unpaywall_oa_status IS NULL OR unpaywall_checked_at IS NOT NULL",
        name="dois_unpaywall_dated",
    ),
    CheckConstraint("(registered IS NULL) = (resolved_at IS NULL)", name="dois_registered_dated"),
    CheckConstraint("registered_url IS NULL OR registered", name="dois_registered_url_registered"),
    _lowercase_doi("dois"),
    comment=(
        "Réponses des services externes sur chaque DOI connu : existence et URL de résolution "
        "chez doi.org, verdict d'Unpaywall."
    ),
    schema="sources",
)


subject_vocabulary_enum = PgEnum(*SubjectVocabulary, name="subject_vocabulary", create_type=False)

subjects = Table(
    "subjects",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("label", Text, nullable=False),
    Column(
        "label_normalized",
        Text,
        nullable=False,
        comment="Forme de recherche du libellé (normalize_text), servie par un index trigram.",
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column(
        "usage_count",
        Integer,
        nullable=False,
        server_default="0",
        comment="Nombre de publications du sujet.",
    ),
    Column("vocabulary", subject_vocabulary_enum, nullable=False),
    Column(
        "code",
        Text,
        nullable=False,
        comment=(
            "Code du sujet dans son vocabulaire : identifiant OpenAlex sans préfixe d'URL, code de "
            "domaine HAL, PPN RAMEAU, libellé normalisé d'une discipline de thèse."
        ),
    ),
    Column(
        "level",
        SmallInteger,
        nullable=False,
        comment="Profondeur dans le vocabulaire : 1 pour une racine.",
    ),
    Column("parent_id", Integer, comment="Sujet du niveau supérieur, du même vocabulaire."),
    UniqueConstraint("vocabulary", "code", name="subjects_vocabulary_code_key"),
    comment=(
        "Terme d'un vocabulaire contrôlé : classement OpenAlex, domaine HAL, vedette RAMEAU, "
        "discipline de thèse. Les mots-clés libres restent sur l'enregistrement source."
    ),
    schema="publications",
)


publication_subjects = Table(
    "publication_subjects",
    metadata,
    Column("publication_id", Integer, nullable=False),
    Column("subject_id", Integer, nullable=False),
    Column("source", source_type_enum, nullable=False, comment="Source qui fournit le sujet."),
    Column(
        "rejected",
        Boolean,
        nullable=False,
        server_default="false",
        comment="Lien exclu des décomptes, conservé aux recalculs.",
    ),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    PrimaryKeyConstraint("publication_id", "subject_id", "source"),
    comment="Sujet d'une publication, ancêtres compris, par source qui le fournit.",
    schema="publications",
)


relation_type_enum = PgEnum(*RelationType, name="relation_type", create_type=False)


# Relations sémantiques entre publications distinctes, du sujet vers l'objet. La cible est une publication du corpus (`target_publication_id`) ou un DOI hors corpus (`target_doi`) : l'unicité `NULLS NOT DISTINCT` dédoublonne sur la colonne renseignée.
publication_relations = Table(
    "publication_relations",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("from_publication_id", Integer, nullable=False),
    Column("relation_type", relation_type_enum, nullable=False),
    Column("target_doi", Text),
    Column("target_publication_id", Integer),
    Column("source", Text, nullable=False),
    CheckConstraint(
        "target_publication_id IS NOT NULL OR target_doi IS NOT NULL",
        name="publication_relations_target_present",
    ),
    _lowercase_doi("publication_relations", "target_doi"),
    UniqueConstraint(
        "from_publication_id",
        "relation_type",
        "target_publication_id",
        "target_doi",
        name="publication_relations_uq",
        postgresql_nulls_not_distinct=True,
    ),
    schema="publications",
)


# Journal d'exécution du pipeline, une ligne par phase et par run : l'administration y lit le déroulé, les signaux d'entrée et les métriques de sortie de chaque phase.
pipeline_phase_executions = Table(
    "pipeline_phase_executions",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("run_id", BigInteger, nullable=False),
    Column("phase", Text, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True), nullable=False),
    Column("mode", Text, nullable=False),
    Column("sources", ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")),
    Column("status", Text, nullable=False),
    Column("signals", Jsonb, nullable=False, server_default=text("'[]'::jsonb")),
    Column("metrics", Jsonb, nullable=False, server_default=text("'{}'::jsonb")),
    Column("details", Jsonb, nullable=False, server_default=text("'{}'::jsonb")),
    CheckConstraint(
        "status = ANY (ARRAY['ok'::text, 'warning'::text, 'error'::text])",
        name="pipeline_phase_executions_status_check",
    ),
    schema="ops",
)


# ── Files d'attente de recalcul ───────────────────────────────────
# Identifiants des lignes à traiter par une tâche du pipeline (`infrastructure.db.queues`).


def _queue(name: str) -> Table:
    return Table(
        name,
        metadata,
        Column("id", Integer, primary_key=True),
        Column("seq", BigInteger, Identity(always=True), nullable=False),
        schema="queues",
    )


source_contribution_countries_queue = _queue("source_contribution_countries_queue")
address_countries_queue = _queue("address_countries_queue")
address_candidates_queue = _queue("address_candidates_queue")
publication_contributions_queue = _queue("publication_contributions_queue")
source_record_keys_queue = _queue("source_record_keys_queue")
publications_queue = _queue("publications_queue")
contribution_attributes_queue = _queue("contribution_attributes_queue")
contribution_resolution_queue = _queue("contribution_resolution_queue")
staging_normalization_queue = _queue("staging_normalization_queue")


# `subject_labels` (vue matérialisée) : sujets regroupés par libellé normalisé, tous vocabulaires confondus, avec leur nombre de publications.
# `subject_cooccurrences` (vue matérialisée) : paires de libellés normalisés présents sur une même publication, avec leur effectif, à partir de 2.

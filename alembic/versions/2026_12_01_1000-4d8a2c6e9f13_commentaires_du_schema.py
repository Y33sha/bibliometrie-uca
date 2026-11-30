"""Commentaires des tables et des colonnes principales

Revision ID: 4d8a2c6e9f13
Revises: 8f2d4b6a1c37
Create Date: 2026-12-01 10:00:00.000000

Les commentaires reprennent ceux de `infrastructure/db/tables.py`.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "4d8a2c6e9f13"
down_revision: str | Sequence[str] | None = "8f2d4b6a1c37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = {
    "sources.source_records": "Description d'un document par une source. Les métadonnées sont celles de la source, après correction (phase metadata_correction).",
    "sources.source_contributions": "Personne nommée par la source dans un enregistrement source, avec son rôle.",
    "sources.contributor_information": "Nom normalisé et identifiants d'un contributeur, partagés par les contributions sources qui ont les mêmes.",
    "sources.source_contribution_hal_structures": "Structures HAL attribuées par la source à une contribution source.",
    "publications.publications": "Document unique : réunit les enregistrements sources qui le décrivent, toutes sources confondues. Métadonnées consolidées depuis ces enregistrements sources.",
    "publications.subjects": "Terme d'un vocabulaire contrôlé : classement OpenAlex, domaine HAL, vedette RAMEAU, discipline de thèse. Les mots-clés libres restent sur l'enregistrement source.",
    "publications.publication_subjects": "Sujet d'une publication, ancêtres compris, par source qui le fournit.",
    "persons.persons": "Personne réelle, identifiée à travers les sources. Une personne a au moins une contribution du périmètre, une fiche RH ou une décision humaine.",
    "persons.person_identifiers": "Identifiants d'une personne : ORCID, idHAL, IdRef, compte HAL.",
    "persons.hr_records": "Fiche du référentiel RH d'une personne. La fiche empêche la suppression de la personne.",
    "persons.distinct_persons": "Paires de personnes déclarées distinctes par l'administration.",
    "structures.structures": "Établissement, laboratoire, équipe, site ou service administratif.",
    "structures.structure_name_forms": "Formes de nom qui désignent une structure dans une adresse.",
    "structures.perimeters": "Ensemble de structures, désigné par ses racines.",
    "structures.addresses": "Texte d'affiliation donné par une source pour une contribution source, une ligne par texte normalisé.",
    "structures.address_structures": "Rattachement d'une adresse à une structure : détecté par une forme de nom, ou saisi à la main.",
    "publishing.serials": "Publication en série : revue, collection d'ouvrages, recueil d'actes, média.",
    "publishing.monographs": "Livre ou volume d'actes.",
    "publishing.publishers": "Éditeur des documents, qui reçoit les frais de publication.",
    "publishing.publisher_name_forms": "Formes de nom normalisées qui désignent un éditeur.",
    "publishing.doi_prefixes": "Agence d'enregistrement d'un préfixe DOI et son titulaire : membre Crossref ou client DataCite.",
    "publishing.serial_doi_namespaces": "Espaces de noms DOI qui désignent une publication en série.",
    "publishing.apc_payments": "Paiement de frais de publication, importé d'un fichier.",
    "ops.config": "Réglages du pipeline : périmètres en service, années moissonnées…",
    "ref.place_name_forms": "Noms de pays, d'institutions et de villes, avec le pays désigné.",
}

_COLUMNS = {
    "sources.source_records.corrections": "Valeur d'origine de chaque métadonnée corrigée, avec sa règle de correction.",
    "sources.staging.last_seen_at": "Date du dernier moissonnage qui a renvoyé le document.",
    "sources.staging.disappeared_at": "Date de disparition du document de sa source.",
    "publications.publications.sources": "Sources qui décrivent la publication.",
    "publications.publications.container_title": "Titre du conteneur donné par une source sans série : nom du congrès d'une communication, titre du livre d'un chapitre.",
    "publications.publications.corrections": "Correction du type de document rejouée après l'arbitrage entre sources, avec le type arbitré et la règle de correction.",
    "publications.contributions.resolution_mode": "Mode de rattachement à la personne. Renseigné si et seulement si la personne l'est.",
    "publications.contributions.reference_position": "Position de l'auteur dans la liste d'auteurs la plus longue de la publication.",
    "publications.contributions.roles": "Union des rôles des contributions sources alignées.",
    "publications.subjects.usage_count": "Nombre de publications du sujet.",
    "publications.publication_subjects.source": "Source qui fournit le sujet.",
    "publications.publication_subjects.rejected": "Lien exclu des décomptes, conservé aux recalculs.",
    "persons.person_identifiers.source": "auto : identifiant lu par le pipeline ; manual : identifiant saisi par l'administration.",
    "persons.person_identifiers.status": "pending à l'entrée par le pipeline, puis confirmed ou rejected par l'administration. Seul l'import des ORCID authentifiés pose authenticated, statut définitif.",
    "persons.person_name_forms.status": "pending, confirmed ou rejected. Un rejet renvoie en redécision les contributions rattachées par la forme.",
    "structures.structure_name_forms.is_word_boundary": "La forme compte seulement entourée de caractères non alphabétiques.",
    "structures.structure_name_forms.requires_context_of": "La forme compte seulement si l'une de ces structures est aussi reconnue dans l'adresse.",
    "structures.structure_name_forms.is_excluding": "La forme empêche la reconnaissance de sa structure dans l'adresse qui la contient.",
    "structures.perimeters.root_structure_ids": "Structures racines du périmètre.",
    "structures.addresses.countries": "Pays retenus pour l'adresse, d'après ses pays candidats (address_country_candidates).",
    "structures.addresses.publication_count": "Nombre de publications dont un enregistrement source cite l'adresse.",
    "structures.address_structures.matched_form_id": "Forme de nom détectée. Vide pour un rattachement saisi à la main.",
    "structures.address_structures.is_confirmed": "Vide : en attente ; vrai : confirmé ; faux : rejeté par l'administration.",
    "publishing.serials.publisher_id": "Éditeur des publications les plus récentes de la publication en série (phase finalize).",
    "publishing.serial_doi_namespaces.share": "Part des DOI de l'espace de noms qui désignent la publication en série.",
    "publishing.doi_prefixes.publisher_id": "Titulaire du préfixe : membre Crossref ou client DataCite.",
}


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def upgrade() -> None:
    statements = [f"COMMENT ON TABLE {t} IS {_literal(c)};" for t, c in _TABLES.items()]
    statements += [f"COMMENT ON COLUMN {col} IS {_literal(c)};" for col, c in _COLUMNS.items()]
    op.execute("\n".join(statements))


def downgrade() -> None:
    statements = [f"COMMENT ON TABLE {t} IS NULL;" for t in _TABLES]
    statements += [f"COMMENT ON COLUMN {col} IS NULL;" for col in _COLUMNS]
    op.execute("\n".join(statements))

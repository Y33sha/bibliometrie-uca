"""Tests de caractérisation du service des structures : création, mise à jour et suppression des structures, de leurs relations, de leurs filiations et de leurs formes de nom."""

from datetime import date

import pytest
from sqlalchemy import text

from application.ports.repositories.structure_repository import (
    FiliationCreate,
    NameFormCreate,
    NameFormUpdate,
    RelationCreate,
    RelationUpdate,
    StructureCreate,
    StructureUpdate,
)
from domain.errors import ConflictError, NotFoundError, ValidationError
from domain.structures.filiations import FiliationType
from domain.structures.relations import StructureRelationType
from domain.structures.structure import StructureType
from infrastructure.read_models.structures.models import StructureOut
from interfaces.api.deps import structure_service
from tests.integration.helpers.structures import insert_perimeter


def _create_structure(*, service, structure_type, **fields):
    """Crée une structure par le service, et renvoie sa réponse d'API en dict."""
    row = service.create_structure(StructureCreate(type=structure_type, **fields))
    return StructureOut.model_validate(row).model_dump()


def _update_structure(structure_id, *, update, service):
    """Met à jour une structure par le service, et renvoie sa réponse d'API en dict."""
    row = service.update_structure(structure_id, update=update)
    return StructureOut.model_validate(row).model_dump()


def _create_name_form(*, service, **fields):
    """Crée une forme de nom par le service."""
    return service.create_name_form(NameFormCreate(**fields))


@pytest.fixture
def service(sa_sync_conn):
    return structure_service(sa_sync_conn)


# ── structures ────────────────────────────────────────────────────


class TestCreateStructure:
    def test_minimal(self, sa_sync_conn, service):
        row = _create_structure(
            code="UCA", name="Université", structure_type="universite", service=service
        )
        assert row["code"] == "UCA"
        assert row["name"] == "Université"
        assert row["type"] == "universite"
        assert row["acronym"] is None

    def test_hal_collection_normalized(self, sa_sync_conn, service):
        row = _create_structure(
            code="H1", name="H1", structure_type="labo", hal_collection=" limos ", service=service
        )
        assert row["hal_collection"] == "LIMOS"

    @pytest.mark.parametrize("vide", ["", "   "])
    def test_blank_identifiers_are_absent(self, sa_sync_conn, service, vide):
        row = _create_structure(
            code="B1",
            name="B1",
            structure_type="labo",
            ror_id=vide,
            hal_collection=vide,
            service=service,
        )
        assert (row["ror_id"], row["hal_collection"]) == (None, None)

    def test_hal_collection_invalid_raises(self, sa_sync_conn, service):
        with pytest.raises(ValidationError, match="hal_collection invalide : 'LAB X'"):
            _create_structure(
                code="H2", name="H2", structure_type="labo", hal_collection="LAB X", service=service
            )

    def test_with_api_ids(self, sa_sync_conn, service):
        row = _create_structure(
            code="TEST",
            name="Test",
            structure_type="labo",
            api_ids={"openalex": ["I1"], "wos": ["WOS_TEST"]},
            service=service,
        )
        assert row["api_ids"] == {"openalex": ["I1"], "wos": ["WOS_TEST"]}

    def test_api_ids_validated_and_coerced(self, sa_sync_conn, service):
        """Une chaîne seule pour une source devient une liste (`StructureApiIds`) ; les listes vides disparaissent."""
        row = _create_structure(
            code="T2",
            name="T2",
            structure_type="labo",
            api_ids={"openalex": "I1", "wos": []},
            service=service,
        )
        assert row["api_ids"] == {"openalex": ["I1"]}

    def test_api_ids_invalid_raises(self, sa_sync_conn, service):
        """Un identifiant non textuel est refusé par le repository ; `model_construct` contourne la validation du modèle."""
        create = StructureCreate.model_construct(
            code="T3", name="T3", type=StructureType.LABO, api_ids={"openalex": [123, 456]}
        )
        with pytest.raises(ValidationError, match="api_ids invalide"):
            service.create_structure(create)

    def test_ror_id_full_url_normalized_to_short(self, sa_sync_conn, service):
        """Une URL ROR complète est ramenée à l'identifiant court de 9 caractères (`RorId`)."""
        row = _create_structure(
            code="ROR1",
            name="Ror1",
            structure_type="labo",
            ror_id="https://ror.org/026tc4g97",
            service=service,
        )
        assert row["ror_id"] == "026tc4g97"

    def test_ror_id_invalid_raises(self, sa_sync_conn, service):
        with pytest.raises(ValidationError, match="ror_id invalide"):
            _create_structure(
                code="ROR2",
                name="Ror2",
                structure_type="labo",
                ror_id="pas-un-ror",
                service=service,
            )


class TestUpdateStructure:
    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            _update_structure(999999, update=StructureUpdate(name="X"), service=service)

    def test_raises_on_empty_fields(self, sa_sync_conn, service):
        row = _create_structure(code="X", name="X", structure_type="labo", service=service)
        with pytest.raises(ValidationError, match="Aucun champ"):
            _update_structure(row["id"], update=StructureUpdate(), service=service)

    def test_updates_fields(self, sa_sync_conn, service):
        row = _create_structure(code="X", name="Ancien", structure_type="labo", service=service)
        updated = _update_structure(
            row["id"],
            update=StructureUpdate(name="Nouveau", acronym="N"),
            service=service,
        )
        assert updated["name"] == "Nouveau"
        assert updated["acronym"] == "N"

    def test_updates_api_ids_replaces_dict(self, sa_sync_conn, service):
        row = _create_structure(
            code="X",
            name="X",
            structure_type="labo",
            api_ids={"openalex": ["OLD"]},
            service=service,
        )
        updated = _update_structure(
            row["id"], update=StructureUpdate(api_ids={"openalex": ["NEW"]}), service=service
        )
        assert updated["api_ids"] == {"openalex": ["NEW"]}

    def test_null_name_is_ignored(self, sa_sync_conn, service):
        """Le nom est obligatoire : `null` vaut champ non fourni."""
        row = _create_structure(code="X", name="Original", structure_type="labo", service=service)
        updated = _update_structure(
            row["id"],
            update=StructureUpdate(name=None, acronym="AC"),
            service=service,
        )
        assert updated["name"] == "Original"
        assert updated["acronym"] == "AC"

    def test_null_clears_optional_fields(self, sa_sync_conn, service):
        """Le formulaire envoie `null` pour un acronyme, un ROR ou une collection HAL vidés."""
        row = _create_structure(
            code="X",
            name="X",
            structure_type="labo",
            acronym="LB",
            ror_id="026tc4g97",
            hal_collection="LIMOS",
            service=service,
        )
        updated = _update_structure(
            row["id"],
            update=StructureUpdate(name="X", acronym=None, ror_id=None, hal_collection=None),
            service=service,
        )
        assert (updated["acronym"], updated["ror_id"], updated["hal_collection"]) == (
            None,
            None,
            None,
        )

    def test_ror_id_full_url_normalized_to_short(self, sa_sync_conn, service):
        """Éditer une structure avec un ROR en URL complète stocke l'identifiant court (`RorId`)."""
        row = _create_structure(
            code="X", name="X", structure_type="labo", ror_id="026tc4g97", service=service
        )
        updated = _update_structure(
            row["id"],
            update=StructureUpdate(acronym="X", ror_id="https://ror.org/026tc4g97"),
            service=service,
        )
        assert updated["ror_id"] == "026tc4g97"

    def test_ror_id_invalid_raises(self, sa_sync_conn, service):
        row = _create_structure(code="X", name="X", structure_type="labo", service=service)
        with pytest.raises(ValidationError, match="ror_id invalide"):
            _update_structure(
                row["id"], update=StructureUpdate(ror_id="pas-un-ror"), service=service
            )


class TestDeleteStructure:
    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            service.delete_structure(999999)

    def test_deletes_existing(self, sa_sync_conn, service):
        row = _create_structure(code="X", name="X", structure_type="labo", service=service)
        service.delete_structure(row["id"])
        result = sa_sync_conn.execute(
            text("SELECT id FROM structures WHERE id = :id"), {"id": row["id"]}
        )
        assert result.first() is None


# ── structure_relations ─────────────────────────────────────────


def _relation(service, parent, child, **fields):
    return service.create_relation(
        RelationCreate(parent_id=parent["id"], child_id=child["id"], **fields)
    )


class TestCreateRelation:
    def test_creates_a_principal_supervisor_by_default(self, sa_sync_conn, service):
        parent = _create_structure(
            code="P", name="Parent", structure_type="universite", service=service
        )
        child = _create_structure(code="C", name="Child", structure_type="labo", service=service)
        rel = _relation(service, parent, child)
        assert rel["parent_id"] == parent["id"]
        assert rel["child_id"] == child["id"]
        assert rel["relation_type"] == "principal_supervisor"
        assert rel["start_date"] is rel["end_date"] is None

    def test_creates_a_dated_relation(self, sa_sync_conn, service):
        parent = _create_structure(code="P", name="P", structure_type="universite", service=service)
        child = _create_structure(code="C", name="C", structure_type="labo", service=service)
        rel = _relation(
            service,
            parent,
            child,
            relation_type=StructureRelationType.ASSOCIATE_SUPERVISOR,
            start_date=date(2027, 1, 1),
        )
        assert (rel["relation_type"], rel["start_date"]) == (
            "associate_supervisor",
            date(2027, 1, 1),
        )

    def test_conflict_on_existing_relation(self, sa_sync_conn, service):
        parent = _create_structure(code="P", name="P", structure_type="universite", service=service)
        child = _create_structure(code="C", name="C", structure_type="labo", service=service)
        _relation(service, parent, child)
        with pytest.raises(ConflictError):
            _relation(service, parent, child)

    def test_rejects_an_inverted_period(self, sa_sync_conn, service):
        parent = _create_structure(code="P", name="P", structure_type="universite", service=service)
        child = _create_structure(code="C", name="C", structure_type="labo", service=service)
        with pytest.raises(ValidationError, match="postérieur"):
            _relation(
                service, parent, child, start_date=date(2027, 1, 1), end_date=date(2026, 1, 1)
            )

    def test_rejects_self_reference(self, sa_sync_conn, service):
        s = _create_structure(code="S", name="S", structure_type="universite", service=service)
        with pytest.raises(ValidationError, match="Auto-référence"):
            _relation(service, s, s)

    def test_rejects_cycle(self, sa_sync_conn, service):
        """A → B existe : créer B → A lève une erreur de cycle."""
        a = _create_structure(code="A", name="A", structure_type="universite", service=service)
        b = _create_structure(code="B", name="B", structure_type="labo", service=service)
        _relation(service, a, b)
        with pytest.raises(ValidationError, match="Cycle"):
            _relation(service, b, a)

    def test_rejects_indirect_cycle(self, sa_sync_conn, service):
        """A → B → C existe : créer C → A lève une erreur de cycle."""
        a = _create_structure(code="A", name="A", structure_type="universite", service=service)
        b = _create_structure(code="B", name="B", structure_type="labo", service=service)
        c = _create_structure(code="C", name="C", structure_type="equipe", service=service)
        _relation(service, a, b)
        _relation(service, b, c)
        with pytest.raises(ValidationError, match="Cycle"):
            _relation(service, c, a)


class TestUpdateRelation:
    def test_updates_type_and_dates(self, sa_sync_conn, service):
        parent = _create_structure(code="P", name="P", structure_type="universite", service=service)
        child = _create_structure(code="C", name="C", structure_type="labo", service=service)
        rel = _relation(service, parent, child, start_date=date(2020, 1, 1))
        updated = service.update_relation(
            rel["id"],
            RelationUpdate(relation_type=StructureRelationType.PARTICIPANT, start_date=None),
        )
        assert (updated["relation_type"], updated["start_date"]) == ("participant", None)

    def test_rejects_an_end_before_the_start_in_place(self, sa_sync_conn, service):
        parent = _create_structure(code="P", name="P", structure_type="universite", service=service)
        child = _create_structure(code="C", name="C", structure_type="labo", service=service)
        rel = _relation(service, parent, child, start_date=date(2027, 1, 1))
        with pytest.raises(ValidationError, match="postérieur"):
            service.update_relation(rel["id"], RelationUpdate(end_date=date(2026, 12, 31)))

    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            service.update_relation(999999, RelationUpdate(end_date=date(2026, 12, 31)))


class TestDeleteRelation:
    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            service.delete_relation(999999)

    def test_deletes_existing(self, sa_sync_conn, service):
        parent = _create_structure(code="P", name="P", structure_type="universite", service=service)
        child = _create_structure(code="C", name="C", structure_type="labo", service=service)
        rel = _relation(service, parent, child)
        service.delete_relation(rel["id"])
        result = sa_sync_conn.execute(
            text("SELECT id FROM structure_relations WHERE id = :id"), {"id": rel["id"]}
        )
        assert result.first() is None


# ── structure_filiations ────────────────────────────────────────


class TestCreateFiliation:
    def test_merger_closes_the_origin_and_opens_the_successor(self, sa_sync_conn, service):
        old = _create_structure(code="OLD", name="OLD", structure_type="labo", service=service)
        new = _create_structure(code="NEW", name="NEW", structure_type="labo", service=service)
        service.create_filiation(
            FiliationCreate(
                origin_id=old["id"], successor_id=new["id"], effective_date=date(2027, 1, 1)
            )
        )
        validity = {
            r.code: (r.start_date, r.end_date)
            for r in sa_sync_conn.execute(
                text(
                    "SELECT code, start_date, end_date FROM structures WHERE code IN ('OLD', 'NEW')"
                )
            )
        }
        assert validity == {"OLD": (None, date(2026, 12, 31)), "NEW": (date(2027, 1, 1), None)}

    def test_integration_keeps_the_successor_open(self, sa_sync_conn, service):
        team = _create_structure(code="T", name="T", structure_type="labo", service=service)
        host = _create_structure(
            code="H", name="H", structure_type="labo", start_date=date(2010, 1, 1), service=service
        )
        service.create_filiation(
            FiliationCreate(
                origin_id=team["id"],
                successor_id=host["id"],
                filiation_type=FiliationType.INTEGRATION,
                effective_date=date(2027, 1, 1),
            )
        )
        start = sa_sync_conn.execute(
            text("SELECT start_date FROM structures WHERE id = :id"), {"id": host["id"]}
        ).scalar_one()
        assert start == date(2010, 1, 1)

    def test_rejects_a_different_closing_date_in_place(self, sa_sync_conn, service):
        old = _create_structure(
            code="OLD",
            name="OLD",
            structure_type="labo",
            end_date=date(2025, 6, 30),
            service=service,
        )
        new = _create_structure(code="NEW", name="NEW", structure_type="labo", service=service)
        with pytest.raises(ValidationError, match="fermée le 2025-06-30"):
            service.create_filiation(
                FiliationCreate(
                    origin_id=old["id"], successor_id=new["id"], effective_date=date(2027, 1, 1)
                )
            )

    def test_conflict_on_existing_filiation(self, sa_sync_conn, service):
        old = _create_structure(code="OLD", name="OLD", structure_type="labo", service=service)
        new = _create_structure(code="NEW", name="NEW", structure_type="labo", service=service)
        create = FiliationCreate(
            origin_id=old["id"], successor_id=new["id"], effective_date=date(2027, 1, 1)
        )
        service.create_filiation(create)
        with pytest.raises(ConflictError):
            service.create_filiation(create)


class TestDeleteFiliation:
    def test_keeps_the_dates(self, sa_sync_conn, service):
        old = _create_structure(code="OLD", name="OLD", structure_type="labo", service=service)
        new = _create_structure(code="NEW", name="NEW", structure_type="labo", service=service)
        filiation = service.create_filiation(
            FiliationCreate(
                origin_id=old["id"], successor_id=new["id"], effective_date=date(2027, 1, 1)
            )
        )
        service.delete_filiation(filiation["id"])
        end = sa_sync_conn.execute(
            text("SELECT end_date FROM structures WHERE id = :id"), {"id": old["id"]}
        ).scalar_one()
        assert end == date(2026, 12, 31)

    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            service.delete_filiation(999999)


class TestStructureValidity:
    def test_rejects_an_inverted_period(self, sa_sync_conn, service):
        s = _create_structure(
            code="S", name="S", structure_type="labo", start_date=date(2027, 1, 1), service=service
        )
        with pytest.raises(ValidationError, match="postérieur"):
            service.update_structure(s["id"], StructureUpdate(end_date=date(2026, 12, 31)))

    def test_closing_updates_the_perimeter(self, sa_sync_conn, service):
        """Une date de fin borne l'intervalle de la structure dans le périmètre."""
        root = _create_structure(code="R", name="R", structure_type="universite", service=service)
        lab = _create_structure(code="L", name="L", structure_type="labo", service=service)
        _relation(service, root, lab)
        insert_perimeter(sa_sync_conn, "ps_validity", root_structure_ids=[root["id"]])
        service.update_structure(lab["id"], StructureUpdate(end_date=date(2026, 12, 31)))
        validity = sa_sync_conn.execute(
            text("SELECT upper(validity) FROM perimeter_structures WHERE structure_id = :id"),
            {"id": lab["id"]},
        ).scalar_one()
        assert validity == date(2027, 1, 1)


# ── structure_name_forms ──────────────────────────────────────────


class TestCreateNameForm:
    def test_creates_with_normalization(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(structure_id=s["id"], form_text="École UCA", service=service)
        # Le texte de la forme est normalisé.
        assert form["form_text"] == "ecole uca"
        assert form["is_word_boundary"] is False
        assert form["is_excluding"] is False

    def test_creates_with_context(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(
            structure_id=s["id"],
            form_text="U999",
            is_word_boundary=True,
            requires_context_of=[s["id"]],
            service=service,
        )
        assert form["is_word_boundary"] is True
        assert form["requires_context_of"] == [s["id"]]

    def test_forces_word_boundary_for_short_form(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        # Une forme normalisée courte (6 caractères au plus) exige une frontière de mot.
        form = _create_name_form(structure_id=s["id"], form_text="INRAE", service=service)
        assert form["form_text"] == "inrae"
        assert form["is_word_boundary"] is True


class TestUpdateNameForm:
    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            service.update_name_form(999999, update=NameFormUpdate(form_text="x"))

    def test_raises_on_empty_fields(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(structure_id=s["id"], form_text="x", service=service)
        with pytest.raises(ValidationError):
            service.update_name_form(form["id"], update=NameFormUpdate())

    def test_updates_form_text_with_normalization(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(structure_id=s["id"], form_text="old", service=service)
        updated = service.update_name_form(form["id"], update=NameFormUpdate(form_text="École NEW"))
        assert updated["form_text"] == "ecole new"

    def test_updates_flags(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(structure_id=s["id"], form_text="x", service=service)
        updated = service.update_name_form(
            form["id"], update=NameFormUpdate(is_word_boundary=True, is_excluding=True)
        )
        assert updated["is_word_boundary"] is True
        assert updated["is_excluding"] is True

    def test_forces_word_boundary_when_shortened(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(
            structure_id=s["id"], form_text="Institut Recherche", service=service
        )
        assert form["is_word_boundary"] is False  # forme longue
        updated = service.update_name_form(form["id"], update=NameFormUpdate(form_text="IGCNC"))
        assert updated["is_word_boundary"] is True  # raccourcie → forcé

    def test_forces_word_boundary_on_unchanged_short_form(self, sa_sync_conn, service):
        """Baisser `is_word_boundary` sur une forme courte sans changer son texte laisse la frontière de mot imposée : le forçage lit le texte en base quand la mise à jour ne le fournit pas."""
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(structure_id=s["id"], form_text="INRAE", service=service)
        assert form["is_word_boundary"] is True  # courte → forcé à la création
        updated = service.update_name_form(
            form["id"], update=NameFormUpdate(is_word_boundary=False)
        )
        assert updated["is_word_boundary"] is True


class TestDeleteNameForm:
    def test_raises_not_found(self, sa_sync_conn, service):
        with pytest.raises(NotFoundError):
            service.delete_name_form(999999)

    def test_deletes_existing(self, sa_sync_conn, service):
        s = _create_structure(code="X", name="X", structure_type="labo", service=service)
        form = _create_name_form(structure_id=s["id"], form_text="x", service=service)
        service.delete_name_form(form["id"])
        result = sa_sync_conn.execute(
            text("SELECT id FROM structure_name_forms WHERE id = :id"), {"id": form["id"]}
        )
        assert result.first() is None

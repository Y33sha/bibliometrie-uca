"""Tests de caractérisation du router des structures.

Couvre :
- GET /api/structures (liste, filtres)
- GET /api/structures/{id} (fiche, 404)
- POST/PUT/DELETE /api/structures (écritures, authentification requise)
- POST/PUT/DELETE /api/structures/relations et POST/DELETE /api/structures/filiations (authentification requise)
- GET/POST/PUT/DELETE /api/structures/name-forms (formes de nom, authentification requise)
"""

import json

from tests.integration.helpers.db import owner_pool
from tests.integration.helpers.seeds import (
    seed_structure,
    seed_structure_name_form,
    seed_tutelle,
    uniq,
)

# ── GET /api/structures (liste) ─────────────────────────────────


class TestListStructures:
    def test_paginated_response(self, client):
        r = client.get("/api/structures", params={"page": 1, "per_page": 10})
        assert r.status_code == 200
        body = r.json()
        assert isinstance(body["structures"], list)
        assert {"total", "page", "per_page", "pages"} <= body.keys()

    def test_filter_by_type(self, client):
        seed_structure(type_="labo")
        r = client.get("/api/structures", params={"structure_type": "labo"})
        assert r.status_code == 200
        assert all(s["type"] == "labo" for s in r.json()["structures"])

    def test_filter_by_search(self, client):
        code = uniq("FINDME")
        seed_structure(code=code)
        r = client.get("/api/structures", params={"search": code})
        assert r.status_code == 200
        assert any(s["code"] == code for s in r.json()["structures"])

    def test_combined_filters(self, client):
        r = client.get(
            "/api/structures",
            params={"structure_type": "labo", "search": "abc", "perimeter_id": "1,none"},
        )
        assert r.status_code == 200

    def test_rejects_type_outside_the_vocabulary(self, client):
        r = client.get("/api/structures", params={"structure_type": "nimportequoi"})
        assert r.status_code == 422
        assert "nimportequoi" in r.json()["detail"]

    def test_rejects_a_non_integer_perimeter(self, client):
        r = client.get("/api/structures", params={"perimeter_id": "abc"})
        assert r.status_code == 422

    def test_rejects_an_unknown_sort(self, client):
        assert client.get("/api/structures", params={"sort": "code_asc"}).status_code == 422


class TestAllStructures:
    def test_lists_every_structure(self, client):
        code = uniq("ALL")
        seed_structure(code=code)
        r = client.get("/api/structures/all")
        assert r.status_code == 200
        assert any(s["code"] == code for s in r.json())


class TestStructuresFacets:
    def test_ok(self, client):
        r = client.get("/api/structures/facets", params={"structure_type": "labo"})
        assert r.status_code == 200
        body = r.json()
        assert {"types", "tutelles", "perimeters"} == body.keys()
        assert body["perimeters"][-1]["value"] == "none"


class TestExportStructures:
    def test_downloads_a_csv(self, client):
        code = uniq("CSV")
        seed_structure(code=code, name="Structure exportée")
        r = client.get("/api/structures/export.csv", params={"search": code})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/csv")
        assert r.text.startswith("﻿")
        assert "Structure exportée" in r.text


# ── GET /api/structures/{id} ────────────────────────────────────


class TestGetStructure:
    def test_404(self, client):
        r = client.get("/api/structures/999999999")
        assert r.status_code == 404

    def test_ok_minimal(self, client):
        sid = seed_structure()
        r = client.get(f"/api/structures/{sid}")
        assert r.status_code == 200
        body = r.json()
        assert body["structure"]["id"] == sid
        assert body["parents"] == []
        assert body["children"] == []
        assert body["forms"] == []

    def test_ok_with_relations_and_forms(self, client):
        parent = seed_structure(type_="universite")
        child = seed_structure(type_="labo")
        seed_tutelle(parent, child_id=child)
        seed_structure_name_form(child, uniq("FormA"))
        seed_structure_name_form(child, uniq("FormB"))

        r = client.get(f"/api/structures/{child}")
        assert r.status_code == 200
        body = r.json()
        assert len(body["parents"]) == 1
        assert body["parents"][0]["id"] == parent
        assert len(body["forms"]) == 2

        r2 = client.get(f"/api/structures/{parent}")
        assert r2.status_code == 200
        assert len(r2.json()["children"]) == 1


# ── POST/PUT/DELETE /api/structures ─────────────────────────────


class TestCreateStructure:
    def test_requires_admin(self, client):
        r = client.post(
            "/api/structures",
            json={"code": "X", "name": "X", "type": "labo"},
        )
        assert r.status_code == 401

    def test_ok(self, auth_client):
        code = uniq("CREATE")
        r = auth_client.post(
            "/api/structures",
            json={
                "code": code,
                "name": "Nouvelle",
                "type": "labo",
                "acronym": "NOV",
                "ror_id": "02scfj030",
                "rnsr_ids": ["200810760R", " "],
                "hal_collection": "COLL",
                "api_ids": {"openalex": "I1"},
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["code"] == code
        assert body["type"] == "labo"
        assert body["rnsr_ids"] == ["200810760R"]

    def test_conflict_when_ror_id_already_used(self, auth_client):
        payload = {"name": "Doublon", "type": "labo", "ror_id": "03rth4p18"}
        first = auth_client.post("/api/structures", json={**payload, "code": uniq("ROR_A")})
        assert first.status_code == 200
        r = auth_client.post("/api/structures", json={**payload, "code": uniq("ROR_B")})
        assert r.status_code == 409

    def test_create_visible_immediately(self, auth_client):
        # La requête est committée avant l'envoi de la réponse : la structure est lisible depuis une connexion indépendante.
        code = uniq("READBACK")
        r = auth_client.post(
            "/api/structures",
            json={"code": code, "name": "Readback", "type": "labo"},
        )
        assert r.status_code == 200
        with owner_pool() as cur:
            cur.execute("SELECT id FROM structures WHERE code = %s", (code,))
            assert cur.fetchone() is not None


class TestUpdateStructure:
    def test_requires_admin(self, client):
        r = client.put("/api/structures/1", json={"name": "Y"})
        assert r.status_code == 401

    def test_404(self, auth_client):
        r = auth_client.put("/api/structures/999999999", json={"name": "Z"})
        assert r.status_code == 404

    def test_ok(self, auth_client):
        sid = seed_structure()
        r = auth_client.put(
            f"/api/structures/{sid}",
            json={"name": "Renommée", "acronym": "REN"},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Renommée"


class TestDeleteStructure:
    def test_requires_admin(self, client):
        r = client.delete("/api/structures/1")
        assert r.status_code == 401

    def test_404(self, auth_client):
        r = auth_client.delete("/api/structures/999999999")
        assert r.status_code == 404

    def test_ok(self, auth_client):
        sid = seed_structure()
        r = auth_client.delete(f"/api/structures/{sid}")
        assert r.status_code == 200
        assert r.json()["deleted"] is True

    def test_audit_keeps_a_snapshot(self, auth_client):
        """L'événement d'audit garde ce que la cascade emporte."""
        parent = seed_structure(type_="universite")
        sid = seed_structure(type_="labo")
        seed_tutelle(parent, child_id=sid)
        form = uniq("Forme")
        seed_structure_name_form(sid, form)

        assert auth_client.delete(f"/api/structures/{sid}").status_code == 200

        with owner_pool() as cur:
            cur.execute(
                "SELECT payload::text AS payload FROM audit_log"
                " WHERE event_type = 'structure.deleted' AND entity_id = %s",
                (sid,),
            )
            payload = json.loads(cur.fetchone()["payload"])
        assert payload["structure"]["id"] == sid
        assert [f["form_text"] for f in payload["name_forms"]] == [form]
        assert [(r["parent_id"], r["relation_type"]) for r in payload["parent_relations"]] == [
            (parent, "principal_supervisor")
        ]
        assert payload["child_relations"] == payload["filiations"] == []
        assert payload["confirmed_address_ids"] == []


class TestDeletionImpact:
    def test_404(self, client):
        r = client.get("/api/structures/999999999/deletion-impact")
        assert r.status_code == 404

    def test_counts_what_deletion_removes(self, client):
        parent = seed_structure(type_="universite")
        sid = seed_structure(type_="labo")
        seed_tutelle(parent, child_id=sid)
        seed_structure_name_form(sid, uniq("Forme"))

        r = client.get(f"/api/structures/{sid}/deletion-impact")

        assert r.status_code == 200
        assert r.json() == {
            "name_forms": 1,
            "relations": 1,
            "filiations": 0,
            "confirmed_links": 0,
            "rejected_links": 0,
            "perimeter_codes": [],
        }


# ── Relations entre structures ──────────────────────────────────


class TestCreateRelation:
    def test_requires_admin(self, client):
        r = client.post(
            "/api/structures/relations",
            json={"parent_id": 1, "child_id": 2},
        )
        assert r.status_code == 401

    def test_ok(self, auth_client):
        parent = seed_structure(type_="universite")
        child = seed_structure(type_="labo")
        r = auth_client.post(
            "/api/structures/relations",
            json={
                "parent_id": parent,
                "child_id": child,
                "relation_type": "associate_supervisor",
                "start_date": "2027-01-01",
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert (body["relation_type"], body["start_date"], body["end_date"]) == (
            "associate_supervisor",
            "2027-01-01",
            None,
        )

    def test_duplicate_conflict(self, auth_client):
        parent = seed_structure(type_="universite")
        child = seed_structure(type_="labo")
        seed_tutelle(parent, child_id=child)
        r = auth_client.post(
            "/api/structures/relations",
            json={"parent_id": parent, "child_id": child},
        )
        assert r.status_code == 409

    def test_conflict_when_a_structure_is_missing(self, auth_client):
        """`parent_id` inexistant : la violation de clé étrangère renvoie 409."""
        child = seed_structure(type_="labo")
        r = auth_client.post(
            "/api/structures/relations",
            json={"parent_id": 999999999, "child_id": child},
        )
        assert r.status_code == 409


class TestUpdateRelation:
    def test_ok(self, auth_client):
        parent = seed_structure(type_="universite")
        child = seed_structure(type_="labo")
        rid = seed_tutelle(parent, child_id=child)
        r = auth_client.put(f"/api/structures/relations/{rid}", json={"end_date": "2026-12-31"})
        assert r.status_code == 200
        assert r.json()["end_date"] == "2026-12-31"

    def test_404(self, auth_client):
        r = auth_client.put("/api/structures/relations/999999999", json={"end_date": "2026-12-31"})
        assert r.status_code == 404


class TestDeleteRelation:
    def test_requires_admin(self, client):
        r = client.delete("/api/structures/relations/1")
        assert r.status_code == 401

    def test_404(self, auth_client):
        r = auth_client.delete("/api/structures/relations/999999999")
        assert r.status_code == 404

    def test_ok(self, auth_client):
        parent = seed_structure(type_="universite")
        child = seed_structure(type_="labo")
        rid = seed_tutelle(parent, child_id=child)
        r = auth_client.delete(f"/api/structures/relations/{rid}")
        assert r.status_code == 200
        assert r.json()["deleted"] is True


# ── Filiations entre structures ─────────────────────────────────


class TestFiliations:
    def test_requires_admin(self, client):
        r = client.post(
            "/api/structures/filiations",
            json={"origin_id": 1, "successor_id": 2, "effective_date": "2027-01-01"},
        )
        assert r.status_code == 401

    def test_merger_dates_and_detail(self, auth_client, client):
        old = seed_structure(type_="labo")
        new = seed_structure(type_="labo")
        r = auth_client.post(
            "/api/structures/filiations",
            json={"origin_id": old, "successor_id": new, "effective_date": "2027-01-01"},
        )
        assert r.status_code == 200
        detail = client.get(f"/api/structures/{new}").json()
        assert detail["structure"]["start_date"] == "2027-01-01"
        assert [(p["id"], p["filiation_type"]) for p in detail["predecessors"]] == [(old, "merger")]
        assert client.get(f"/api/structures/{old}").json()["structure"]["end_date"] == "2026-12-31"

        r = auth_client.delete(f"/api/structures/filiations/{r.json()['id']}")
        assert r.status_code == 200

    def test_rejects_a_different_date_in_place(self, auth_client):
        old = seed_structure(type_="labo")
        new = seed_structure(type_="labo")
        auth_client.put(f"/api/structures/{old}", json={"end_date": "2025-06-30"})
        r = auth_client.post(
            "/api/structures/filiations",
            json={"origin_id": old, "successor_id": new, "effective_date": "2027-01-01"},
        )
        assert r.status_code == 422


# ── Formes de nom ───────────────────────────────────────────────


class TestGetNameForm:
    def test_404(self, client):
        r = client.get("/api/structures/name-forms/999999999")
        assert r.status_code == 404

    def test_ok(self, client):
        sid = seed_structure()
        fid = seed_structure_name_form(sid)
        r = client.get(f"/api/structures/name-forms/{fid}")
        assert r.status_code == 200
        assert r.json()["id"] == fid


class TestCreateNameForm:
    def test_requires_admin(self, client):
        r = client.post("/api/structures/name-forms", json={"structure_id": 1, "form_text": "X"})
        assert r.status_code == 401

    def test_ok(self, auth_client):
        sid = seed_structure()
        r = auth_client.post(
            "/api/structures/name-forms",
            json={
                "structure_id": sid,
                "form_text": uniq("F"),
                "is_word_boundary": True,
                "is_excluding": False,
            },
        )
        assert r.status_code == 200
        assert "id" in r.json()

    def test_with_requires_context(self, auth_client):
        sid = seed_structure()
        ctx = seed_structure()
        r = auth_client.post(
            "/api/structures/name-forms",
            json={
                "structure_id": sid,
                "form_text": uniq("Fctx"),
                "requires_context_of": [ctx],
            },
        )
        assert r.status_code == 200

    def test_conflict_when_structure_is_missing(self, auth_client):
        """`structure_id` inexistant : la violation de clé étrangère renvoie 409."""
        r = auth_client.post(
            "/api/structures/name-forms",
            json={"structure_id": 999999999, "form_text": uniq("Fghost")},
        )
        assert r.status_code == 409


class TestUpdateNameForm:
    def test_requires_admin(self, client):
        r = client.put("/api/structures/name-forms/1", json={"form_text": "Y"})
        assert r.status_code == 401

    def test_404(self, auth_client):
        r = auth_client.put("/api/structures/name-forms/999999999", json={"form_text": "Z"})
        assert r.status_code == 404

    def test_ok(self, auth_client):
        sid = seed_structure()
        fid = seed_structure_name_form(sid)
        r = auth_client.put(
            f"/api/structures/name-forms/{fid}",
            json={"form_text": uniq("UpF"), "is_excluding": True},
        )
        assert r.status_code == 200


class TestDeleteNameForm:
    def test_requires_admin(self, client):
        r = client.delete("/api/structures/name-forms/1")
        assert r.status_code == 401

    def test_404(self, auth_client):
        r = auth_client.delete("/api/structures/name-forms/999999999")
        assert r.status_code == 404

    def test_ok(self, auth_client):
        sid = seed_structure()
        fid = seed_structure_name_form(sid)
        r = auth_client.delete(f"/api/structures/name-forms/{fid}")
        assert r.status_code == 200
        assert r.json()["deleted"] is True

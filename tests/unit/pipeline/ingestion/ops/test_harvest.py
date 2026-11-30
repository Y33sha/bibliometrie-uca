"""Moissonnage OPS (`pipeline.ingestion.ops.harvest`) et décodage des réponses (`pipeline.ingestion.ops.api`)."""

import logging

import httpx2

from pipeline.ingestion.common.harvester import HarvestWindow
from pipeline.ingestion.ops import harvest as ops_harvest
from pipeline.ingestion.ops.api import (
    OVERLOAD_PAUSE,
    SEARCH_MAX,
    SEARCH_PAGE,
    OpsAuth,
    SearchHit,
    application_family_path,
    family_path,
    overload_refusal,
    publication_forms,
    search_page,
)
from pipeline.ingestion.ops.harvest import kept_hit, search_forms

_FORMS = frozenset(
    {"univ clermont auvergne", "universite clermont auvergne", "the univ of clermont auvergne"}
)


def test_graphies_minimales_seules_cherchees():
    """« the univ of clermont auvergne » contient tous les mots de « univ clermont auvergne »."""
    assert search_forms(_FORMS) == ["univ clermont auvergne", "universite clermont auvergne"]


def test_depassement_du_plafond_de_recherche_journalise(monkeypatch, caplog):
    """OPS refuse les rangs au-delà de `SEARCH_MAX` : le total réel est signalé."""
    monkeypatch.setattr(ops_harvest, "get_json", lambda *a, **k: {})
    monkeypatch.setattr(ops_harvest, "search_page", lambda body: (SEARCH_MAX + 1, [_hit(())]))
    harvester = ops_harvest.OpsHarvester(None, logging.getLogger("test_ops"), None)  # type: ignore[arg-type]
    with caplog.at_level(logging.WARNING):
        hits, total = harvester._search("univ clermont auvergne")
    assert (len(hits), total) == (SEARCH_MAX // SEARCH_PAGE, SEARCH_MAX + 1)
    assert [r.getMessage() for r in caplog.records] == [
        f"[OPS · univ clermont auvergne] {SEARCH_MAX + 1} résultats, seuls les {SEARCH_MAX} premiers sont accessibles"
    ]


def test_un_depassement_du_plafond_de_recherche_emet_un_signal(monkeypatch):
    """La phase passe en avertissement : des familles du déposant manquent au moissonnage."""
    harvester = ops_harvest.OpsHarvester(None, logging.getLogger("test_ops"), None)  # type: ignore[arg-type]
    monkeypatch.setattr(harvester, "_api_ids", lambda: ["univ clermont auvergne"])
    monkeypatch.setattr(harvester, "_years", lambda window: [2021])
    monkeypatch.setattr(harvester, "_search", lambda form: ([], SEARCH_MAX + 1))

    metrics = harvester.run(HarvestWindow())

    assert [(s["code"], s["message"]) for s in metrics.signals] == [
        (
            "harvest_incomplete",
            f"OPS univ clermont auvergne : 0 documents reçus sur {SEARCH_MAX + 1} annoncés",
        )
    ]


def test_famille_en_404_comptee_indisponible_et_signalee(monkeypatch, caplog):
    """La publication trouvée par la recherche existe : sa famille en 404 est indisponible, reportée au moissonnage suivant."""
    harvester = ops_harvest.OpsHarvester(None, logging.getLogger("test_ops"), None)  # type: ignore[arg-type]
    monkeypatch.setattr(harvester, "_api_ids", lambda: ["univ clermont auvergne"])
    monkeypatch.setattr(harvester, "_years", lambda window: [2021])
    monkeypatch.setattr(
        harvester, "_search", lambda form: ([_hit(("UNIV CLERMONT AUVERGNE [FR]",))], 1)
    )
    monkeypatch.setattr(ops_harvest, "get_json", lambda *a, **k: None)

    with caplog.at_level(logging.WARNING):
        metrics = harvester.run(HarvestWindow())

    assert metrics.errors == 1
    assert [(s["code"], s["message"]) for s in metrics.signals] == [
        ("harvest_incomplete", "OPS familles : 0 documents reçus sur 1 annoncés")
    ]
    assert [r.getMessage() for r in caplog.records] == [
        "  │  1 famille indisponible, reportée au prochain run"
    ]


def _hit(applicants: tuple[str, ...], dates: tuple[str, ...] = ("20210302",)) -> SearchHit:
    return SearchHit(
        family_id="1", publication="FR3120309", priority_dates=dates, applicants=applicants
    )


def test_publication_gardee_par_graphie_exacte_et_annee():
    years = frozenset({2021})
    assert kept_hit(_hit(("UNIV CLERMONT AUVERGNE [FR]",)), _FORMS, years)
    assert not kept_hit(_hit(("CLERMONT AUVERGNE INP [FR]",)), _FORMS, years)
    assert not kept_hit(_hit(("UNIV CLERMONT AUVERGNE [FR]",), ("20150101",)), _FORMS, years)
    assert kept_hit(_hit(("UNIV CLERMONT AUVERGNE [FR]",), ()), _FORMS, years)


def test_page_de_recherche_a_un_seul_resultat():
    """OPS écrit un résultat seul sous forme d'objet, sans liste."""
    body = {
        "ops:world-patent-data": {
            "ops:biblio-search": {
                "@total-result-count": "1",
                "ops:search-result": {
                    "exchange-documents": {
                        "exchange-document": {
                            "@family-id": "57137175",
                            "@country": "FR",
                            "@doc-number": "3055338",
                            "bibliographic-data": {
                                "priority-claims": {
                                    "priority-claim": {"document-id": {"date": {"$": "20160901"}}}
                                },
                                "parties": {
                                    "applicants": {
                                        "applicant": {
                                            "applicant-name": {
                                                "name": {"$": "UNIVERSITE CLERMONT AUVERGNE"}
                                            }
                                        }
                                    }
                                },
                            },
                        }
                    }
                },
            }
        }
    }
    total, hits = search_page(body)
    assert total == 1
    assert hits == [
        SearchHit("57137175", "FR3055338", ("20160901",), ("UNIVERSITE CLERMONT AUVERGNE",))
    ]


def _response(
    status: int, text: str = "", headers: dict[str, str] | None = None
) -> httpx2.Response:
    return httpx2.Response(
        status, text=text, headers=headers, request=httpx2.Request("GET", "https://ops.epo.org/3.2")
    )


def test_refus_pour_surcharge_reconnu():
    overloaded = _response(
        403,
        "<code>CLIENT.RobotDetected</code>",
        {"X-Throttling-Control": "overloaded (search=black:0)"},
    )
    assert overload_refusal(overloaded) == (OVERLOAD_PAUSE, "service saturé (feu noir)")
    assert overload_refusal(_response(403, "<code>CLIENT.InvalidQuery</code>")) is None
    assert overload_refusal(_response(404, "SERVER.EntityNotFound")) is None


def test_jeton_demande_joint_puis_renouvele_sur_refus_401():
    auth = OpsAuth()
    request = httpx2.Request("GET", "https://ops.epo.org/3.2/rest-services/x")
    flow = auth.auth_flow(request)
    assert next(flow).url.path == "/3.2/auth/accesstoken"
    token = httpx2.Response(200, json={"access_token": "t1", "expires_in": "1199"})
    assert flow.send(token).headers["Authorization"] == "Bearer t1"
    assert flow.send(_response(401)).url.path == "/3.2/auth/accesstoken"
    renewed = httpx2.Response(200, json={"access_token": "t2", "expires_in": "1199"})
    assert flow.send(renewed).headers["Authorization"] == "Bearer t2"


def test_famille_d_une_publication_au_format_docdb():
    assert family_path("ES2880413") == "/rest-services/family/publication/docdb/ES.2880413/biblio"
    assert publication_forms("US2024211607") == ["US20240211607", "US2024211607"]
    assert publication_forms("US11198814") == ["US11198814"]


def test_famille_d_une_demande_au_format_docdb():
    assert application_family_path("EP20166388") == (
        "/rest-services/family/application/docdb/EP.20166388/biblio"
    )
    assert application_family_path("WO2017071490") is None

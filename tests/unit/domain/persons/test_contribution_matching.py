"""Tests de la décision de rattachement d'une contribution à une personne."""

from domain.contributions.contribution_roles import ContributionRole
from domain.normalize import normalize_text
from domain.persons.contribution_matching import (
    AlignedContribution,
    AlignedSourceContribution,
    ContributionDecision,
    ContributionMatchReason,
    ContributionOutcome,
    ContributionSkipReason,
    PersonIndex,
    decide_contribution,
    founding_name,
    settle_publication,
)
from domain.persons.contributor_name import ContributorName
from domain.persons.name_forms import compute_person_name_forms
from domain.persons.source_contribution_matching import IdentifiedPerson, Namesake

_ORCID = "0000-0002-1825-0097"
_IDREF = "123456789"


def _member(raw, source="hal", identifiers=None, pinned=None):
    return AlignedSourceContribution(
        source=source,
        name=ContributorName(raw=raw),
        identifiers=identifiers or {},
        pinned_person_id=pinned,
    )


def _decide(
    members,
    index,
    rejected_person_ids=frozenset(),
    *,
    in_perimeter=True,
    roles=(),
    publication_only_evidence=False,
):
    """Décide la contribution formée de `members`, du périmètre par défaut."""
    return decide_contribution(
        AlignedContribution(tuple(members), in_perimeter, roles, publication_only_evidence),
        index,
        rejected_person_ids,
    )


def _index(persons=(), orcid=None, idref=None, pending=frozenset(), anchored=frozenset()):
    """Construit l'index des personnes `(person_id, nom, prénom)`, avec des attributions d'identifiants `{valeur: person_id}`, confirmées sauf les valeurs de `pending`. `anchored` désigne les personnes ancrées."""
    by_id = {p[0]: p for p in persons}
    name_forms: dict[str, list[int]] = {}
    namesakes: dict[str, list[Namesake]] = {}
    for person_id, last, first in persons:
        for form in compute_person_name_forms(last, first):
            name_forms.setdefault(form, []).append(person_id)
        namesakes.setdefault(normalize_text(last), []).append(Namesake(person_id, last, first))

    def identified(attributions):
        return {
            value: IdentifiedPerson(
                pid,
                normalize_text(by_id[pid][1]),
                normalize_text(by_id[pid][2]),
                human_attribution=value not in pending,
            )
            for value, pid in (attributions or {}).items()
        }

    return PersonIndex(
        identifiers={"orcid": identified(orcid), "idref": identified(idref)},
        name_forms=name_forms,
        name_form_status={},
        namesakes=namesakes,
        anchored=frozenset(anchored),
    )


def test_un_epinglage_l_emporte():
    index = _index([(1, "Martin", "Jean"), (2, "Martin", "Paul")], orcid={_ORCID: 2})
    members = [
        _member("Jean Martin", pinned=1),
        _member("J. Martin", "crossref", {"orcid": _ORCID}),
    ]

    decision = _decide(members, index)

    assert (decision.outcome, decision.person_id, decision.reason) == (
        ContributionOutcome.MATCH,
        1,
        ContributionMatchReason.MANUAL,
    )


def test_deux_epinglages_differents_laissent_le_groupe_sans_personne():
    members = [_member("Jean Martin", pinned=1), _member("J. Martin", "openalex", pinned=2)]

    assert _decide(members, _index()).reason == ContributionSkipReason.PIN_CONFLICT


def test_un_identifiant_d_une_contribution_source_rattache_toute_la_contribution():
    index = _index([(1, "Martin", "Jean")], idref={_IDREF: 1})
    members = [_member("Jean Martin", "scanr", {"idref": _IDREF}), _member("J. Martin", "openalex")]

    decision = _decide(members, index)

    assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.IDREF)


def test_deux_identifiants_de_deux_personnes_laissent_le_groupe_sans_personne():
    index = _index(
        [(1, "Martin", "Jean"), (2, "Martin", "Jeanne")], orcid={_ORCID: 1}, idref={_IDREF: 2}
    )
    members = [
        _member("Jean Martin", "crossref", {"orcid": _ORCID}),
        _member("J. Martin", "scanr", {"idref": _IDREF}),
    ]

    assert _decide(members, index).reason == ContributionSkipReason.IDENTIFIER_CONFLICT


def test_deux_identifiants_d_une_contribution_source_sont_deux_candidats():
    """Une contribution source à l'ORCID de Jean et à l'IdRef de Jeanne, une autre à l'IdRef de Jean : l'intersection désigne Jean."""
    index = _index(
        [(1, "Martin", "Jean"), (2, "Martin", "Jeanne")],
        orcid={_ORCID: 1},
        idref={_IDREF: 2, "987654321": 1},
    )
    members = [
        _member("J. Martin", "hal", {"orcid": _ORCID, "idref": _IDREF}),
        _member("Jean Martin", "scanr", {"idref": "987654321"}),
    ]

    decision = _decide(members, index)

    assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.ORCID)


def test_deux_identifiants_d_une_seule_contribution_source_sans_autre_appui():
    index = _index(
        [(1, "Martin", "Jean"), (2, "Martin", "Jeanne")], orcid={_ORCID: 1}, idref={_IDREF: 2}
    )
    members = [_member("J. Martin", "hal", {"orcid": _ORCID, "idref": _IDREF})]

    assert _decide(members, index).reason == ContributionSkipReason.IDENTIFIER_CONFLICT


def test_l_orcid_d_une_source_sans_depot_par_l_auteur_est_ignore():
    index = _index([(1, "Martin", "Jean")], orcid={_ORCID: 1})
    members = [_member("Jean Martin", "wos", {"orcid": _ORCID})]

    assert (
        _decide(members, index, in_perimeter=False).reason
        == ContributionSkipReason.OUT_OF_PERIMETER
    )


def test_un_identifiant_confirme_rattache_hors_perimetre():
    index = _index([(1, "Martin", "Jean")], idref={_IDREF: 1})
    members = [_member("Jean Martin", "hal", {"idref": _IDREF})]

    decision = _decide(members, index, in_perimeter=False)

    assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.IDREF)


def test_un_identifiant_en_attente_ne_rattache_pas_hors_perimetre():
    index = _index([(1, "Martin", "Jean")], idref={_IDREF: 1}, pending={_IDREF})
    members = [_member("Jean Martin", "hal", {"idref": _IDREF})]

    assert (
        _decide(members, index, in_perimeter=False).reason
        == ContributionSkipReason.OUT_OF_PERIMETER
    )


def test_un_identifiant_en_attente_rattache_dans_le_perimetre():
    index = _index([(1, "Martin", "Jean")], idref={_IDREF: 1}, pending={_IDREF})
    members = [_member("Jean Martin", "hal", {"idref": _IDREF})]

    decision = _decide(members, index)

    assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.IDREF)


def test_un_identifiant_au_nom_incompatible_est_refuse():
    index = _index([(1, "Durand", "Claire")], orcid={_ORCID: 1})
    members = [_member("Jean Martin", "crossref", {"orcid": _ORCID})]

    decision = _decide(members, index)

    assert decision.outcome == ContributionOutcome.CREATE
    assert decision.refused == (("orcid", _ORCID),)


def test_une_personne_rejetee_pour_la_publication_est_ecartee():
    index = _index([(1, "Martin", "Jean")], orcid={_ORCID: 1})
    members = [_member("Jean Martin", "crossref", {"orcid": _ORCID})]

    decision = _decide(members, index, rejected_person_ids=frozenset({1}))

    assert decision.reason == ContributionSkipReason.ALL_CANDIDATES_REJECTED


def test_un_nom_seul_ne_rattache_pas_hors_perimetre():
    index = _index([(1, "Martin", "Jean")])
    members = [_member("Jean Martin")]

    assert (
        _decide(members, index, in_perimeter=False).reason
        == ContributionSkipReason.OUT_OF_PERIMETER
    )


def test_liste_d_adresses_le_nom_rattache_a_une_personne_ancree():
    """Hors du périmètre, dans une publication à indice de la publication seule, le nom rattache à une personne ancrée."""
    index = _index([(1, "Martin", "Jean")], anchored={1})

    decision = _decide(
        [_member("Jean Martin")], index, in_perimeter=False, publication_only_evidence=True
    )

    assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.NAME)


def test_liste_d_adresses_le_nom_ignore_une_personne_non_ancree():
    """Le nom ignore une personne sans fiche RH ni identifiant d'attribution humaine, et la contribution reste sans personne, sans création."""
    index = _index([(1, "Martin", "Jean"), (2, "Durand", "Claire")], anchored={2})

    for name in ("Jean Martin", "Paul Inconnu"):
        decision = _decide(
            [_member(name)], index, in_perimeter=False, publication_only_evidence=True
        )
        assert (decision.outcome, decision.reason) == (
            ContributionOutcome.SKIP,
            ContributionSkipReason.OUT_OF_PERIMETER,
        )


def test_liste_d_adresses_un_identifiant_en_attente_rattache():
    """Dans une publication à indice de la publication seule, un identifiant en attente rattache comme dans le périmètre."""
    index = _index([(1, "Martin", "Jean")], idref={_IDREF: 1}, pending={_IDREF})
    members = [_member("Jean Martin", "hal", {"idref": _IDREF})]

    decision = _decide(members, index, in_perimeter=False, publication_only_evidence=True)

    assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.IDREF)


def test_un_prenom_plein_tranche_l_ambiguite_d_une_initiale():
    index = _index([(1, "Martin", "Jean"), (2, "Martin", "Jacques")])
    members = [_member("J. Martin", "openalex"), _member("Jean Martin")]

    decision = _decide(members, index)

    assert (decision.outcome, decision.person_id) == (ContributionOutcome.MATCH, 1)


def test_deux_membres_qui_designent_deux_personnes_laissent_le_groupe_sans_personne():
    index = _index([(1, "Martin", "Jean"), (2, "Martin", "Jacques")])
    members = [_member("Jean Martin"), _member("Jacques Martin", "openalex")]

    assert _decide(members, index).reason == ContributionSkipReason.NAME_CONFLICT


def test_un_nom_univoque_hors_des_candidats_d_un_nom_ambigu_laisse_le_groupe_sans_personne():
    """« Christian Boyer » désigne Christian, « B. Boyer » Bertrand et Baptiste : l'intersection est vide."""
    index = _index([(1, "Boyer", "Christian"), (2, "Boyer", "Bertrand"), (3, "Boyer", "Baptiste")])
    members = [_member("Christian Boyer"), _member("B. Boyer", "openalex")]

    assert _decide(members, index).reason == ContributionSkipReason.NAME_CONFLICT


def test_deux_noms_ambigus_d_intersection_multiple():
    index = _index([(1, "Martin", "Jean"), (2, "Martin", "Jacques")])
    members = [_member("J. Martin"), _member("J. Martin", "openalex")]

    assert _decide(members, index).reason == ContributionSkipReason.AMBIGUOUS_NAME_FORM


def test_un_nom_ambigu_ne_cree_pas_de_personne():
    index = _index([(1, "Martin", "Jean"), (2, "Martin", "Jacques")])
    members = [_member("J. Martin")]

    assert _decide(members, index).reason == ContributionSkipReason.AMBIGUOUS_NAME_FORM


def test_un_nom_inconnu_du_perimetre_cree_une_personne():
    assert _decide([_member("Jean Martin")], _index()).outcome == ContributionOutcome.CREATE


def test_un_jury_de_these_ne_cree_pas_de_personne():
    decision = _decide(
        [_member("Jean Martin", "theses")], _index(), roles=(ContributionRole.RAPPORTEUR,)
    )

    assert decision.reason == ContributionSkipReason.CREATION_NOT_ALLOWED


def test_un_inventeur_est_rattache_a_une_personne_existante_sans_en_creer():
    """Une contribution de brevet a le seul rôle inventeur : son nom la rattache à une personne connue, et un nom inconnu la laisse sans personne."""
    roles = (ContributionRole.INVENTOR,)
    known = _index([(1, "Martin", "Jean")])

    assert _decide([_member("Jean Martin")], known, roles=roles).person_id == 1
    assert (
        _decide([_member("Paul Durand")], known, roles=roles).reason
        == ContributionSkipReason.CREATION_NOT_ALLOWED
    )


def test_une_personne_revient_au_groupe_le_mieux_appuye_de_la_publication():
    by_name = ContributionDecision(ContributionOutcome.MATCH, 1, ContributionMatchReason.NAME)
    by_orcid = ContributionDecision(ContributionOutcome.MATCH, 1, ContributionMatchReason.ORCID)
    other = ContributionDecision(ContributionOutcome.MATCH, 2, ContributionMatchReason.NAME)

    settled = settle_publication({10: (by_name, 6), 11: (by_orcid, 2), 12: (other, 1)})

    assert settled[11] == by_orcid
    assert settled[12] == other
    assert settled[10].reason == ContributionSkipReason.PERSON_IN_OTHER_CONTRIBUTION


def test_a_appui_egal_la_personne_revient_au_groupe_le_plus_fourni():
    decision = ContributionDecision(ContributionOutcome.MATCH, 1, ContributionMatchReason.NAME)

    settled = settle_publication({10: (decision, 1), 11: (decision, 6)})

    assert (settled[10].outcome, settled[11].outcome) == (
        ContributionOutcome.SKIP,
        ContributionOutcome.MATCH,
    )


def test_une_personne_deja_rattachee_dans_la_publication_n_est_pas_reprise():
    decision = ContributionDecision(ContributionOutcome.MATCH, 1, ContributionMatchReason.ORCID)

    settled = settle_publication({10: (decision, 3)}, taken=frozenset({1}))

    assert settled[10].reason == ContributionSkipReason.PERSON_IN_OTHER_CONTRIBUTION


class TestDecisionParLeNom:
    def test_le_rejet_d_une_homonyme_tranche(self):
        """Deux personnes de même nom, dont une rejetée pour la publication : la contribution est rattachée à l'autre."""
        index = _index([(1, "Martin", "Jean"), (2, "Martin", "Jean")])

        decision = _decide([_member("Jean Martin")], index, frozenset({2}))

        assert (decision.person_id, decision.reason) == (1, ContributionMatchReason.NAME)

    def test_homonymes_tous_rejetes(self):
        index = _index([(1, "Martin", "Jean"), (2, "Martin", "Jean")])

        decision = _decide([_member("Jean Martin")], index, frozenset({1, 2}))

        assert decision.reason == ContributionSkipReason.ALL_CANDIDATES_REJECTED

    def test_forme_inconnue_une_personne_aux_initiales_compatibles(self):
        decision = _decide([_member("Abdellah Martin")], _index([(1, "Martin", "A.")]))

        assert (decision.person_id, decision.reason) == (
            1,
            ContributionMatchReason.COMPATIBLE_NAME,
        )

    def test_forme_inconnue_personne_compatible_rejetee(self):
        decision = _decide(
            [_member("Abdellah Martin")], _index([(1, "Martin", "A.")]), frozenset({1})
        )

        assert decision.reason == ContributionSkipReason.ALL_CANDIDATES_REJECTED

    def test_une_forme_connue_l_emporte_sur_les_initiales_compatibles(self):
        index = _index([(7, "Martin", "Jean"), (1, "Martin", "J.")])

        decision = _decide([_member("Jean Martin")], index)

        assert (decision.person_id, decision.reason) == (7, ContributionMatchReason.NAME)


def _split_member(last, first, source):
    return AlignedSourceContribution(
        source=source,
        name=ContributorName(last_name=last, first_name=first),
        identifiers={},
    )


class TestFoundingName:
    def test_une_source_qui_separe_nom_et_prenom_l_emporte(self):
        members = [_member("Jean Martin", source="theses"), _split_member("Martin", "J.", "wos")]
        assert founding_name(members) == ("Martin", "J.")

    def test_un_prenom_complet_l_emporte_sur_une_initiale(self):
        members = [
            _split_member("Martin", "J.", "crossref"),
            _split_member("Martin", "Jean", "hal"),
        ]
        assert founding_name(members) == ("Martin", "Jean")

    def test_la_preseance_des_sources_departage_et_non_la_longueur_du_prenom(self):
        members = [
            _split_member("Martin", "Jean-Pierre", "hal"),
            _split_member("Martin", "Jean", "openalex"),
        ]
        assert founding_name(members) == ("Martin", "Jean")

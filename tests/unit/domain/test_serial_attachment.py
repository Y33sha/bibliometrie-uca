"""Règles de rattachement d'un enregistrement source à sa revue (`domain.serials.attachment`)."""

from domain.serials.attachment import (
    IssnlPlan,
    KnownIssn,
    KnownSerial,
    NewSerial,
    SerialAttachment,
    SeriesMention,
    TitledSerial,
    choose_issnl,
    effective_issnl,
    joined_issnl_serials,
    match_by_title,
    match_in_publication,
    notice_titles,
    openalex_issnls,
    plan_issnl_serials,
    plan_record_serials,
)


def test_issn_l_du_sudoc_puis_d_openalex_puis_l_issn_lui_meme():
    openalex = {"1476-4687": "0028-0836"}
    assert effective_issnl("1476-4687", "0028-0836", {}) == "0028-0836"
    assert effective_issnl("1476-4687", None, openalex) == "0028-0836"
    assert effective_issnl("1476-4687", None, {}) == "1476-4687"


def test_issn_l_d_openalex_le_plus_frequent():
    issnls = openalex_issnls(
        [
            ("0028-0836", ("1476-4687",)),
            ("0028-0836", ("1476-4687",)),
            ("9999-9999", ("1476-4687",)),
        ]
    )
    assert issnls == {"0028-0836": "0028-0836", "1476-4687": "0028-0836", "9999-9999": "9999-9999"}


def test_plan_les_issn_d_un_issn_l_partagent_sa_revue():
    plan = plan_issnl_serials(
        {"0028-0836": KnownIssn(None, 7), "1476-4687": KnownIssn("0028-0836", None)}, {}, {}, []
    )
    assert plan.issnl_of == {"0028-0836": "0028-0836", "1476-4687": "0028-0836"}
    assert plan.serial_of == {"0028-0836": 7}


def test_plan_un_issn_annule_prend_l_issn_l_de_l_issn_qui_l_annule():
    plan = plan_issnl_serials(
        {"1111-1111": KnownIssn(None, None), "2222-2222": KnownIssn("3333-3333", 5)},
        {"1111-1111": "2222-2222"},
        {"1111-1111": "9999-9999"},
        [],
    )
    assert plan.issnl_of["1111-1111"] == "3333-3333"


def test_plan_revue_la_plus_frequente_parmi_les_issn():
    issns = {
        "1111-1111": KnownIssn("4444-4444", 1),
        "2222-2222": KnownIssn("4444-4444", 2),
        "3333-3333": KnownIssn("4444-4444", 2),
    }
    assert plan_issnl_serials(issns, {}, {}, []).serial_of == {"4444-4444": 2}


def test_plan_une_revue_va_a_un_seul_issn_l():
    """La revue désignée par la ligne d'un ISSN-L lui revient ; l'autre ISSN-L, dont un ISSN la tient aussi, reçoit une revue à créer."""
    issns = {
        "1111-1111": KnownIssn(None, 9),
        "2222-2222": KnownIssn(None, 9),
    }
    plan = plan_issnl_serials(issns, {}, {}, [(("2222-2222",), "Revue B")])
    assert plan.serial_of == {
        "1111-1111": 9,
        "2222-2222": NewSerial("issnl:2222-2222", "Revue B"),
    }


def test_plan_revue_a_creer_au_titre_le_plus_frequent_de_ses_series():
    issns = {"1111-1111": KnownIssn(None, None)}
    series = [(("1111-1111",), "Revue"), (("1111-1111",), "Revue"), (("1111-1111",), "REVUE")]
    assert plan_issnl_serials(issns, {}, {}, series).serial_of == {
        "1111-1111": NewSerial("issnl:1111-1111", "Revue")
    }


def test_plan_revue_a_creer_au_titre_de_la_notice_sudoc_de_son_issn_l():
    """Cas réel : « Fortschritte der Kieferorthopädie », titre précédent cité par les articles du « Journal of Orofacial Orthopedics »."""
    issns = {"0015-816X": KnownIssn(None, None, "Fortschritte der Kieferorthopädie")}
    series = [(("0015-816X", "1434-5293"), "Journal of Orofacial Orthopedics")]
    assert plan_issnl_serials(issns, {}, {}, series).serial_of == {
        "0015-816X": NewSerial("issnl:0015-816X", "Fortschritte der Kieferorthopädie")
    }


def test_titre_de_notice_de_l_issn_l_puis_du_plus_petit_de_ses_issn():
    issns = {
        "2222-2222": KnownIssn("1111-1111", None, "Titre B"),
        "3333-3333": KnownIssn("1111-1111", None, "Titre C"),
        "4444-4444": KnownIssn("5555-5555", None, "Titre D"),
        "5555-5555": KnownIssn("5555-5555", None, "Titre L"),
    }
    issnl_of = {"2222-2222": "1111-1111", "3333-3333": "1111-1111", "4444-4444": "5555-5555"}
    assert notice_titles(issns, issnl_of) == {"1111-1111": "Titre B", "5555-5555": "Titre L"}


def test_plan_issn_l_sans_serie_ni_revue_sans_revue():
    issns = {"1111-1111": KnownIssn(None, None)}
    assert plan_issnl_serials(issns, {}, {}, [(("1111-1111",), None)]).serial_of == {}


_NATURE = KnownSerial("Nature", "nature", 10, "S137773608")
_JHEP = KnownSerial("Journal of High Energy Physics", "journal of high energy physics", None, None)
_SANS_ISSN = KnownSerial("Cahiers", "cahiers", None, None)
_SANS_ISSN_RECENTE = KnownSerial("Cahiers", "cahiers", None, None)
_SERIALS = {1: _NATURE, 2: _JHEP, 3: _SANS_ISSN, 4: _SANS_ISSN_RECENTE}
_ISSNL_PLAN = IssnlPlan(
    {"0028-0836": "0028-0836", "1029-8479": "1029-8479"}, {"0028-0836": 1, "1029-8479": 2}
)


def _mention(
    record_id, title, *, issns=(), openalex_id=None, publication_id=None, publisher_id=None
):
    return SeriesMention(record_id, publication_id, publisher_id, title, openalex_id, issns)


def test_plan_par_issn_puis_par_identifiant_openalex():
    attachment = plan_record_serials(
        [
            _mention(100, "Nature", issns=("0028-0836",)),
            _mention(101, "Nature (London)", openalex_id="S137773608"),
        ],
        _ISSNL_PLAN,
        _SERIALS,
        {},
    )
    assert attachment.serial_of == {100: 1, 101: 1}
    assert attachment.by_way == {"issn": 1, "openalex": 1}


def test_plan_par_titre_decision_puis_seule_revue_a_issn():
    attachment = plan_record_serials(
        [_mention(100, "NATURE"), _mention(101, "Cahiers")], _ISSNL_PLAN, _SERIALS, {"cahiers": 2}
    )
    assert attachment.serial_of == {100: 1, 101: 2}


def test_plan_titre_abrege_rejoint_la_revue_a_issn_de_sa_publication():
    mentions = [
        _mention(100, "Journal of High Energy Physics", issns=("1029-8479",), publication_id=7),
        _mention(101, "JHEP", publication_id=7),
    ]
    assert plan_record_serials(mentions, _ISSNL_PLAN, _SERIALS, {}).serial_of[101] == 2


def test_plan_titre_seul_rejoint_la_plus_ancienne_revue_sans_issn():
    attachment = plan_record_serials([_mention(100, "CAHIERS")], _ISSNL_PLAN, _SERIALS, {})
    assert attachment.serial_of == {100: 3}
    assert attachment.by_way == {"title": 1}


def test_plan_titre_seul_inconnu_cree_une_revue_sans_issn():
    """Les séries d'un même titre rejoignent une revue à créer, au titre le plus fréquent."""
    mentions = [_mention(100, "Revue X"), _mention(101, "Revue X"), _mention(102, "REVUE X")]
    attachment = plan_record_serials(mentions, _ISSNL_PLAN, _SERIALS, {})
    new = NewSerial("title:revue x", "Revue X")
    assert attachment.serial_of == {100: new, 101: new, 102: new}


def test_plan_serie_sans_titre_reste_sans_revue():
    attachment = plan_record_serials([_mention(100, None)], _ISSNL_PLAN, _SERIALS, {})
    assert attachment.serial_of == {100: None}
    assert attachment.by_way == {"unattached": 1}


def test_plan_revue_a_creer_d_un_issn_l_rattachee_par_issn_et_par_titre():
    new = NewSerial("issnl:2222-2222", "Revue B")
    plan = IssnlPlan({"2222-2222": "2222-2222"}, {"2222-2222": new})
    attachment = plan_record_serials(
        [_mention(100, None, issns=("2222-2222",)), _mention(101, "revue b")], plan, _SERIALS, {}
    )
    assert attachment.serial_of == {100: new, 101: new}


def test_plan_issn_l_indiscernibles_departages_par_l_identifiant_openalex():
    """Cas réel : « Probability and its applications », ancienne et nouvelle collection de même titre, réunies par OpenAlex sous la source de l'ancienne."""
    serials = {
        1: KnownSerial(
            "Probability and its applications", "probability and its applications", None, "S42"
        ),
        2: KnownSerial(
            "Probability and its applications", "probability and its applications", None, None
        ),
    }
    plan = IssnlPlan(
        {"1431-7028": "1431-7028", "2297-0398": "2297-0398"}, {"1431-7028": 1, "2297-0398": 2}
    )
    mention = _mention(
        100, "Probability and its applications", issns=("1431-7028", "2297-0398"), openalex_id="S42"
    )
    attachment = plan_record_serials([mention], plan, serials, {})
    assert attachment.serial_of == {100: 1}
    assert attachment.by_way == {"issn": 1}


def test_plan_issn_l_indiscernibles_departages_par_les_rattachements_par_issn():
    """Cas réel : WoS donne l'ISSN papier de LNAI et l'ISSN électronique de LNCS, sous le titre du volume d'actes."""
    serials = {
        1: KnownSerial(
            "Lecture notes in computer science", "lecture notes in computer science", None, None
        ),
        2: KnownSerial(
            "Lecture notes in artificial intelligence",
            "lecture notes in artificial intelligence",
            None,
            None,
        ),
    }
    plan = IssnlPlan(
        {"0302-9743": "0302-9743", "2945-9133": "2945-9133"}, {"0302-9743": 1, "2945-9133": 2}
    )
    mentions = [
        _mention(100, "Lecture notes in computer science", issns=("0302-9743",)),
        _mention(101, "FORMAL CONCEPT ANALYSIS, ICFCA 2023", issns=("2945-9133", "0302-9743")),
    ]
    assert plan_record_serials(mentions, plan, serials, {}).serial_of == {100: 1, 101: 1}


def test_plan_issn_l_indiscernibles_a_egalite_revue_existante_puis_ordre_des_issn_l():
    """Cas réel : les ISSN papier et électronique de « World geomorphological landscapes », pas encore reliés par leur ISSN-L, mènent chacun à une revue."""
    title = "World geomorphological landscapes"
    serials = {
        1: KnownSerial(title, title.lower(), None, None),
        2: KnownSerial(title, title.lower(), None, None),
    }
    both = IssnlPlan(
        {"2213-2090": "2213-2090", "2213-2104": "2213-2104"}, {"2213-2090": 1, "2213-2104": 2}
    )
    with_new = IssnlPlan(
        {"2213-2090": "2213-2090", "2213-2104": "2213-2104"},
        {"2213-2090": NewSerial("issnl:2213-2090", title), "2213-2104": 2},
    )
    mention = _mention(100, title, issns=("2213-2090", "2213-2104"))
    assert plan_record_serials([mention], both, serials, {}).serial_of == {100: 1}
    assert plan_record_serials([mention], with_new, serials, {}).serial_of == {100: 2}


def test_revue_a_creer_d_un_issn_l_gardee_si_un_enregistrement_source_la_rejoint():
    joined = NewSerial("issnl:1111-1111", "Revue A")
    unjoined = NewSerial("issnl:2222-2222", "Revue B")
    plan = IssnlPlan({}, {"1111-1111": joined, "2222-2222": unjoined, "3333-3333": 7})
    attachment = SerialAttachment(serial_of={100: joined, 101: 7})
    assert joined_issnl_serials(plan, attachment) == {"1111-1111": joined, "3333-3333": 7}


def test_un_seul_issn_l_l_emporte_d_office():
    assert choose_issnl(None, {"0028-0836": "Nature"}) == "0028-0836"


def test_plusieurs_issn_l_departages_par_le_titre():
    """Cas réel : un article donne l'ISSN de « BMC Family Practice » et celui de son titre suivant."""
    candidates = {"1471-2296": "BMC family practice", "2731-4553": "BMC primary care"}
    assert choose_issnl("BMC Family Practice", candidates) == "1471-2296"
    assert choose_issnl("Autre titre", candidates) is None
    assert choose_issnl(None, candidates) is None


def test_titre_identique_avant_titre_compatible():
    """Cas réel : un article donne l'ISSN d'« INRAE Productions Animales » et celui de son titre précédent."""
    candidates = {
        "2824-3633": "INRAE productions animales",
        "2273-774X": "INRA productions animales",
    }
    assert choose_issnl("INRAE Productions Animales", candidates) == "2824-3633"


def test_seule_revue_a_issn_d_un_titre_quel_que_soit_l_editeur():
    assert match_by_title(30, [TitledSerial(3, 10)]) == 3


def test_seule_revue_a_issn_de_titre_compatible_dans_la_publication():
    serials = {41: "Journal of High Energy Physics", 489: "Physics Letters B"}
    assert match_in_publication("JHEP", serials) == 41
    assert match_in_publication("Phys.Lett.B", serials) == 489
    assert match_in_publication("Nature", serials) is None
    assert match_in_publication(None, serials) is None


def test_editeur_departage_les_revues_a_issn_d_un_titre():
    serials = [TitledSerial(1, 10), TitledSerial(2, 20), TitledSerial(3, None)]
    assert match_by_title(10, serials) == 1
    assert match_by_title(None, serials) is None
    assert match_by_title(30, serials) is None

# Structures, périmètres et adresses

*À jour le 2026-11-30.*

Une structure est un établissement (université, école, CHU, organisme de recherche), une unité de recherche, une équipe, une plateforme, une fédération de recherche, un institut, un site ou un service. Un périmètre est un ensemble de structures, désigné par ses racines. Une adresse est le texte d'affiliation donné par une source pour une contribution source. Le pipeline reconnaît des structures dans les adresses, puis déduit l'appartenance des contributions sources au périmètre.

Schéma PostgreSQL `structures`.

## Structures

| Table | Contenu | Contrainte |
|---|---|---|
| `structures` | Code court (`cnrs`, `inserm`), nom, acronyme, type, dates de validité, identifiants [ROR](../glossaire.md#ror) et [RNSR](../glossaire.md#rnsr), collection HAL, identifiants dans les sources (`api_ids`) | Code unique, ROR unique |
| `structure_relations` | Relation datée d'une structure à une structure parente : [tutelle](../glossaire.md#tutelle) principale ou associée, établissement participant, hébergement, intégration, participation, appartenance, groupement | Le graphe des relations est sans cycle |
| `structure_filiations` | [Filiation](../glossaire.md#filiation) d'une structure vers une structure issue, avec sa date d'effet : fusion, succession, intégration, essaimage, éclatement | |
| `structure_heirs` (vue) | Héritières d'une structure fermée, de proche en proche : structures issues d'une succession, d'une intégration ou d'une fusion | |
| `structure_name_forms` | Formes de nom qui désignent la structure dans une adresse | Une forme de six caractères ou moins exige une frontière de mot |
| `idref_structures` | Structure d'un laboratoire partenaire de thèse, désigné par son PPN IdRef | |

Une structure est fermée après sa date de fin. Une date absente est une borne ouverte.

Les options `is_word_boundary`, `is_excluding` et `requires_context_of` règlent la [reconnaissance des formes de nom](../pipeline/03-perimetre.md#indices-de-périmètre) dans les adresses.

## Périmètres

| Table | Contenu | Contrainte |
|---|---|---|
| `perimeters` | Code, nom, structures racines (`root_structure_ids`) | Code unique |
| `perimeter_structures` | Racines du périmètre et leurs descendants par les relations qui étendent le périmètre, avec les intervalles de validité de chaque structure dans le périmètre | |

Les relations qui étendent le périmètre sont la tutelle principale, l'intégration, l'appartenance et le groupement (`domain/structures/relations.py`).

Deux clés de la [configuration](08-ref-et-ops.md) désignent les périmètres en service. `perimeter_extraction` désigne les structures interrogées au moissonnage et l'appartenance des contributions sources au périmètre. `perimeter_persons` désigne le périmètre de création des personnes.

## Adresses

| Table | Contenu | Contrainte |
|---|---|---|
| `addresses` | Texte brut et texte normalisé, origine du texte (`origin` : adresse brute, libellé HAL ou nom seul), pays retenus (`countries`), nombre de publications | Une adresse par texte normalisé |
| `address_structures` | Rattachement d'une adresse à une structure. `matched_form_id` : forme de nom détectée, vide pour un rattachement saisi à la main. `is_confirmed` : vide en attente, vrai si confirmé, faux si rejeté | Un rattachement par adresse et structure |
| `address_country_candidates` | Pays proposé pour une adresse par un moyen de détection : source, nom de pays, institution, ville, saisie manuelle | Un pays par adresse et par moyen |

Les contributions sources sont reliées à leurs adresses par `source_contribution_addresses` ([enregistrements sources](02-sources.md)).

## Écriture

**Administration :**

- Structures, relations, filiations et formes de nom (`application/services/structures.py`). Une suppression de structure, un changement de dates de validité, de relation ou de filiation recalcule `perimeter_structures`.
- Périmètres (`application/services/perimeters.py`). Une création ou une modification recalcule `perimeter_structures`. La suppression d'un périmètre désigné par la configuration est refusée.
- Rattachements des adresses et pays saisis à la main (`application/services/addresses.py`). Le périmètre des contributions sources, des contributions et des publications concernées est recalculé aussitôt. La vue `contribution_structures` est recalculée à l'exécution suivante de la phase `finalize`.

**Pipeline :**

- Le pipeline recalcule `perimeter_structures` en tête de la première phase du run qui la lit (`harvest` ou `affiliations`).
- La phase [`normalize`](../pipeline/02-moissonnage.md) crée les adresses et les pays qu'en donnent les sources.
- La phase [`affiliations`](../pipeline/03-perimetre.md) écrit l'origine des adresses sans origine, les rattachements détectés et `idref_structures`. Elle conserve les rattachements confirmés ou saisis à la main. Elle détecte et retient les pays des adresses.
- La phase `publications` compte les publications des adresses.

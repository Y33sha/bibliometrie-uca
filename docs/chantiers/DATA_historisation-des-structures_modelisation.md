# Historisation des structures — note de modélisation

Proposition soumise à arbitrage. Les notions et les noms suivent le cadre de référence des structures de la recherche (septembre 2025), socle de RNeST.

## Principes

- La reconnaissance des structures dans les adresses reste sans date. Une forme de nom désigne une structure, quelle que soit la date de la publication.
- La date intervient après la reconnaissance : validité de la structure, de ses relations, filiation.
- Une publication est rattachée à la structure reconnue dans son adresse, valide à sa date de publication. Les lectures rétrospectives passent par la filiation.
- La date de référence d'une publication est la date de publication de l'enregistrement source (`source_records.publication_date`), premier jour de la période pour une date à l'année ou au mois.

## Continuité d'une structure

Une structure reste la même au renouvellement du contrat, à un changement de statut, de nom ou de tutelles, comme dans le cadre RNeST. Une filiation seule crée ou ferme une structure : fusion, éclatement, essaimage, intégration, succession. HAL et le RNSR créent une structure ou un numéro par période de contrat : ces identifiants se rattachent tous à la même structure.

## Structures

| Colonne | Contenu |
|---|---|
| `start_date`, `end_date` | Validité de la structure. Une date absente est une borne ouverte. |
| `structure_type` | Typologie locale, ci-dessous |

L'état se déduit des dates : projet avant `start_date`, fermée après `end_date`, active sinon. Le cadre RNeST place l'état « en fermeture » entre la fin d'activité et la fermeture administrative. `end_date` est la fin d'activité.

Typologie et correspondance avec le cadre RNeST :

| `structure_type` | Exemples | Objet RNeST | Mission RNeST |
|---|---|---|---|
| `universite`, `ecole`, `chu`, `onr` | Établissements, organismes | Établissement | |
| `umr` | Unité mixte de recherche | Entité | Recherche |
| `ur` | Unité de recherche | Entité | Recherche |
| `uar` | Unité d'appui et de recherche | Entité | Recherche et services scientifiques, à confirmer |
| `federation` | Fédération de recherche | Entité | Recherche, à confirmer |
| `cir` | Centre international de recherche | À confirmer | |
| `equipe` | Équipe interne d'un laboratoire | Entité intégrée | Recherche |
| `plateforme` | Plateforme technologique | Entité | Services scientifiques |
| `institut` | Institut de l'université, institut d'un organisme | Structure intermédiaire | |
| `service` | Bibliothèque, direction | Entité | Services administratifs |
| `site` | Commune, campus | Hors du cadre | |

`umr` et `ur` remplacent `labo`, `institut` et `service` remplacent `admin`. La clé de configuration `laboratory_types` désigne les types lus comme laboratoires : `umr` et `ur`. Le départage des personnes, la détection des attributions suspectes, l'import des paiements APC et le rapport des structures lisent tous cette clé.

## Relations

`structure_relations` remplace `structure_parents` : structure, structure liée, type de relation, `start_date`, `end_date`.

| Type | Relation | Cadre RNeST | Étend le périmètre |
|---|---|---|---|
| `principal_supervisor` | Tutelle principale d'une entité | Rattachement, tutelle principale | Oui |
| `associate_supervisor` | Tutelle associée | Rattachement, tutelle associée | Non |
| `participant` | Établissement apportant des moyens | Rattachement, participant | Non |
| `host` | Établissement hébergeur | Hébergeur | Non |
| `integrated` | Entité composante d'une autre entité, au plus une : équipe ou plateforme d'un laboratoire | Intégrée | Oui |
| `participating` | Entité contribuant à une autre entité, avec ses propres tutelles : laboratoire dans une fédération | Participante | Non |
| `member` | Entité regroupée dans une structure intermédiaire : laboratoire dans un institut ; structure intermédiaire rattachée à un établissement | Absente des tableaux du cadre ; rattachement | Oui |

`perimeter_structures` devient la clôture des relations qui étendent le périmètre, avec ses intervalles de validité : intersection des validités des structures et des relations du chemin. Une structure a plusieurs intervalles quand ses relations changent.

## Filiation

`structure_filiations` : structure d'origine, structure issue, type, date d'effet.

| Type | Lignes | Origine | Structure issue |
|---|---|---|---|
| `succession` | A → B | Fermée la veille de la date d'effet | Ouverte à la date d'effet |
| `integration` | B → A | Fermée la veille de la date d'effet | Inchangée |
| `merger` | A → D, B → D | Fermées la veille de la date d'effet | Ouverte à la date d'effet |
| `spin_off` | A → B | Inchangée | Ouverte à la date d'effet |
| `split` | A → B, A → C | Fermée la veille de la date d'effet | Ouvertes à la date d'effet |

La création et l'arrêt sont des dates de validité, sans ligne de filiation.

L'héritière d'une structure fermée est la structure issue d'une succession, d'une intégration ou d'une fusion, de proche en proche jusqu'à une structure ouverte. Un éclatement ne donne pas d'héritière.

## Pipeline

- **Appartenance au périmètre.** Une structure reconnue compte pour le périmètre si la date de publication tombe dans un de ses intervalles de `perimeter_structures`.
- **Publication postérieure à la fermeture.** L'héritière remplace la structure reconnue. Une structure fermée sans héritière compte pour le périmètre si elle y était à sa fermeture.
- **Moissonnage.** Les structures fermées restent interrogées : identifiants dans les sources, collection HAL.
- **Résolution des personnes.** L'indice laboratoire du départage et de la détection des attributions suspectes compare les filiations : une structure et son héritière forment un même indice.
- **Périmètre de création des personnes.** Même règle que le périmètre de moissonnage.

## Lectures

- Une structure se lit avec ses seules publications. Une option ajoute les publications de ses prédécesseurs.
- Les filtres et les facettes proposent les structures fermées, signalées avec leurs dates.
- Les pages de structure montrent les dates, les relations datées, les prédécesseurs et les successeurs.

## Base RH

- Les périodes RH restent celles de l'export, sans réécriture.
- La lecture borne une période par la fin de validité de sa structure. Au-delà, la période désigne l'héritière : unité actuelle, filtre par laboratoire de l'annuaire, membres d'un laboratoire.
- Entre une fusion et l'export qui la reflète, les membres des anciens laboratoires sont donc lus comme membres de l'héritière.
- L'import résout toujours les libellés des structures fermées : leurs formes de nom restent en place.

## Historique des attributs

Un changement de nom ou de sigle garde la structure, comme dans le cadre RNeST. L'ancien nom reste une forme de nom. Le journal d'audit trace les modifications.

## Identifiants

Chaque structure d'une filiation a ses propres identifiants : ROR, RNSR, collection HAL, `api_ids`. Une structure fermée garde les siens pour le moissonnage. Une structure a un numéro RNSR par période de contrat : `rnsr_ids` remplace `rnsr_id`. Une colonne recevra l'identifiant RNeST.

## Reprise de l'existant

- Structures et relations existantes : dates absentes.
- Une tutelle de `structure_parents` devient `principal_supervisor`, ou `participant` pour un établissement participant au RNSR. Le rattachement à un institut devient `member`, le rattachement de deux laboratoires à une UAR `participating`.
- Les prédécesseurs des fusions passées restent des formes de nom de leur héritière.
- `rnsr_id` se renseigne depuis le jeu ouvert du RNSR.

## Cas du contrat

| Cas | Modélisation |
|---|---|
| Fusion de deux laboratoires | Anciens laboratoires fermés la veille de la date d'effet. Unité issue de la fusion ouverte à la date d'effet, avec ses tutelles. Deux lignes `merger`. |
| Laboratoire devenu équipe | Voir les points à arbitrer. |
| Unité propre d'un organisme devenue unité mixte | Tutelle `principal_supervisor` de l'université ouverte à la date d'effet. Les publications antérieures sortent du périmètre, sauf mention de l'université dans l'adresse. |
| Laboratoire d'une autre université, université tutelle associée | `associate_supervisor`. La structure reste hors de `perimeter_structures`. Une contribution entre dans le périmètre par une autre preuve : mention de l'université, identifiant d'une personne RH. |
| Fédération | Tutelles `principal_supervisor`. Laboratoires `participating`. |

## Points à arbitrer

1. **Laboratoire devenu équipe.** Intégration au sens du cadre RNeST : laboratoire fermé, héritière le laboratoire d'accueil. Ou succession vers une structure `equipe` intégrée au laboratoire d'accueil, héritière des publications signées de l'ancien nom. Proposition : succession vers une équipe si les équipes entrent dans le modèle, intégration sinon.
2. **Structure fermée sans héritière.** Publication postérieure à la fermeture : comptée si la structure était dans le périmètre à sa fermeture, ou hors du périmètre ? Proposition : comptée.
3. **Groupement d'établissements.** Dans le cadre RNeST, un établissement peut regrouper d'autres établissements. L'université, établissement public expérimental, regroupe une école d'ingénieurs, établissement-composante. `structure_parents` relie l'école à l'université : la production de l'école et de ses laboratoires entre dans le périmètre de l'université. Proposition : relation `grouping`, qui étend le périmètre.
4. **Éclatement.** La lecture d'une structure issue d'un éclatement, avec ses prédécesseurs, inclut-elle les publications de la structure d'origine ?

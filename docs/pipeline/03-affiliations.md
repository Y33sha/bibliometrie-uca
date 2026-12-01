# Affiliations

*À jour le 2026-12-01.*

La phase `affiliations` relie les [contributions sources](../glossaire/02-application.md#contribution-source) aux structures, et décide quelles contributions sources entrent dans le [périmètre](../donnees/02-entites.md#structures-et-périmètres), l'ensemble des structures étudiées. L'appartenance au périmètre décide aussi de la création et de la suppression des publications et des personnes.

## Indices de périmètre

La phase `affiliations` fait entrer une contribution source dans le périmètre par un **indice** (`domain/structures/perimeter_evidence.py`) :

- une structure du périmètre, reconnue dans une adresse ou donnée par la source ([ROR](../glossaire/01-metier.md#ror), [structure HAL](../glossaire/01-metier.md#structure-hal)) ;
- l'identifiant d'une personne présente dans le [SI RH](../glossaire/02-application.md#si-rh), pour une publication parue pendant son contrat ;
- une thèse soutenue dans un établissement du périmètre, ou préparée dans un [laboratoire partenaire](../glossaire/01-metier.md#laboratoire-partenaire) du périmètre ;
- une [famille de brevets](../glossaire/01-metier.md#famille-de-brevets) déposée par une structure du périmètre ;
- une adresse sans attribution fiable à un auteur : adresse concaténée, ou adresses données par la source à tous les auteurs.

Une adresse est un texte libre. La phase `affiliations` y reconnaît les structures par leurs [formes de nom](../glossaire/02-application.md#forme-de-nom). L'administration [confirme ou rejette](../guide-utilisateur/administration/02-adresses.md) chaque [rattachement](../glossaire/02-application.md#rattachement) d'une adresse à une structure.

Une contribution réunit les indices de ses contributions sources. Une publication réunit les indices de ses contributions d'auteur rattachées à une [personne](05-personnes.md) non exclue. Le périmètre d'une publication dépend donc du rattachement des contributions aux personnes.

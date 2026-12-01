# Personnes

*À jour le 2026-12-01.*

Une [personne](../donnees/02-entites.md#publications-et-contributions) réunit les contributions d'une personne réelle, toutes publications confondues. Deux phases la construisent : `author_grouping` aligne les auteurs d'une publication d'une source à l'autre, puis `persons` attribue chaque contribution à une personne.

## Aligner les auteurs

Une [contribution](../donnees/02-entites.md#publications-et-contributions) réunit les [contributions sources](../glossaire/02-application.md#contribution-source) d'un même auteur dans une publication, au plus une par [enregistrement source](../glossaire/02-application.md#enregistrement-source). Les listes d'auteurs diffèrent d'une source à l'autre : graphie des noms, ordre, troncature, auteurs répétés. L'alignement suit l'ordre des listes et la ressemblance des noms (`domain/contributions/author_grouping.py`).

## Attribuer une contribution à une personne

La phase `persons` interroge des critères, du plus fiable au moins fiable (`domain/persons/contribution_matching.py`) :

1. [épinglage](../glossaire/02-application.md#épinglage) d'une contribution source par l'administration ;
2. identifiant : [ORCID](../glossaire/01-metier.md#orcid) déposé par l'auteur, [compte HAL](../glossaire/01-metier.md#compte-hal), [IdRef](../glossaire/01-metier.md#idref) ;
3. [forme de nom](../glossaire/02-application.md#forme-de-nom) ;
4. [départage](../glossaire/02-application.md#départage) des homonymes par le contexte de la publication : coauteurs, laboratoire, revue, années d'activité.

Le premier critère qui propose des candidats décide. Une contradiction entre contributions sources laisse la contribution sans personne.

Seule une contribution du périmètre est attribuée par le nom. Une contribution du périmètre au nom inconnu crée une personne.

## Arbitrage des identifiants

Un identifiant est parfois placé sur un autre auteur que son titulaire. Une valeur d'identifiant contenue dans des contributions sources sous plusieurs noms va au nom majoritaire. Les autres contributions sources la neutralisent : elle n'y désigne aucune personne et n'y apporte aucun indice de [périmètre](03-affiliations.md).

## Redécision

Une contribution rattachée garde sa personne d'un run à l'autre. Elle est redécidée quand ses contributions sources changent, ou quand l'identifiant ou la forme de nom à l'origine du [rattachement](../glossaire/02-application.md#rattachement) est invalidé. Une contribution épinglée garde sa personne.

## Attributions suspectes

La phase `suspect_attributions` signale à l'administration deux sortes de publications d'une personne : un groupe de publications isolé du reste de sa production, et une publication proche de ses publications rejetées. L'administration [rejette ou confirme](../guide-utilisateur/administration/04-workflow.md) chaque attribution signalée (`domain/persons/suspect_attributions.py`).

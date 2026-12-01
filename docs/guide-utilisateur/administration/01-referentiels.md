# Référentiels

## Structures

`/structures`, en session d'administration

Le volet de gestion d'une structure règle ses détails, ses dates de validité, ses relations, ses [filiations](../../glossaire/01-metier.md#filiation) et ses [formes de nom](../../glossaire/02-application.md#forme-de-nom). Les formes de nom servent à reconnaître la structure dans les adresses des publications.

Une relation se saisit avec ses dates. Une filiation se saisit avec sa date d'effet, et pose les dates de validité des deux structures : une fusion ferme chaque structure d'origine la veille de la date d'effet, et ouvre la structure issue à cette date.

![Gestion d'une structure](../../img/screenshots/admin_structure_management.png)

## Chercheurs

`/persons`, en session d'administration

Le volet de gestion d'une personne permet :

- **Exclusion** : écarter une fausse personne (nom mal découpé, nom d'équipe de recherche) ou une personne rattachée à l'établissement par erreur.
- **Identifiants** : chaque identifiant attribué par le pipeline est en attente, confirmé ou rejeté.
- **Formes de nom** : une forme partagée avec une autre personne est ambiguë. Une forme ouvre la liste de ses contributions rattachées ; chacune peut être détachée.
- **Fusion** : réunir deux personnes en double ([fusion des doublons](04-workflow.md#fusion-des-doublons)).

### Contributions orphelines `/admin/orphan-contributions`

Contributions de l'établissement sans personne, à attribuer ([contributions orphelines](04-workflow.md#contributions-orphelines)).

![Contributions orphelines](../../img/screenshots/admin_orphan_contributions.png)

## Publications

`/publications`, en session d'administration

L'onglet « Fusions suspectes » liste les publications aux listes d'auteurs très différentes selon les sources : deux documents distincts ont peut-être été fusionnés à tort.

Le volet d'une publication compare les métadonnées de chaque source, une colonne par source. Une ligne surlignée signale des valeurs différentes selon les sources.

Le volet fusionne aussi la publication avec un doublon, par exemple un [preprint](../../glossaire/01-metier.md#preprint) et sa version publiée qu'aucun identifiant commun ne relie.

![Fusions suspectes](../../img/screenshots/admin_publications.png)

## Éditeurs et publications en série

`/publishers` et `/journals`, en session d'administration

Le volet de gestion d'un éditeur règle son nom, son type et son pays. Il montre ses formes de nom : elles rattachent à l'éditeur les [enregistrements sources](../../glossaire/02-application.md#enregistrement-source) qui le nomment.

Le volet de gestion d'une [publication en série](../../glossaire/01-metier.md#publication-en-série) règle son titre, son type, son modèle OA et son caractère académique. Changer le type d'une publication en série change le type de ses publications.

Chaque volet fusionne un doublon dans l'entité ouverte.

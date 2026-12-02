# Publications

*À jour le 2026-12-01.*

Une [publication](../donnees/02-entites.md#publications-et-contributions) réunit les [enregistrements sources](../glossaire/02-application.md#enregistrement-source) qui décrivent le même document, toutes sources confondues. La phase `publications` rattache chaque enregistrement source à sa publication, puis calcule les métadonnées de chaque publication.

## Reconnaître le même document

Deux enregistrements sources décrivent le même document quand ils partagent une **clé de confirmation** :

- un identifiant : [DOI](../glossaire/01-metier.md#doi), [NNT](../glossaire/01-metier.md#nnt), [hal-id](../glossaire/01-metier.md#hal-id), [PMID](../glossaire/01-metier.md#pmid), numéro de fiche du [CERN Document Server](../glossaire/01-metier.md#cern-document-server) ;
- le triplet [type de document](../glossaire/02-application.md#type-de-document), titre normalisé et année, pour un titre assez long.

Les enregistrements sources reliés de proche en proche par des clés partagées forment une **composante**.

Une règle prime sur les clés de confirmation : deux **clés de partition** distinctes désignent deux publications distinctes. Les clés de partition sont des DOI, hors DOI de dépôt ([serveur de preprints](../glossaire/01-metier.md#serveur-de-preprints), archive de copies), et les enregistrements sources des sources à publications distinctes, comme une [famille de brevets](../glossaire/01-metier.md#famille-de-brevets) (`domain/source_records/keys.py`). Une composante à plusieurs clés de partition se découpe en **partitions**, une par clé de partition. Un preprint rejoint ainsi la publication de sa version publiée.

Chaque partition aboutit à une seule publication :

- **rattachement** : la partition contient une publication existante ;
- **fusion** : la partition réunit plusieurs publications existantes, et une seule est conservée ;
- **scission** : une publication existante est à cheval sur plusieurs partitions, et se scinde ;
- **création** : la partition ne contient aucune publication, et au moins un de ses enregistrements sources est dans le [périmètre](03-affiliations.md) ;
- **sans suite** : à défaut, les enregistrements sources de la partition restent sans publication.

*Chaque sommet du graphe est un enregistrement source. Une arête pleine relie deux enregistrements sources qui partagent une clé de confirmation. Une ligne en pointillés rattache un enregistrement source à sa publication (boîtes).*

![Graphe de résolution : enregistrements sources reliés par clés partagées, partitionnés puis rattachés à des publications](../img/graphs/reconciliation.png)
## Corriger avant de rattacher

Une erreur de source fausse le rattachement : un chapitre qui a le DOI de son ouvrage fusionnerait avec l'ouvrage. La phase `metadata_correction` corrige donc les enregistrements sources avant la résolution des publications.

## Métadonnées de la publication

La consolidation calcule les métadonnées d'une publication depuis ses enregistrements sources. Un champ simple prend la première valeur non nulle dans le classement des sources. Les autres champs ont leur propre règle (`domain/publications/aggregation.py`).

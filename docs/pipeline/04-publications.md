# Publications

*À jour le 2026-12-01.*

Une [publication](../donnees/02-entites.md#publications-et-contributions) réunit les enregistrements sources qui décrivent le même document, toutes sources confondues. La phase `publications` rattache chaque enregistrement source à sa publication, puis calcule les métadonnées de chaque publication.

## Reconnaître le même document

Deux enregistrements sources décrivent le même document quand ils partagent une **clé de confirmation** :

- un identifiant : DOI, NNT, hal-id, PMID, numéro de fiche du CERN Document Server ;
- le triplet type de document, titre normalisé et année, pour un titre assez long.

Les enregistrements sources reliés de proche en proche par des clés partagées forment une **composante**.

Une règle prime sur les clés de confirmation : deux **clés de partition** distinctes désignent deux documents distincts. Les clés de partition sont des DOI, hors DOI de dépôt (serveur de preprints, archive de copies), et les œuvres des sources à œuvres distinctes, comme une famille de brevets (`domain/source_records/keys.py`). Une composante à plusieurs clés de partition se découpe en **partitions**, une par clé de partition. Un preprint rejoint ainsi la publication de sa version publiée.

Chaque partition aboutit à une seule publication :

- **rattachement** : la partition contient une publication existante ;
- **fusion** : la partition réunit plusieurs publications existantes, et une seule est conservée ;
- **scission** : une publication existante est à cheval sur plusieurs partitions ; elle reste sur l'une d'elles, et une publication est créée pour chacune des autres ;
- **création** : la partition ne contient aucune publication, et au moins un de ses enregistrements sources est dans le [périmètre](03-affiliations.md) ;
- **sans suite** : à défaut, les enregistrements sources de la partition restent sans publication.

*Chaque sommet du graphe est un enregistrement source. Une arête pleine relie deux enregistrements sources qui partagent une clé de confirmation. Une ligne en pointillés rattache un enregistrement source à sa publication (boîtes).*

![Graphe de résolution : enregistrements sources reliés par clés partagées, partitionnés puis rattachés à des publications](../img/graphs/reconciliation.png)

La résolution des publications traite les enregistrements sources modifiés et leur voisinage direct, c'est-à-dire les enregistrements sources qui partagent une clé avec eux.

## Corriger avant de rattacher

Une erreur de source fausse le rattachement : un chapitre qui a le DOI de son ouvrage fusionnerait avec l'ouvrage. La phase `metadata_correction` corrige donc les enregistrements sources avant la résolution des publications : type de document, DOI partagés par des œuvres distinctes, DOI inconnus de doi.org, DOI d'une version relié à celui de l'œuvre. La valeur d'origine est conservée, et chaque run recalcule la correction depuis elle.

## Métadonnées de la publication

La consolidation calcule les métadonnées d'une publication depuis ses enregistrements sources : titre, type de document, date, DOI, éditeur, pays… Un champ simple prend la première valeur non nulle dans le classement des sources. Les autres champs ont leur propre règle (`domain/publications/aggregation.py`).

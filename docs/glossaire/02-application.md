# Notions de l'application

*À jour le 2026-12-01.*

Termes propres à l'application, par ordre alphabétique. Les termes de la bibliométrie, de l'édition et de la recherche sont dans le [glossaire métier](01-metier.md).

## Alignement des auteurs
Mise en correspondance des listes d'auteurs d'une même publication, d'une source à l'autre. « Dupont, J. » dans une source et « Jean Dupont » dans une autre, à la même place de la liste, désignent le même auteur. Les [contributions sources](#contribution-source) d'un même auteur forment alors une [contribution](#contribution). Voir [Personnes](../pipeline/05-personnes.md#aligner-les-auteurs).

## Arbitrage des identifiants
Correction des identifiants de chercheur qu'une source a placés sur le mauvais auteur. Quand un même ORCID apparaît sous plusieurs noms différents, il revient au nom le plus fréquent. Sous les autres noms, il est ignoré.

## Attribution suspecte
Publication rattachée à une personne, mais probablement écrite par un homonyme. Le pipeline la signale à l'administration, qui confirme l'attribution ou la rejette.

## Clé de confirmation
Valeur qui montre que deux [enregistrements sources](#enregistrement-source) décrivent le même document : un identifiant commun (DOI, NNT, hal-id, PMID…), ou le même type de document, le même titre et la même année.

## Clé de partition
Valeur qui sépare deux documents : deux DOI d'éditeur différents, ou deux familles de brevets différentes, désignent toujours deux documents distincts. La clé de partition l'emporte sur les [clés de confirmation](#clé-de-confirmation).

## Consolidation
Calcul des métadonnées d'une publication (titre, date, type, DOI, revue…) à partir de ses enregistrements sources. Pour chaque champ, la source qui vient en premier dans l'[ordre d'autorité](#ordre-dautorité) l'emporte.

## Contribution
Participation d'un auteur à une publication. Elle réunit les [contributions sources](#contribution-source) de ce même auteur, une par source au plus. Elle désigne la [personne](#personne) correspondante quand le pipeline l'a trouvée. Sinon, c'est une [contribution orpheline](#contribution-orpheline). Voir le [modèle de données](../donnees/02-entites.md#publications-et-contributions).

## Contribution orpheline
Contribution du périmètre sans personne : le pipeline n'a pas su à qui la rattacher. L'administration peut l'attribuer à une personne existante ou nouvelle.

## Contribution source
Personne nommée dans un [enregistrement source](#enregistrement-source), avec son rôle : auteur, direction de thèse, membre du jury, inventeur… Elle garde le nom tel que la source l'écrit, et parfois des identifiants (ORCID, IdRef…) et des [adresses](01-metier.md#adresse).

## Correction
Modification d'une métadonnée fausse d'un enregistrement source par une règle du pipeline : type de document erroné, DOI qui désigne un autre document… La valeur d'origine est conservée. Voir [Publications](../pipeline/04-publications.md#corriger-avant-de-rattacher).

## Décision humaine
Choix de l'administration que le pipeline conserve d'un run à l'autre : épinglage, rejet, fusion, exclusion, statut d'un identifiant, rattachement d'une adresse à une structure… Voir [Entrées et décisions humaines](../donnees/03-entrees-et-decisions.md).

## Départage
Choix entre plusieurs personnes de même nom (homonymes) pour une contribution. Le pipeline compare la publication aux autres publications de chaque candidat : coauteurs, laboratoire, revue, années d'activité.

## Enregistrement source
Description d'un document par une [source](#source) : le dépôt HAL d'un article, sa fiche OpenAlex, son entrée Crossref… Un article a souvent un enregistrement source dans chacune des sources qui le connaissent. Les enregistrements sources d'un même document forment une [publication](01-metier.md#publication).

## Épinglage
Décision de l'administration qui fixe une contribution source sur une personne. L'épinglage l'emporte sur toutes les autres règles de rattachement.

## Exclusion
Décision de l'administration qui retire une personne de l'interface publique et du périmètre. Une personne est exclue quand elle n'en est pas une (un nom d'organisme pris pour un auteur), ou quand elle est entrée dans le périmètre par erreur.

## Forme de nom
Graphie sous laquelle une structure, un éditeur ou une personne apparaît dans les données : « Lab. de mathématiques », « UMR 1234 », « Dupont, J. ». Le pipeline s'en sert pour reconnaître une structure dans une adresse, un éditeur dans les métadonnées, une personne dans une liste d'auteurs.

Une forme de structure peut être ambiguë : elle compte seulement si une autre structure, désignée à l'avance, est reconnue dans la même adresse. Une forme excluante empêche de reconnaître sa structure dans l'adresse qui la contient.

## Fusion
Réunion en une seule de deux entités en double : deux personnes, deux publications, deux revues ou deux éditeurs. L'identifiant de l'entité absorbée mène ensuite à l'entité conservée. La fusion de deux structures réelles, elle, est une [filiation](01-metier.md#filiation).

## Fusion manuelle
Fusion de publications décidée par l'administration, quand aucun identifiant commun ne relie les enregistrements sources d'un même document, par exemple un preprint et sa version publiée.

## Indice de périmètre
Raison pour laquelle une contribution ou une publication relève du [périmètre](#périmètre) :

- une structure du périmètre, reconnue dans une adresse, ou donnée par la source sous forme de ROR ou de structure HAL ;
- l'identifiant d'un chercheur présent dans le [SI RH](#si-rh), pour une publication parue pendant sa présence ;
- une thèse soutenue dans un établissement du périmètre, ou préparée dans un de ses laboratoires ;
- un brevet déposé par une structure du périmètre.

## Mode quotidien, mode complet
Les deux façons de lancer le pipeline. Le mode quotidien (`daily`) interroge seulement HAL, sur les dépôts modifiés depuis le dernier passage. Le mode complet (`full`) interroge toutes les sources sur toutes les années, et fait les traitements longs. Voir [Pipeline](../exploitation/03-pipeline.md#lancement).

## Moissonnage
Interrogation des sources pour en rapporter les documents de l'établissement. Le pipeline interroge chaque source sur les structures du périmètre, sur les identifiants des chercheurs, et sur les identifiants des documents trouvés dans une autre source. Voir [Moissonnage](../pipeline/02-moissonnage.md).

## Normalisation
Le mot a deux sens :

- la phase du pipeline qui convertit les documents rapportés par les sources en [enregistrements sources](#enregistrement-source), dans un vocabulaire commun ;
- la mise d'un texte sous une forme comparable : sans balises, en minuscules, sans accents. Un titre normalisé sert à comparer les titres de deux sources.

## Ordre d'autorité
Classement des sources, de celle qui fait foi à celle qui sert en dernier recours, pour les métadonnées d'une publication. theses.fr fait autorité sur les thèses, OPS sur les brevets, Crossref et DataCite sur leurs propres DOI.

## Période de présence
Intervalle pendant lequel une personne appartient à une unité, d'après le [SI RH](#si-rh). Une publication parue pendant cette période relève du périmètre par l'identifiant du chercheur.

## Périmètre
Ensemble des structures étudiées : quelques structures racines, comme une université, et les structures qui en dépendent, comme ses laboratoires et leurs équipes. Le périmètre décide quels documents moissonner, quelles contributions comptent, et pour quels auteurs créer une personne. Voir [Affiliations](../pipeline/03-affiliations.md).

## Personne
Chercheur identifié à travers les sources. Une personne réunit toutes les contributions d'une même personne réelle. L'interface parle de « chercheurs ». Seuls les auteurs liés au périmètre ont une personne : contribution du périmètre, présence dans le [SI RH](#si-rh) ou décision de l'administration.

## Rattachement
Lien établi entre deux éléments : une adresse et une structure ; un enregistrement source et sa publication, sa revue ou son éditeur ; une contribution et sa personne. Pour une contribution, on parle aussi d'attribution.

## Reconstruction
Nouveau calcul de tout le stock, pour appliquer une règle modifiée aux données déjà traitées. En temps normal, le pipeline retraite seulement ce qui a changé depuis le run précédent.

## Rejet
Décision de l'administration qui écarte une personne d'une publication. La personne perd sa contribution dans cette publication, et le pipeline ne l'y rattache plus.

## Relation entre publications
Lien orienté d'une publication vers une autre : preprint d'un article, supplément, partie d'un ouvrage, erratum, avis de rétractation, traduction, data paper qui décrit un jeu de données…

## Résolution d'entités
Terme générique pour l'opération qui rattache chaque enregistrement à une entrée d'un référentiel, et crée l'entrée qui manque. L'application résout ainsi les [publications](#résolution-des-publications) et les personnes ([rattachement](#rattachement) des contributions).

## Résolution des publications
Rattachement de chaque enregistrement source à la publication du même document, avec création de la publication qui manque. La résolution fusionne aussi deux publications qui désignent le même document, ou scinde une publication qui en réunissait deux. Le code l'appelle réconciliation (`domain/publications/reconciliation.py`). Voir [Publications](../pipeline/04-publications.md).

## Rôle de contributeur
Fonction d'une personne nommée dans un enregistrement source : auteur, traducteur, éditeur, orateur… Une [contribution source](#contribution-source) peut avoir plusieurs rôles. Une thèse nomme aussi son jury, avec ses rôles propres : direction de thèse, rapporteur (qui examine la thèse avant la soutenance), membre du jury, présidence du jury. Les personnes nommées dans un brevet ont le rôle d'inventeur, qui compte comme un rôle d'auteur (`domain/contributions/contribution_roles.py`).

## SI RH
Système d'information des ressources humaines de l'établissement. Une personne présente dans le SI RH y a une fiche RH : matricule, catégorie, [corps](01-metier.md#corps), grade, [périodes de présence](#période-de-présence). L'application importe des extractions du SI RH (`interfaces/cli/imports/import_persons.py`).

## Source
Base de données interrogée par le pipeline : HAL, OpenAlex, Web of Science, ScanR, theses.fr, Crossref, DataCite, INSPIRE-HEP, OPS. Chaque source décrit les documents à sa façon. Les sources complémentaires (Unpaywall, doi.org, Sudoc…) renseignent les DOI, les revues et l'open access, sans apporter de documents. Voir les [sources bibliographiques](../sources/01-sources-bibliographiques.md).

## Statut open access
Statut d'une publication dans l'application. C'est l'une des [voies open access](01-metier.md#voies-open-access), ou bien :

- *embargoed* : une copie s'ouvrira à une date future ;
- *closed* : aucune copie n'est ouverte ;
- *unknown* : aucune source ne renseigne l'accès, par exemple pour un brevet.

Les statuts se regroupent en trois niveaux d'accès : ouvert, sous embargo, fermé.

## Sujet
Terme d'un vocabulaire contrôlé attaché à une publication : [topic OpenAlex](01-metier.md#topics-openalex), [domaine HAL](01-metier.md#domaine-hal), vedette [RAMEAU](01-metier.md#rameau), [discipline de thèse](01-metier.md#discipline-de-thèse). Les mots-clés libres des auteurs restent à part. Les pages publiques regroupent les sujets de même libellé, tous vocabulaires confondus.

## Type de document
Nature d'un document dans le vocabulaire commun de l'application : article, communication, ouvrage, thèse, brevet, jeu de données… Chaque source a sa propre nomenclature, que la normalisation traduit.

Dans les filtres de l'interface, la famille de types « Publications » regroupe seulement les articles, les articles de synthèse, les conference papers, les ouvrages et les chapitres.

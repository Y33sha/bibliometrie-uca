# Chantier — Historisation des structures

## Contexte

La délibération du conseil de la recherche du 24 novembre 2026 fixe la liste des structures de recherche de l'université pour le contrat 2027-2031 :

- deux laboratoires fusionnent en une unité ;
- un troisième laboratoire devient une équipe d'un autre laboratoire ;
- un laboratoire, unité propre d'un organisme, devient unité mixte avec l'université ;
- la liste range les unités en cinq types : unité mixte de recherche (UMR), unité de recherche (UR), unité d'appui et de recherche (UAR), fédération de recherche, centre international de recherche (CIR).

### État des lieux du 2026-11-30

**Modèle**

- `structures` et `structure_parents` sont sans date. Une tutelle vaut pour toutes les années.
- `structure_parents` réunit les tutelles, le rattachement des laboratoires aux instituts de l'université ou d'un organisme, et le rattachement de deux laboratoires à une UAR.
- `perimeter_structures` est la clôture des tutelles depuis les racines du périmètre. Un changement de tutelle déplace la structure d'un périmètre à l'autre, avec toutes ses publications.
- La suppression d'une structure efface en cascade ses formes de nom, ses tutelles et ses rattachements d'adresses, confirmés compris. Ses publications perdent la structure.
- Une structure disparue et conservée figure dans les filtres, les pages et les statistiques comme les autres.
- Le type `admin` couvre les services et les structures fédératives (instituts). La clé de configuration `laboratory_types` désigne les types lus comme laboratoires.
- `structures.rnsr_id` est vide pour toutes les structures.

**Liste du contrat face à `structures`**

- Les UMR et les UR sont typées `labo`, les UAR `autre`. 36 des 37 UMR, UR et UAR de la liste sont dans `structures` : seule l'unité issue de la fusion manque.
- Les 7 fédérations et les 4 CIR sont absents de `structures`.
- Quatre laboratoires de `structures` sont absents de la liste. Leur seule tutelle est un organisme.
- La tutelle de l'université sur le laboratoire devenu unité mixte figure déjà dans `structure_parents`, donc pour toutes les années.
- Tutelles : deux unités ont en base un organisme absent de la délibération, une UR une école. La délibération omet le CHU et les écoles d'ingénieurs, tutelles en base de trois UMR.

**Usages des structures**

- Moissonnage : identifiants dans les sources des structures du périmètre de moissonnage (`api_ids`, collection HAL).
- Affiliations : reconnaissance des formes de nom, puis appartenance au périmètre par `perimeter_structures`.
- Résolution des personnes : le départage et la détection des attributions suspectes comparent les laboratoires des contributions d'une personne. Une fusion répartit les contributions d'une même personne entre deux structures.
- Lectures : tutelles et sous-structures des pages de structure, filtres et statistiques par structure, organisations partenaires hors structures étudiées et leurs tutelles.
- Imports : l'export RH et les paiements APC désignent une structure résolue à l'import.

**Fusions passées**

- Les structures HAL des contrats précédents sont rattachées à la structure actuelle (`hal_structures.structure_id`), sigles des prédécesseurs compris. Un script ponctuel pose ces rattachements, hors du pipeline.
- Les formes de nom des universités fusionnées désignent l'université issue de la fusion.
- Les publications des prédécesseurs comptent donc pour l'héritière. Les prédécesseurs sont absents de `structures`.

**Référentiels externes**

- HAL décrit une structure par période de contrat. La structure d'un contrat clos a le statut `OLD` et une date de fin. 38 des 41 laboratoires ont une structure HAL `OLD` rattachée.
- ROR donne l'année de création (`established`), sans date de fin. 3 des 64 structures à ROR ont une relation `predecessor`, aucune une relation `successor`. L'import du dump ROR garde seulement les relations parent et enfant.
- Le RNSR publie le jeu ouvert des structures actives. Il donne l'année de création, les tutelles et leur nature, la structure parente et le type de structure (unité mixte, unité propre, structure fédérative de recherche, unité mixte internationale, équipe interne…).
- Le RNSR donne aussi les prédécesseurs d'une structure, le type de succession (renouvellement, fusion, éclatement, intégration, essaimage) et son année d'effet. Un renouvellement peut changer le numéro RNSR.
- Le RNSR compte 110 équipes internes et 9 structures fédératives de recherche sous tutelle de l'université.

**RNeST**

RNeST, registre national des structures de la recherche, succède au RNSR. L'Abes en assure la gouvernance opérationnelle. Calendrier annoncé en juillet 2026 : cahier des charges en 2026, réalisation en 2027, déploiement en 2028. Aucune API n'est documentée. Les données du registre sont publiques.

Le cadre de référence des structures de la recherche (septembre 2025) fonde le modèle de RNeST :

- Objets : établissement, structure intermédiaire (département, institut, UFR, délégation régionale…), entité. Les instituts typés `admin` sont des structures intermédiaires.
- Une entité a une mission principale et, au plus, une mission secondaire : recherche, services scientifiques (infrastructures, installations expérimentales, numériques, instrumentales), services administratifs. Les catégories UMR, UR, UAR et fédération sont absentes du cadre.
- Rattachement d'une entité à un établissement : tutelle principale, tutelle associée ou participant. Un établissement héberge l'entité.
- Relations entre entités : une entité est intégrée à au plus une autre entité. Une entité participe à d'autres entités, sans en recevoir les tutelles.
- États d'une structure : projet, active, en fermeture, fermée.
- Filiation : création, arrêt, succession, intégration, fusion, essaimage, éclatement. Une fusion ferme les entités d'origine et crée une entité à la date d'effet. Une intégration ferme l'entité intégrée ; l'entité d'accueil garde son identifiant.
- Toute modification d'un attribut ou d'une relation est versionnée.
- L'identifiant d'une entité est unique, jamais réutilisé, stable hors filiation. RNeST alimente ROR.
- La signature des publications est hors du périmètre du registre.

**Base RH**

- L'import résout le libellé d'unité de l'export en structure : nom ou sigle identique, à défaut formes de nom. Chaque import résout de nouveau toutes les périodes des agents de l'export.
- Un export fait foi à partir du début de sa fenêtre d'observation. Les périodes en base s'arrêtent la veille.
- La période actuelle d'une personne sert au filtre et au tri par laboratoire de l'annuaire, et à l'unité affichée pour départager des homonymes. Les périodes délimitent les adresses des membres d'un laboratoire.
- Entre une fusion et l'export suivant, les membres de l'unité issue de la fusion ont une période actuelle dans les anciens laboratoires.
- Si un ancien laboratoire est supprimé et ses formes de nom reportées sur l'unité issue de la fusion, l'import suivant rattache à cette unité les périodes antérieures à la fusion des agents de l'export.

## Décisions

- Une fusion, une fermeture ou un changement de tutelle laisse intactes les lectures des années antérieures.
- Le modèle suit le cadre de référence de RNeST, pour une alimentation future par RNeST.
- Une typologie des structures reste en place.
- Une tutelle est principale ou associée. Une tutelle associée laisse hors du périmètre la production de la structure.
- Les relations entre structures couvrent aussi la participation à une fédération et l'intégration d'une équipe.

## Phasage

### Phase 1 — État des lieux

- [x] Usages de `structures` et `structure_parents` : moissonnage, reconnaissance des adresses, périmètre, résolution des personnes, lectures, APC, export RH
- [x] Dates et filiations des référentiels : HAL, ROR, RNSR
- [x] Structures de la liste du contrat absentes de `structures`
- [x] Cadre de référence de RNeST

### Phase 2 — Modélisation

- [x] [Note de modélisation](2026-11-30_DATA_historisation-des-structures_modelisation.md)
- [ ] Arbitrage du modèle

### Phase 3 — Types et relations

- [x] Types `plateforme`, `uar`, `federation`, `cir`, `institut`, `service`
- [x] Rôle de chaque type : tous sont des affiliations, sauf `site` (`is_affiliation`)
- [x] Reclassement : les deux UAR en `uar`, les instituts de l'université et d'un organisme en `institut`
- [x] Types de laboratoire : `LABORATORY_CLUE_TYPES` pour le départage des personnes et la détection des attributions suspectes, `laboratory_types` pour l'import des paiements APC et le rapport des structures
- [ ] Équipes et plateformes : sources, rattachement à leur laboratoire

### Phase 4 — Schéma

- [x] Migration : `structure_relations` typées et datées, `structure_filiations`, validité des structures, `rnsr_ids`
- [x] Reprise des relations existantes, `perimeter_structures` inchangé

### Phase 5 — Pipeline et imports

- [x] Périmètre daté : intervalles de `perimeter_structures`, appartenance d'une contribution source à la date de sa publication, ramenée dans la validité de la structure
- [x] Reconnaissance des formes de nom des structures fermées : formes conservées, reconnaissance sans date
- [x] Moissonnage des structures fermées : elles restent dans `perimeter_structures`
- [x] Rattachement aux structures héritières (`structure_heirs`)
- [x] Indice laboratoire du départage et des attributions suspectes : dernière héritière
- [x] Import RH : libellés d'unité résolus par les formes de nom, structures fermées comprises

### Phase 6 — Administration

- [x] Relations typées et datées (`/relations`), filiations (`/filiations`) avec les dates de validité qu'elles imposent
- [x] Fermeture d'une structure par sa date de fin, distincte de sa suppression

### Phase 7 — Lectures

- [x] Contributions d'une équipe comptées aussi pour la structure qui l'intègre
- [x] Pages de structure : dates, prédécesseurs, successeurs
- [x] Filtres, facettes et statistiques : structures fermées signalées
- [x] Périodes RH bornées par la fermeture de leur structure, puis lues comme l'héritière : unité actuelle, filtre par laboratoire de l'annuaire, membres d'un laboratoire
- [x] Période RH dans une équipe lue dans la structure qui l'intègre
- [x] « Unité » à la place de « laboratoire » dans l'interface

### Phase 8 — Application au contrat

- [x] Fusion des deux laboratoires, au 1er janvier 2027
- [x] Laboratoire devenu équipe, au 1er janvier 2027
- [x] Laboratoire devenu unité mixte avec l'université : tutelle de l'université au 1er janvier 2027
- [x] Numéros RNSR, d'après le jeu ouvert des structures actives
- [x] Fédérations et CIR
- [ ] Écarts de tutelles avec la délibération, à clarifier avec la direction de la recherche
- [x] Dates de début des groupements d'établissements : école d'architecture établissement-composante au 1er janvier 2024

### Phase 9 — Documentation

- [x] Mise à jour de la documentation : données (structures, données dérivées), pipeline (affiliations), guide de l'administration, glossaire

## Questions ouvertes

- Date d'effet des changements de la liste : début du contrat 2027-2031 ?
- RNSR : source des filiations, des tutelles et des équipes en attendant RNeST ?
- Plateformes : quelle source ?
- Équipes des laboratoires fusionnés : tutelle après la fusion ?
- Lecture d'une unité avec les publications de ses prédécesseurs : utile ? Pour un éclatement, avec les publications de la structure d'origine ?

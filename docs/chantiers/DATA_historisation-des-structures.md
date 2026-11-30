# Chantier — Historisation des structures

## Contexte

La liste des unités du prochain contrat d'établissement modifie le référentiel des structures :

- deux laboratoires fusionnent en une unité ;
- un troisième laboratoire est absent de la liste : fermeture ou fusion, à confirmer ;
- la liste range des unités dans trois types absents de `structure_type` : fédération de recherche, centre international de recherche, unité d'appui et de recherche (UAR). Les UAR sont typées `autre`.

### État des lieux du 2026-11-30

**Modèle**

- `structures` et `structure_parents` sont sans date. Une tutelle vaut pour toutes les années.
- `perimeter_structures` est la clôture des tutelles depuis les racines du périmètre. Un changement de tutelle déplace la structure d'un périmètre à l'autre, avec toutes ses publications.
- La suppression d'une structure efface en cascade ses formes de nom, ses tutelles et ses rattachements d'adresses, confirmés compris. Ses publications perdent la structure.
- Une structure disparue et conservée figure dans les filtres, les pages et les statistiques comme les autres.
- Le type `admin` couvre les services et les structures fédératives (instituts). La clé de configuration `laboratory_types` désigne les types lus comme laboratoires.
- `structures.rnsr_id` est vide pour toutes les structures.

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
- Le RNSR compte des structures fédératives de recherche sous tutelle de l'université, absentes de `structures`. Deux structures typées `autre` sont des structures fédératives de recherche au RNSR.

**Base RH**

- L'import résout le libellé d'unité de l'export en structure : nom ou sigle identique, à défaut formes de nom. Chaque import résout de nouveau toutes les périodes des agents de l'export.
- Un export fait foi à partir du début de sa fenêtre d'observation. Les périodes en base s'arrêtent la veille.
- La période actuelle d'une personne sert au filtre et au tri par laboratoire de l'annuaire, et à l'unité affichée pour départager des homonymes. Les périodes délimitent les adresses des membres d'un laboratoire.
- Entre une fusion et l'export suivant, les membres de l'unité issue de la fusion ont une période actuelle dans les anciens laboratoires.
- Si un ancien laboratoire est supprimé et ses formes de nom reportées sur l'unité issue de la fusion, l'import suivant rattache à cette unité les périodes antérieures à la fusion des agents de l'export.

## Décisions

- Une fusion, une fermeture ou un changement de tutelle laisse intactes les lectures des années antérieures.

## Phasage

### Phase 1 — État des lieux

- [x] Usages de `structures` et `structure_parents` : moissonnage, reconnaissance des adresses, périmètre, résolution des personnes, lectures, APC, export RH
- [x] Dates et filiations des référentiels : HAL, ROR, RNSR
- [ ] Structures de la liste du contrat absentes de `structures`

### Phase 2 — Modélisation

- [ ] Note de modélisation : options, modèles de référence (CERIF, RNSR), appliqués aux cas du contrat (fusion, fermeture), à un changement de tutelle, à une scission, à un renommage et à la base RH
- [ ] Arbitrage du modèle

### Phase 3 — Types de structure

- [ ] Types fédération de recherche, centre international de recherche et UAR dans `structure_type`
- [ ] Rôle de chaque type : affiliation ou contexte (`is_affiliation`), laboratoire ou non (`laboratory_types`)
- [ ] Reclassement des structures `autre` et `admin` concernées
- [ ] Création des structures de la liste absentes du référentiel

### Phase 4 — Schéma

- [ ] Migration selon le modèle arbitré
- [ ] Reprise des structures et des tutelles existantes

### Phase 5 — Pipeline et imports

- [ ] Périmètre daté : appartenance d'une contribution source selon la date de sa publication
- [ ] Reconnaissance des formes de nom des structures fermées
- [ ] Moissonnage des structures fermées
- [ ] Rattachement aux structures héritières, selon le modèle arbitré
- [ ] Import RH : libellés d'unité des structures fermées et issues d'une fusion

### Phase 6 — Administration

- [ ] Saisie d'une fusion, d'une fermeture et d'un changement de tutelle, avec leur date d'effet
- [ ] Fermeture d'une structure, distincte de sa suppression

### Phase 7 — Lectures

- [ ] Pages de structure : dates, prédécesseurs, successeurs
- [ ] Filtres et statistiques : structures fermées, unité lue avec ses prédécesseurs

### Phase 8 — Application au contrat

- [ ] Fusion des deux laboratoires
- [ ] Troisième laboratoire
- [ ] Autres changements de la liste

### Phase 9 — Documentation

- [ ] Mise à jour de la documentation : données (structures, données dérivées), pipeline (affiliations), guide de l'administration, glossaire

## Questions ouvertes

- Date d'effet d'un changement : jour ou année ? Le RNSR date les successions à l'année.
- Date de référence d'une publication : date de publication ou année ?
- Publication parue après une fusion et signée de l'ancien nom : rattachée à l'ancienne structure, à l'héritière ou aux deux ?
- Unité issue d'une fusion : lue avec ses seules publications, ou aussi avec celles de ses prédécesseurs ? Et une structure fermée ?
- Scission : critère de répartition des publications antérieures entre les héritières ?
- Renommage : une structure avec l'historique de ses noms, ou deux structures successives ?
- Identifiants (ROR, RNSR, collection HAL, `api_ids`) : propres à chaque structure d'une filiation ?
- Équipes des laboratoires fusionnés : tutelle après la fusion ?
- Périmètre de création des personnes (`perimeter_persons`) : daté lui aussi ?
- Date de début des structures et des tutelles existantes ?
- Fusion connue avant l'export RH qui la reflète : périodes actuelles des anciens laboratoires reportées sur l'unité issue de la fusion à la date d'effet, ou maintenues jusqu'à l'export ?
- Période RH antérieure à une fusion : rattachée à l'ancien laboratoire ou à l'héritière ?

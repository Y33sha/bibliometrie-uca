# Chantier — Historisation des structures

## Contexte

La liste des unités du prochain contrat d'établissement modifie le référentiel des structures :

- deux laboratoires fusionnent en une unité ;
- un troisième laboratoire est absent de la liste : fermeture ou fusion, à confirmer ;
- la liste range des unités dans trois types absents de `structure_type` : fédération de recherche, centre international de recherche, unité d'appui et de recherche (UAR). Les UAR sont typées `autre`.

### Modèle actuel

- `structures` et `structure_parents` sont sans date. Une tutelle vaut pour toutes les années.
- `perimeter_structures` est la clôture des tutelles depuis les racines du périmètre. Un changement de tutelle déplace la structure d'un périmètre à l'autre, avec toutes ses publications.
- La suppression d'une structure efface en cascade ses formes de nom, ses tutelles et ses rattachements d'adresses, confirmés compris. Ses publications perdent la structure.
- Une structure disparue et conservée figure dans les filtres, les pages et les statistiques comme les autres.
- `persons.hr_periods` date le rattachement des personnes aux structures.
- `ref.hal_structures` donne un statut (`VALID`, `OLD`, `INCOMING`), une date de début et une date de fin. `ref.ror_organizations` donne un statut. `ref.ror_relations` contient seulement les relations parent/enfant.
- Le type `admin` couvre les services et les structures fédératives (instituts). La clé de configuration `laboratory_types` désigne les types lus comme laboratoires.

## Décisions

- Une fusion, une fermeture ou un changement de tutelle laisse intactes les lectures des années antérieures.

## Phasage

### Phase 1 — État des lieux

- [ ] Usages de `structures` et `structure_parents` : moissonnage, reconnaissance des adresses, périmètre, résolution des personnes, lectures (filtres, pages de structure, statistiques, collaborations), APC, export RH
- [ ] Dates et filiations des référentiels : dates et statut HAL, relations `predecessor` et `successor` du dump ROR, RNSR
- [ ] Modèle de référence : relations datées entre structures de CERIF
- [ ] Structures de la liste du contrat absentes de `structures`

### Phase 2 — Modélisation

- [ ] Note de modélisation : options, appliquées aux cas du contrat (fusion, fermeture), à un changement de tutelle, à une scission et à un renommage
- [ ] Arbitrage du modèle

### Phase 3 — Types de structure

- [ ] Types fédération de recherche, centre international de recherche et UAR dans `structure_type`
- [ ] Rôle de chaque type : affiliation ou contexte (`is_affiliation`), laboratoire ou non (`laboratory_types`)
- [ ] Reclassement des structures `autre` et `admin` concernées
- [ ] Création des structures de la liste absentes du référentiel

### Phase 4 — Schéma

- [ ] Migration selon le modèle arbitré
- [ ] Reprise des structures et des tutelles existantes

### Phase 5 — Pipeline

- [ ] Périmètre daté : appartenance d'une contribution source selon la date de sa publication
- [ ] Reconnaissance des formes de nom des structures fermées
- [ ] Moissonnage des structures fermées
- [ ] Rattachement aux structures héritières, selon le modèle arbitré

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

- Date d'effet d'un changement : jour ou année ?
- Date de référence d'une publication : date de publication ou année ?
- Publication parue après une fusion et signée de l'ancien nom : rattachée à l'ancienne structure, à l'héritière ou aux deux ?
- Unité issue d'une fusion : lue avec ses seules publications, ou aussi avec celles de ses prédécesseurs ? Et une structure fermée ?
- Scission : critère de répartition des publications antérieures entre les héritières ?
- Renommage : une structure avec l'historique de ses noms, ou deux structures successives ?
- Identifiants (ROR, RNSR, collection HAL, `api_ids`) : propres à chaque structure d'une filiation ?
- Équipes des laboratoires fusionnés : tutelle après la fusion ?
- Périmètre de création des personnes (`perimeter_persons`) : daté lui aussi ?
- Date de début des structures et des tutelles existantes ?

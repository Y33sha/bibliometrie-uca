# Chantier — Identifiants d'une autre œuvre

## Contexte

Un enregistrement source cite souvent l'identifiant d'une autre source : un identifiant HAL chez OpenAlex ou ScanR, un DOI chez HAL. L'émetteur de l'identifiant est l'enregistrement source de la source qui l'attribue : HAL pour un identifiant HAL, theses.fr pour un NNT, Crossref ou DataCite pour un DOI. Quand l'identifiant désigne une autre œuvre, la réconciliation fusionne deux œuvres distinctes. Exemples :

- 116411 : le dépôt HAL d'un chapitre cite le DOI Zenodo d'une version du livre qui le contient. La règle de la forme secondaire DataCite prime sur la vérification ouvrage/chapitre : le chapitre garde le DOI, et rejoint le livre. C'est le seul cas parmi les 8 003 DOI à cible.
- 10708 : deux dépôts HAL distincts, une communication et un poster, citent le DOI d'une session de posters d'une revue. Ils sont réunis avec l'enregistrement Crossref de la session.

Règles en place :

- `DOI_D_UNE_AUTRE_OEUVRE` retire un DOI d'un enregistrement source sans nom d'auteur commun avec l'enregistrement Crossref du DOI, et de titre éloigné du sien (`distant_titles` : moins de 35 % de mots communs). Un enregistrement Crossref sans auteur individuel reste hors de la comparaison.
- Les règles de conteneur (ouvrage et chapitre, actes et communication, numéro et article, avis et article) reconnaissent le conteneur à son type de document.
- Aucune règle ne confronte un identifiant HAL ou un NNT à son émetteur.

### Mesures

Scripts dans `data/experiments/identifiants-autre-oeuvre/`. Paires classées dans `paires.csv`, au 2026-12-02.

Identifiants actifs d'un enregistrement source, hors rôle `related`, face à leur émetteur (`paires_titres_eloignes.py`). L'émetteur est comparé à l'enregistrement Crossref du DOI propre d'un enregistrement source OpenAlex ou ScanR, à défaut à l'enregistrement source lui-même.

| Identifiant, source de l'enregistrement source | Paires | Titres éloignés |
|---|---|---|
| DOI, OpenAlex | 66 676 | 1 157 |
| Identifiant HAL, ScanR | 62 424 | 388 |
| Identifiant HAL, OpenAlex | 62 296 | 687 |
| DOI, ScanR | 41 138 | 210 |
| DOI, HAL | 35 043 | 437 |
| DOI, WoS | 24 289 | 914 |
| NNT, OpenAlex | 3 734 | 760 |
| DOI, theses.fr | 3 076 | 278 |
| NNT, HAL | 2 826 | 276 |

- Les titres éloignés de WoS et des thèses sont surtout des traductions. WoS donne un titre anglais. Une thèse a un titre français et un titre anglais.
- 289 des 3 000 dépôts HAL d'un échantillon de payloads bruts ont plusieurs titres (`title_s`), le plus souvent l'original et sa traduction. La normalisation garde le premier. Ces titres secondaires expliquent environ 40 % des titres éloignés d'une paire avec un dépôt HAL.
- Dans une même publication, les titres secondaires HAL expliquent 484 paires d'un identifiant HAL ou d'un DOI. 175 ont la même première page, 296 sont sans pagination, 8 se chevauchent ou se contiennent. 482 ont un auteur commun. Les 5 paires aux paginations disjointes sont deux situations : une traduction imprimée à d'autres pages, et une pagination Crossref « 0-0 ».

Paires d'une même publication avec un dépôt HAL, aux titres éloignés de tous les titres du dépôt, par pagination du dépôt face à l'autre enregistrement source. Une pagination réduite à un nombre (nombre de pages, numéro d'article) compte comme absente.

| Pagination | Paires | Revue | Contenu |
|---|---|---|---|
| Même première page | 284 | 27 mêmes œuvres sur 28 | Traduction absente des titres HAL ; chapitre Cairn titré du nom du livre chez Crossref. Œuvres distinctes : recueil de résumés chez OpenAlex, avec les pages d'une communication |
| Dépôt HAL compris dans l'autre | 40 | 40 œuvres distinctes sur 40 | Conteneurs : rubrique de comptes rendus, dossier de revue, rapport Dagstuhl, partie d'ouvrage |
| Paginations chevauchantes | 3 | 3 mêmes œuvres sur 3 | Chapitre Cairn titré du nom du livre |
| Paginations disjointes | 18 | 15 œuvres distinctes sur 18 | Chapitres d'un même livre ; introduction citée avec les identifiants HAL d'autres chapitres. Même œuvre : traduction imprimée dans le même numéro |
| Pagination absente | 377 | | Indéterminé ; dépôt HAL sans pagination dans 293 paires |
| Titre Crossref réduit au DOI | 7 | | Même œuvre |

- Revue dans `revue.csv`. Une même situation compte souvent trois paires : dépôt HAL, OpenAlex et ScanR.
- Les 37 paires de même œuvre de la revue ont un auteur commun. Parmi les 58 paires d'œuvres distinctes, 25 ont un auteur commun, comme le chapitre de 116411 avec son livre. 27 ont un enregistrement source sans auteur individuel, le plus souvent une rubrique. La condition « aucun auteur commun » retient 6 de ces 58 paires.

- Les DOI Cairn sont 135 des 284 paires de même première page, et 33 des 40 paires de dépôt HAL compris dans l'autre.
- 122 des 166 dépôts HAL sans pagination de ces paires sont sans `page_s`. Les autres ont une pagination non numérique (« S40-S51 ») ou un nombre seul.
- Un conteneur typé comme son contenu échappe aux règles de conteneur : rubrique ou session typée article par Crossref, partie d'ouvrage typée chapitre.
- 32 enregistrements sources OpenAlex ou ScanR contiennent les identifiants de plusieurs dépôts HAL aux titres éloignés du leur, pour 73 dépôts. Le plus gros réunit 7 dépôts.

### Signaux mesurés

Paires d'une même publication aux titres éloignés, revues en phase 1.

| Signal | Verdict | Paires revues |
|---|---|---|
| Dépôt HAL compris dans la pagination de l'autre enregistrement source | Œuvres distinctes | 40 sur 40 |
| Paginations disjointes | Œuvres distinctes | 15 sur 18 ; traduction imprimée ailleurs dans le même numéro |
| Même première page | Même œuvre | 27 sur 28 ; recueil de résumés chez OpenAlex, avec les pages d'une communication |
| Titre de rubrique (« comptes rendus », « recensions ») | Œuvres distinctes | 40 sur 40, parmi 57 paires |
| Type de ressource DataCite non textuel (`Service`, `Dataset`, `Software`, `Event`, `Audiovisual`…) face à un enregistrement source textuel | Œuvres distinctes | 14 sur 14 |
| Première page lue dans le suffixe d'un DOI des Classiques Garnier (`.p.0171`), autre que celle du dépôt HAL | Œuvres distinctes | 16 sur 16 |
| Numéro de revue des Classiques Garnier (type DataCite `Book`) face à un article | Œuvres distinctes | 5 sur 5 |
| Aucun auteur commun | Œuvres distinctes | 23 sur 24 ; 23 des 114 paires d'œuvres distinctes |
| DOI de preprint | Même œuvre | 43 sur 54 ; titre changé, pagination absente |
| Titre générique ou réduit au DOI (« OUP accepted manuscript ») | Même œuvre | 7 sur 7 |

Les signaux réunis retirent 103 des 116 paires d'œuvres distinctes, et 4 des 140 paires de même œuvre : la traduction imprimée ailleurs dans le numéro (3 paires) et un volume d'œuvres complètes sans auteur commun. Ces paires ont servi à choisir les signaux.

## Décisions

- WoS est hors du chantier : l'abonnement prend fin. Appliquée à WoS, la règle retirerait 22 identifiants, presque tous des traductions : les noms d'auteur de WoS diffèrent de ceux de Crossref.
- Les NNT passent par la règle commune. Un enregistrement theses.fr compte tous ses titres : son titre et ses titres de chaque langue (`source_extras.titles`).
- Un seul cas de retrait : `IDENTIFIANT_D_UNE_AUTRE_OEUVRE`, quel que soit le type de l'identifiant.
- La règle compare l'émetteur de l'identifiant cité à l'émetteur de l'identifiant propre de l'enregistrement source : le dépôt HAL pour HAL ; pour OpenAlex et ScanR, l'émetteur de leur DOI propre (Crossref, puis DataCite), à défaut de leur identifiant HAL propre, à défaut de leur NNT propre. Œuvres distinctes : l'enregistrement source perd l'identifiant cité.
- L'émetteur fait foi sur les métadonnées de son identifiant. Un agrégateur au titre éloigné de celui de l'émetteur de son DOI propre garde ce DOI.
- Les titres secondaires HAL (`title_s`) restent hors du stockage. Sur toute la réserve, ils évitent 2 retraits à tort, soit 9 paires.

## Phasage

### Phase 1 — Mesures complémentaires

- [x] Pagination des paires ScanR : celle de l'enregistrement Crossref du DOI propre. 83 des 185 paires ScanR d'une même publication sont sans pagination, le plus souvent du côté HAL.
- [x] Revue d'un échantillon par classe de pagination : toutes les paires aux paginations disjointes ou au dépôt HAL compris dans l'autre, 30 paires de même première page.
- [x] DOI cités par OpenAlex : 122 paires d'une même publication, revues dans `revue_doi_openalex.csv`.
  - 116 mêmes œuvres : 39 thèses traduites, 37 preprints au titre changé, 17 fichiers d'un jeu de données, 14 traductions, 6 titres génériques ou réduits au DOI, 2 chapitres Cairn, 1 titre d'un autre article chez OpenAlex.
  - Chaque fichier d'un jeu de données a pour cible (`DATACITE_PACKAGE_PIECE`) le DOI propre de l'enregistrement OpenAlex.
  - 6 œuvres distinctes : 2 DOI d'infrastructure INRAE (type DataCite `Service`), 4 preprints dont 2 probables.
- [x] Rubriques de comptes rendus de même première page que leur premier compte rendu (`rubriques.py`) : 5 rubriques, 9 paires.
  - Cairn, rubrique plus longue que le compte rendu (103-110 face à 103-107) : la dernière page distingue les deux œuvres.
  - Cairn, compte rendu saisi dans HAL avec la pagination de toute la rubrique (201-221) : seul le titre de rubrique distingue les deux œuvres.
  - OpenAlex, 3 rubriques des Classiques Garnier avec les pages d'un compte rendu. Leur DOI propre est un DOI DataCite : son suffixe donne la première page de la rubrique.
  - 276 des 284 paires de même première page ont la même dernière page. Leurs 51 titres génériques sont surtout des chapitres Cairn titrés du nom du livre (32), des introductions ou conclusions (9) et des éditoriaux (4).
- [x] DOI DataCite cités par HAL : 68 paires d'une même publication, revues dans `revue_datacite_hal.csv`. 56 œuvres distinctes, 12 mêmes œuvres.
  - Types de ressource DataCite autres que `Text`, `Preprint`, `Report` et `ConferencePaper` : 15 œuvres distinctes sur 15. Infrastructures (`Service`), événement, logiciel, vidéo, jeu de données, recueil de résumés.
  - Classiques Garnier (10.15122, 10.48611) : le suffixe du DOI donne la première page (`.p.0341`). Autre première page que le dépôt HAL : 16 œuvres distinctes sur 16. Même première page : 3 mêmes œuvres, et une rubrique « Comptes rendus ».
  - Classiques Garnier : un numéro de revue a le type `Book`. Face à un article, 5 œuvres distinctes sur 5.
  - arXiv : 5 mêmes œuvres, preprints au titre changé. 7 œuvres distinctes, dont 5 sans auteur commun : preprints cités en référence.
  - 17 des 56 paires d'œuvres distinctes sont sans auteur commun.
  - Un seul DOI aux titres éloignés résout vers le dépôt HAL qui le cite, sans titre secondaire : l'agence DOI reste la référence.

### Phase 2 — Titres secondaires

- [x] Apport des titres theses.fr de chaque langue (`titres`), mesuré par `titres_theses.py`. Ils expliquent 1 345 des 1 357 paires aux titres éloignés avec une thèse. 10 paires restent faute de payload theses.fr dans le stockage brut, 2 sont des traductions absentes de theses.fr.
- [x] Stockage des titres theses.fr de chaque langue : clé `titles` de `source_extras`, écrite par la normalisation theses.fr.
- [x] Titres du stock : oneshot `write_theses_titles`, 5 975 thèses. Les 50 thèses sans payload dans le stockage brut attendent `fetch_stale`.

### Phase 3 — Règles

- [x] Banc sur un échantillon neuf de paires, avant intégration. Prototype de la règle dans `regle.py`.
  - Premier tour (`banc.py`, `banc.csv`) : 100 paires jamais revues, 60 retirées et 40 gardées par les signaux mesurés. 47 retraits justes sur 60. 14 œuvres distinctes parmi les 40 paires gardées.
  - Retraits à tort : traductions à une page près ou imprimées à d'autres pages, deux « aucun auteur commun » (éditrice scientifique face à l'auteur, nom composé).
  - Œuvres distinctes gardées : conteneur face à contenu (ouvrage, volume d'actes, recueil de résumés), rapport d'évaluation face à son preprint.
  - Règle simplifiée. Une même première page désigne la même œuvre, sauf face à un titre de conteneur. Le signal « pagination comprise » disparaît.
  - Titre de conteneur : rubrique de comptes rendus, dossier, recueil de résumés, actes, sommaire, pages liminaires.
  - Signaux ajoutés : type conteneur (`book`, `proceedings`, `journal_issue`) face à un type contenu ; type `peer_review` face à un autre type.
  - Sur toutes les paires revues (revues de phase 1 et premier tour) : 154 retraits justes sur 177 œuvres distinctes, 9 retraits à tort sur 172 mêmes œuvres. Retraits à tort : 3 traductions imprimées à d'autres pages (6 paires), 2 « aucun auteur commun » (3 paires).
  - Sur toute la réserve, la règle simplifiée retire 454 paires, dont 195 rapports d'évaluation, 87 types conteneurs et 81 titres de conteneur. Les titres secondaires HAL expliquent 9 de ces paires.
  - Second tour (`banc2.py`, `banc2.csv`) : 90 paires jamais revues. Retraits justes : rapports d'évaluation 10 sur 10, types conteneur 25 sur 25, titres de conteneur 13 sur 13, autres signaux 11 sur 12. Le retrait à tort est la traduction imprimée à d'autres pages déjà connue.
  - Paires gardées du second tour : 9 œuvres distinctes sur 30. Ouvrage face à une contribution typée `other` ou `preprint`, recueil de résumés sans titre de conteneur, autre numéro de revue, autre article sans signal.
  - Types contenus élargis à `other` et `preprint` : 3 retraits justes et 1 retrait à tort de plus. Écarté.
  - Sur toutes les paires revues : 213 retraits justes sur 245 œuvres distinctes, 10 retraits à tort sur 156 mêmes œuvres. Les retraits à tort sont 5 situations : 3 traductions imprimées à d'autres pages, 2 « aucun auteur commun ».
- [x] Règle `IDENTIFIANT_D_UNE_AUTRE_OEUVRE`, à la place de `DOI_D_UNE_AUTRE_OEUVRE` : module `misplaced_identifier.py`, tâche `remove_misplaced_identifiers` de `metadata_correction`. Identifiants HAL, DOI et NNT de rôle `secondary`. Candidats : titres éloignés de tous les titres des deux émetteurs. Décision : signaux mesurés.
  - Une même première page sans auteur commun désigne des œuvres distinctes : un dépôt HAL au DOI erroné recopie la pagination de ce DOI.
  - Un livre face à un type `other` ou `preprint` compte comme conteneur face à contenu : 3 retraits justes de plus sur les paires revues, aucun à tort.
- [x] Migration des retraits `DOI_D_UNE_AUTRE_OEUVRE` en base (`7ddb367f5792`).
- [x] DOI à cible : comparaison à l'émetteur de la cible.
- [x] Titre réduit au DOI ou générique, hors comparaison.
- [x] Forme secondaire DataCite (116411) : comparé au livre émetteur de la cible, le chapitre HAL perd le DOI Zenodo.
- [x] Effet sur le stock : publications scindées, revue d'un échantillon.
  - Run du 2026-12-02 : 563 retraits (354 DOI, 209 identifiants HAL), comme prévu. Anciens retraits `DOI_D_UNE_AUTRE_OEUVRE` : 92 refaits, 24 rendus actifs, dont 18 sur des enregistrements WoS.
  - Après réconciliation, 26 paires restent dans une même publication. La plupart passent par un enregistrement OpenAlex dérivé d'un dépôt HAL, comparé à lui-même faute de DOI propre.
  - Correctif : l'émetteur de l'identifiant propre d'un agrégateur est son DOI, à défaut son identifiant HAL, à défaut son NNT. 26 retraits justes de plus. 9 retraits disparaissent : 7 justes (introduction d'un ouvrage sans pagination dans HAL), 1 à tort (thèse au nom composé), 1 neutre.
  - Revue de 12 publications scindées : 11 séparations justes, 1 à tort (traduction imprimée à d'autres pages, déjà connue).

### Phase 4 — Documentation

- [ ] Mise à jour de la documentation : correction des métadonnées, réconciliation.

## Questions ouvertes

- Mesure de la distance des titres : part de mots communs (`distant_titles`) ou distance de Jaro-Winkler.
- Contenu d'une rubrique ou d'une session : son seul DOI est celui du conteneur.
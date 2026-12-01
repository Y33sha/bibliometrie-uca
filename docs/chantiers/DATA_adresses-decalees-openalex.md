# Chantier — Adresses décalées chez OpenAlex

## Contexte

Dans certains enregistrements sources OpenAlex, la liste des auteurs et celle des affiliations sont décalées d'un rang à partir d'une position. Chaque contribution source reçoit alors son adresse et celle d'une voisine. Le décalage touche les chaînes d'affiliation (`raw_affiliation_strings`) et les institutions, donc les ROR. Il a deux sens :

- auteur inséré, le plus souvent un auteur collectif : l'auteur inséré reçoit l'adresse de la contribution source suivante, et chaque contribution source après lui reçoit son adresse et celle de la suivante ;
- auteur manquant : chaque contribution source reçoit son adresse et celle de la précédente. Dans W4310125553 (doi:10.1182/blood-2022-159125), la numérotation des affiliations montre l'affiliation n° 5 d'un auteur absent de la liste.

Exemple d'auteur inséré, l'œuvre W2982537460 de la publication 184877 :

| Position OpenAlex | Auteur | Adresses OpenAlex | Adresse WoS |
|---|---|---|---|
| 0 | « on behalf of the Société… » (collectif) | CHU Grenoble | |
| 1 | C. Deteix | CHU Grenoble, Agence de la biomédecine | CHU Grenoble |
| 2 | F. Mesnil | Agence de la biomédecine, Institut Paoli-Calmettes | Agence de la biomédecine |
| 3 | S. Fürst | Institut Paoli-Calmettes, CHU Bordeaux | Institut Paoli-Calmettes |
| 4 | N. Milpied | CHU Bordeaux, CHRU Lille | CHU Bordeaux |

Crossref ne donne aucune affiliation pour cet article.

Un second défaut donne à chaque contribution source toutes les adresses de l'article, notes de bas de page comprises (« Submitted for publication… », « Address correspondence to… »).

### Mesures du 2026-11-27

Scripts dans `data/experiments/decalage-adresses-openalex/` : `decalage.py` (mesure), `sens.py` (sens du décalage d'après WoS), `detail.py` (adresses d'un enregistrement source), `payload.py` (payload brut d'une œuvre). Enregistrements sources décalés dans `decales.csv`.

Critère du décalage. L'adresse reportée se calcule de proche en proche : la contribution source 0 reporte toutes ses adresses brutes ; la contribution source i reporte les siennes moins l'adresse reportée par i − 1, à défaut l'adresse reportée par i − 1. Dans un enregistrement source décalé, l'adresse de la contribution source i est celle reportée par i − 1 pour un auteur inséré, celle reportée par i pour un auteur manquant. Une paire de contributions sources consécutives est décalée quand i contient l'adresse reportée par i − 1 et une autre adresse, contraire quand i perd l'adresse reportée par i − 1. Un enregistrement source est décalé quand 80 % de ses paires décalées ou contraires sont décalées, sur 3 paires au moins, et quand une contribution source reçoit en moyenne moins de la moitié des adresses de l'enregistrement source. Toutes les adresses vont à chacun quand une contribution source en reçoit en moyenne 90 % au moins, sur 4 adresses au moins.

Enregistrements sources de 4 à 200 auteurs :

| | OpenAlex | WoS (témoin) |
|---|---|---|
| Examinés | 30 016 | 19 346 |
| Décalés | 47 | 2 |
| Toutes les adresses à chacun | 46 | 3 |

- Sur les payloads bruts (`decalage_payloads.py`), 3 des 3 057 œuvres d'une publication à enregistrement source INSPIRE-HEP et 4 des 730 œuvres de plus de 200 auteurs sont décalées. Ces œuvres sont hors de la mesure en base : sans contribution source pour les premières, au-delà de 200 auteurs pour les secondes.
- 24 des 47 enregistrements sources décalés ont un auteur collectif en position 0. Un quart des 96 enregistrements sources OpenAlex à auteur collectif en position 0 sont décalés.
- Dans d'autres, le décalage commence à un auteur collectif placé plus loin : « MacaqueNet » en position 2 de W4407421416.
- Les noms restent alignés (`noms_decales.py`) : dans les 47 enregistrements sources décalés, `raw_author_name` concorde avec `author.display_name` de la même position pour les 1 341 contributions.
- Sens d'après les adresses WoS des mêmes auteurs (`sens.py`) : auteur inséré pour 23 des 47 enregistrements sources décalés, auteur manquant pour 9, sens mixte pour 5. Les 10 autres sont sans enregistrement WoS ou sans auteur comparable.
- 22 des 23 enregistrements sources à auteur inséré contiennent un auteur collectif reconnu. 8 des 9 à auteur manquant n'en contiennent aucun, et 4 de ces 9 ont des affiliations numérotées.
- Signaux du sens tirés des seules données d'OpenAlex (`sens_interne.py`), sur les 32 enregistrements sources de sens établi : la présence d'un auteur collectif donne le sens de 30 ; une affiliation propre au premier ou au dernier auteur de la suite décalée, celui de 19.
- Auteurs collectifs mal reconnus (`noms_collectifs.py`, `collectifs_effet.sql`). Parmi les enregistrements sources décalés, seul W4407421416 contenait un collectif ignoré de `is_collective_name` (« MacaqueNet »). Mots ajoutés : « scientists », « expedition », « participants », « project », « cohort », sigles d'organismes (INRAE, CIRAD, CNRS, INSERM, OECD), locutions « advisory board » et « panel on », mot à capitale interne terminé par « Net » (MacaqueNet, WellBeNet). Ils rendent collectives 137 contributions sources, 95 d'OpenAlex et 42 de ScanR, dont 16 rattachées à une personne. « portal », « panel » et « board » seuls sont aussi des noms de famille.
- Revue des enregistrements sources à toutes les adresses pour chacun (`toutes_adresses.py`, détail dans `toutes_adresses.md`). 45 enregistrements sources OpenAlex contiennent 166 contributions sources du périmètre. Six résumés de congrès et un essai du NEJM en rassemblent 88. Chaque adresse est un texte d'une seule affiliation. WoS répartit les adresses de 4 enregistrements sources. Crossref donne plusieurs adresses pour un seul de ces enregistrements sources, et les donne aussi à tous les auteurs.
- Le compte précédent retient les seules adresses d'origine `raw`. Avec toutes les origines, 38 enregistrements sources s'ajoutent (`toutes_adresses.py --toutes-origines`), dont des équipes d'un seul laboratoire. Chaque auteur y a les mêmes adresses brutes, avec un libellé HAL ou un nom seul du même laboratoire.
- Toutes sources confondues, la règle marque 50 enregistrements sources, dont 18 à contributions sources du périmètre. Ils se séparent par leur part d'adresses du périmètre. Une liste sans attribution en a une sur 5 à 28, au plus 2 sur 7. Une équipe surtout locale en a 3 à 5 sur 4 à 6 : un laboratoire découpé par tutelle, ou une seule adresse extérieure.
- Effet de l'indice `address_list` sur le stock, avant la synchronisation des indices (`effet_address_list.py`). 43 enregistrements sources marqués ont des adresses du périmètre minoritaires. 114 contributions sources perdent l'indice `address`. 1 047 gagnent l'indice `address_list`, dont 933 par une adresse concaténée. 60 contributions sortent du périmètre, aucune publication. 3 publications restent dans le périmètre par le seul indice `address_list`.
- Retrait de l'indice `address` aux contributions sources de ces enregistrements sources (`effet_toutes_adresses.py`) : 67 contributions et 3 publications sortent du périmètre. Chacune des 3 publications a un seul auteur du périmètre.
- Adresses concaténées comme indice lié au document, étude du 2026-11-16 (`doc_evidence.py`, chantier [vérification des affiliations](archived/2026-11-24_DATA_verification-affiliations.md)). 103 publications recevraient l'indice. 93 contributions sans personne se rattacheraient par le nom à une personne existante, souvent une fausse personne du périmètre à une, deux ou trois contributions, ou un homonyme.
- Revue à l'œil (`revue.py`, une lettre par affiliation). Les 10 enregistrements sources décalés sans enregistrement WoS comparable sont décalés. 6 des 47 sont des faux positifs : des équipes de 5 à 10 auteurs aux affiliations partagées (A, A, BA, BA…), dont les 5 de sens mixte.
- Une même affiliation figure chez deux auteurs voisins sous deux écritures, avec ou sans virgules (W4407421416). Les affiliations se comparent normalisées (`normalize_text`), comme les adresses en base.
- Critère des chaînons (`chainons.py`, `chainons_base.py`) : un auteur intérieur partage une adresse avec le précédent et une autre, différente, avec le suivant. Avec 40 % de chaînons parmi les auteurs intérieurs, sur 3 chaînons au moins, 78 enregistrements sources OpenAlex sont retenus, contre 1 pour WoS. Ils comprennent les 41 décalés de la revue et 36 autres. 6 de ces 36, tirés au hasard, sont décalés, avec plusieurs affiliations par auteur et souvent un auteur collectif plus loin dans la liste. Les 6 faux positifs restent sous 40 % de chaînons, sauf un à 50 %.
- Sens par les bornes de la suite décalée (`sens_bornes.py`), sur 55 œuvres de sens établi d'après WoS. Une affiliation propre à un auteur est absente de ses deux voisins. 11 des 12 œuvres à auteur manquant sont sans auteur collectif, avec une affiliation propre au premier et au dernier auteur de la suite. Aucune des 43 œuvres à auteur inséré ne réunit ces trois signaux. La présence d'un auteur collectif seule donne un sens faux pour 4 œuvres, ce critère pour une.
- Évaluation de la règle (`evaluation_regle.py`) d'après les adresses WoS des mêmes auteurs, sur 107 œuvres : les 83 œuvres des deux critères, et 24 autres œuvres détectées par la normalisation, avec des contributions sources en base. La règle corrige 102 œuvres. Correction juste pour 54, fausse pour 1, mixte pour 3 ; 44 sont sans enregistrement WoS ou sans auteur comparable. Auteur par auteur, les affiliations gardées s'accordent mieux avec WoS 2 230 fois, les affiliations retirées 257 fois.
- Effet de la correction sur le stock (`effet_stock.py`), d'après le code de la normalisation appliqué aux payloads bruts. 192 des 99 327 œuvres sont décalées. 90 d'entre elles, de plus de 200 auteurs, sont sans contributions sources : leurs auteurs viennent d'INSPIRE-HEP. 129 contributions sources et 102 contributions sortent du périmètre, aucune publication.
- Une correction propagée d'auteur en auteur à partir de l'auteur collectif (`variante_locale.py`) donne 45 corrections justes. Les auteurs placés avant l'auteur collectif gardent alors leurs affiliations.
- Le sens du décalage est indépendant de la position de l'auteur collectif. Dans W3197636785 et W2807034532, l'auteur collectif est placé après la suite décalée. Chaque auteur reçoit la sienne et celle du suivant dans la première œuvre, celle du précédent dans la seconde.

## Décisions

- Les adresses décalées se corrigent : chaque contribution source garde sa seule adresse.
- La détection et le sens du décalage s'appuient sur les seules données d'OpenAlex. WoS, source sans moissonnage, sert seulement à évaluer les mesures.
- Détection par les chaînons. Sens : auteur manquant sans auteur collectif et avec une affiliation propre au premier et au dernier auteur de la suite, auteur inséré sinon.
- Dans la suite décalée, chaque auteur garde l'affiliation partagée avec le précédent pour un auteur inséré, avec le suivant pour un auteur manquant.
- Le défaut est signalé à OpenAlex, avec la méthode de correction.
- Une adresse concaténée et les adresses d'un enregistrement source qui les donne toutes à tous les auteurs forment l'indice `address_list`, lié au document. L'indice va à la publication seule : `publication_structures` reçoit ses structures, les structures des auteurs l'écartent.
- Les adresses d'un enregistrement source marqué donnent l'indice `address_list` seulement si ses adresses du périmètre sont minoritaires. Majoritaires, elles restent des indices `address`.
- La colonne `source_records.addresses_given_to_all_authors` marque ces enregistrements sources. La phase `affiliations` la pose pour toutes les sources, après le classement de l'origine des adresses. Seules les adresses d'origine `raw` comptent : au moins 4 contributions sources et 4 adresses, 90 % des adresses en moyenne par contribution source.
- Une contribution hors du périmètre, dans une publication à indice `address_list`, suit la cascade du rattachement des contributions du périmètre, sans création de personne. Le nom rattache seulement à une personne présente dans le SI RH ou à identifiant confirmé.

## Phasage

### Phase 1 — Détection

- [x] Sens du décalage d'après WoS.
- [x] Signaux du sens tirés des seules données d'OpenAlex.
- [x] Reconnaissance des auteurs collectifs : mots, locutions et noms de réseau ajoutés à `is_collective_name`.
- [x] Revue des enregistrements sources de sens mixte ou sans enregistrement WoS.
- [x] Critère des chaînons sur la base, revue d'un échantillon des enregistrements sources retenus.
- [x] Règle du domaine (`domain/source_records/shifted_affiliations.py`) : détection, sens et affiliations gardées par chaque auteur.
- [x] Sens par les bornes de la suite décalée (8242c0611).

### Phase 2 — Correction à la normalisation d'OpenAlex

- [x] Adresses brutes : chaque contribution source garde sa seule adresse, selon le sens du décalage ; l'auteur inséré n'en garde aucune (8926d42dc).
- [x] Institutions et ROR : ils suivent le texte de leur adresse (8926d42dc).
- [x] Effet sur le stock : contributions sources et publications qui sortent du périmètre.
- [x] Sélection par fichier d'identifiants dans `rehydrate_staging_from_raw_store.py` (b81591e2f).
- [ ] Reprise du stock : réhydratation des 283 enregistrements sources de `data/experiments/decalage-adresses-openalex/reprise.txt` (`--sources openalex,scanr --ids-file … --resync-contributions`), puis normalisation. La liste réunit les 192 œuvres décalées et les enregistrements sources aux contributions sources rendues collectives par `is_collective_name`.

### Phase 3 — Adresses données à tous les auteurs

- [x] Revue des 45 enregistrements sources.
- [x] Règle du domaine et colonne `source_records.addresses_given_to_all_authors`, posée par la phase `affiliations` (5460d1206).
- [x] Lectures de `source_contribution_structures` réunies en fragments communs (6703ac4bb).
- [x] Valeur `address_list` de l'enum `perimeter_evidence`, indice lié au document : adresses concaténées, adresses des enregistrements sources marqués à adresses du périmètre minoritaires. Leurs contributions sources perdent l'indice `address` (0847c5b77).
- [x] Rattachement des contributions hors du périmètre d'une publication à indice `address_list` (079dc4a7d).
- [x] Effet sur le stock.
- [x] Reprise : `run_pipeline --from affiliations`. 52 publications ont l'indice `address_list`, dont 3 par ce seul indice. Dans ces publications, 4 contributions hors du périmètre sont rattachées par le nom à une personne ancrée, 29 par un identifiant à attribution en attente.

### Phase 4 — Documentation

- [ ] Mise à jour de la documentation : normalisation d'OpenAlex.

## Questions ouvertes

- Sens du décalage : W2807034532, à auteur manquant, contient un auteur collectif en dernière position. La règle le corrige dans le sens d'un auteur inséré.

# Workflow admin

Les tâches d'administration, avant et après un run du pipeline. Chaque écran est décrit dans sa page : [référentiels](01-referentiels.md), [adresses](02-adresses.md), [pipeline](03-pipeline.md).

## En amont du pipeline

### Définition des structures

`structures`, en session d'administration

Le [moissonnage](../../glossaire/02-application.md#moissonnage) nécessite des **structures** :

* Créer les structures à moissonner.
* Renseigner leurs relations, comme la [tutelle](../../glossaire/01-metier.md#tutelle) d'une université sur un laboratoire.
* Pour le moissonnage, renseigner les identifiants de structure (au moins pour l'établissement de tutelle) :
    * identifiant [OpenAlex](../../glossaire/01-metier.md#openalex), de forme `I198244214` ;
    * [theses.fr](../../glossaire/01-metier.md#thesesfr) : PPN de l'établissement (ex. : `252404955`) ;
    * numéro [SIREN](../../glossaire/01-metier.md#siren) pour [ScanR](../../glossaire/01-metier.md#scanr) (ex. : `130028061`) ;
    * graphies des [déposants](../../glossaire/01-metier.md#déposant) de brevets pour [OPS](../../glossaire/01-metier.md#ops) (ex. : `UNIV CLERMONT AUVERGNE`) ;
    * forme de nom standardisée [WoS](../../glossaire/01-metier.md#web-of-science-wos) (ex. : `Univ Clermont Auvergne`) ;
    * code de [collection HAL](../../glossaire/01-metier.md#collection-hal) (ex. : `PRES_CLERMONT`) ;
    * mots-clés cherchés dans les affiliations [DataCite](../../glossaire/01-metier.md#datacite) (ex. : `Clermont, Auvergne`).

    Chaque champ peut contenir plusieurs identifiants séparés par des virgules.

* Pour chaque structure à identifier dans les publications, renseigner les **formes de nom** à détecter dans les adresses. On peut commencer par les plus évidentes (nom complet, acronyme, numéro d'UMR). Le [contrôle des affiliations](#contrôle-des-affiliations) permet ensuite de les affiner.

> Une forme **ambiguë** (acronyme, numéro d'UMR partagé) peut recevoir une contrainte de contexte : elle identifie la structure seulement si une autre structure, prise dans une liste, est détectée dans la même adresse.
>
> Exemple : la forme *LMV* identifie le *Laboratoire Magmas et Volcans* seulement si l'UCA ou le site clermontois sont identifiés dans l'adresse.
>
> ```Université Clermont Auvergne, CNRS, F-63000 Clermont-Ferrand, IRD, OPGC, LMV, France``` => UCA identifiée => laboratoire identifié par la forme « LMV »
>
> ```LMV - Laboratoire de Mathématiques de Versailles (Bâtiment Fermat - UFR de sciences 45 avenue des Etats-Unis 78035 VERSAILLES - France)``` => pas d'identification

> Une forme trop permissive peut être complétée par des formes **excluantes** : une adresse qui contient une forme excluante n'identifie pas la structure.
>
> Exemple : l'*UMR Territoires* est identifiée par le mot *territoires*, à condition que l'UCA soit reconnue dans l'adresse. La forme excluante *territoires uranifères* évite une fausse identification : ```Université Clermont Auvergne, CNRS, GEOLAB, Clermont-Ferrand 63000, France; LTSER "Zone Atelier Territoires Uranifères", Clermont-Ferrand, Aubière F-63000, France``` => pas d'identification, malgré *territoires* + *Université Clermont Auvergne*.

### Configuration du pipeline

Les années, les périmètres et les délais de réinterrogation des sources se règlent dans `admin/config`.

#### Années

L'année de début fixe la première année moissonnée par le [mode complet](../../exploitation/03-pipeline.md#lancement).

#### Délais de réinterrogation

Au-delà d'un délai réglable en jours, le pipeline interroge de nouveau une source :

- un document non revu depuis ce délai est cherché de nouveau dans sa source ;
- un identifiant introuvable dans une source y est cherché de nouveau ;
- le [statut open access](../../glossaire/02-application.md#statut-open-access) d'une publication est vérifié de nouveau auprès d'[Unpaywall](../../glossaire/01-metier.md#unpaywall) ;
- le fichier du [DOAJ](../../glossaire/01-metier.md#doaj) est téléchargé de nouveau.

#### Périmètres

Un [périmètre](../../glossaire/02-application.md#périmètre) se définit par une ou plusieurs structures racines. Il comprend aussi les structures qui en dépendent : les laboratoires dont une racine est tutelle principale, leurs équipes…

Pour moissonner tous les laboratoires d'une université :

- créer l'université et ses laboratoires dans `structures`, avec leurs relations de tutelle ;
- créer un périmètre avec l'université pour structure racine ;
- dans « Rôles des périmètres », choisir ce périmètre pour le moissonnage et pour la création des personnes.

#### Identifiants d'accès aux sources

Les identifiants d'accès aux sources (clé API de WoS, compte ScanR…) se règlent dans l'environnement du serveur : voir la [documentation d'exploitation](../../exploitation/03-pipeline.md#identifiants-daccès-aux-sources). Une source sans identifiants est sautée au lancement, avec un avertissement.

## En aval du pipeline

### Contrôle des affiliations

Après un run, contrôler les [rattachements](../../glossaire/02-application.md#rattachement) des adresses aux structures sur la page des [affiliations](02-adresses.md), puis ajuster les formes de nom de chaque structure. Un rattachement créé à la main signale une forme de nom manquante, un rattachement rejeté une forme trop permissive.

Les formes de nom ajoutées ou supprimées prennent effet au run suivant, y compris pour les adresses déjà en base. Une décision manuelle l'emporte toujours sur la détection automatique.

### Gestion du référentiel de personnes

#### Fusion des doublons

Quand l'auteur d'une publication n'a pas d'identifiant ([PID](../../glossaire/01-metier.md#pid)), la [résolution des personnes](../../pipeline/05-personnes.md) l'identifie par la forme de son nom. Plusieurs formes de nom pour une même personne créent donc des doublons.

Il faut **fusionner** les doublons, en particulier après les premiers runs. Une fusion transfère à la personne conservée :

- les formes de nom : les rattachements futurs par ces formes aboutissent à cette personne ;
- les identifiants ;
- les publications.

Deux personnes présentes dans le [SI RH](../../glossaire/02-application.md#si-rh) ne fusionnent pas.

La file des doublons par nom, dans la liste des personnes, présente les paires candidates : doublons probables en tête, homonymes en fin. Pour chaque paire, on fusionne vers la personne à conserver, ou on marque la paire comme distincte, ce qui la retire de la file.

#### Détachement des contributions attribuées à tort

Une publication attribuée à la mauvaise personne se détache depuis le volet de la personne, par la forme de nom concernée. La contribution détachée rejoint les [contributions orphelines](#contributions-orphelines).

#### Attributions suspectes

L'onglet « [Attributions suspectes](../../glossaire/02-application.md#attribution-suspecte) » de la liste des personnes présente les publications probablement signées par un homonyme, groupées par personne ([détection](../../pipeline/05-personnes.md#attributions-suspectes)). On rejette ou on confirme un groupe entier, ou une publication. Le rejet détache la publication de la personne, et nourrit la détection des publications proches. La confirmation épingle la publication sur la personne, et le groupe sort de la file. La file est recalculée à chaque run.

#### Vérification des identifiants de personne

La [résolution des personnes](../../pipeline/05-personnes.md) rattache aux personnes les identifiants ([ORCID](../../glossaire/01-metier.md#orcid), [IdRef](../../glossaire/01-metier.md#idref), [idHAL](../../glossaire/01-metier.md#idhal)) présents dans les publications.

Un identifiant attribué à une personne est en attente (*pending*) par défaut. Après vérification, on le confirme ou on le rejette depuis le volet de la personne. On peut aussi ajouter à la main un identifiant trouvé sur https://orcid.org/ ou https://www.idref.fr/.

Un identifiant appartient à une seule personne. Il peut être réattribué à une autre personne une fois rejeté.

#### Correction du nom

Le volet de la personne permet de corriger le nom et le prénom venus des sources. Les noms de famille composés sont souvent mal découpés : la première partie du nom passe dans le prénom (Alain Le Grand => prénom « Alain Le », nom « Grand »). Le nom et le prénom sont parfois inversés.

#### Contributions orphelines

La page `admin/orphan-contributions` liste les [contributions](../../glossaire/02-application.md#contribution) de l'établissement sans personne. Deux causes :

- la contribution a été détachée à la main ;
- le pipeline n'a pas pu décider. Le plus souvent, aucun identifiant ne désigne une personne et le nom en désigne plusieurs, fréquent quand le prénom est réduit à l'initiale. Autres causes : identifiants ou [épinglages](../../glossaire/02-application.md#épinglage) contradictoires, candidats tous rejetés ([rattachement des personnes](../../pipeline/05-personnes.md#attribuer-une-contribution-à-une-personne)).

On rattache ces contributions, une par une ou par lot, à une personne existante ou à une personne créée à la main.

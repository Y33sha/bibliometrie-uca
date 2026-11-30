# Sources bibliographiques

*À jour le 2026-12-01.*

Le pipeline moissonne neuf sources bibliographiques. Le paquet de chaque source (`pipeline/ingestion/<source>/`) documente ses requêtes et la lecture de ses champs.

| Source | Couverture | Accès |
|---|---|---|
| [HAL](https://api.archives-ouvertes.fr/docs) | Archive ouverte : publications déposées par les chercheurs | libre |
| [theses.fr](https://theses.fr/api-doc/swagger-ui/index.html) | Portail [ABES](../glossaire/01-metier.md#abes) des thèses françaises, soutenues et en préparation | libre |
| [ScanR](https://scanr.enseignementsup-recherche.gouv.fr/docs/overview) | Portail du ministère de l'Enseignement supérieur et de la Recherche : publications de la recherche française | identifiant et mot de passe, gratuits sur demande par le [formulaire de contact](https://scanr.enseignementsup-recherche.gouv.fr/about/contact) |
| [OpenAlex](https://developers.openalex.org/) | Base bibliométrique ouverte, mondiale | clé API gratuite, ou adresse électronique de contact |
| [Web of Science](https://developer.clarivate.com/apis/wos) | Base bibliométrique commerciale | clé API sur demande, plusieurs jours de délai ; quota annuel fixé par le contrat de l'établissement |
| [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | Agence d'enregistrement des DOI des éditeurs | adresse électronique de contact |
| [DataCite](https://support.datacite.org/docs/api) | Agence d'enregistrement des DOI des données de la recherche : jeux de données, logiciels, preprints, dépôts d'entrepôts (Zenodo, recherche-data-gouv, NAKALA…) | adresse électronique de contact |
| [INSPIRE-HEP](https://github.com/inspirehep/rest-api-doc) | Base de la physique des hautes énergies, tenue par le CERN, DESY, Fermilab, l'IHEP et SLAC | libre |
| [OPS](https://www.epo.org/en/searching-for-patents/data/web-services/ops) | API de l'Office européen des brevets : brevets de tous les offices | clé et secret d'application, gratuits sur inscription ; quota hebdomadaire |

## Modes d'interrogation

| Source | Moissonnage par affiliation | Moissonnage par personne | Recherche par identifiant de document |
|---|---|---|---|
| HAL | collection HAL + année | ORCID, idHAL, IdRef | hal-id, NNT, DOI |
| theses.fr | PPN d'établissement + année de soutenance | — | NNT |
| ScanR | identifiant SIREN + année | ORCID, IdRef | hal-id, DOI |
| OpenAlex | institution + année | ORCID | DOI |
| Web of Science | champ Organization + année | — | DOI |
| Crossref | — | ORCID | DOI |
| DataCite | mot-clé d'affiliation + année | ORCID | DOI |
| INSPIRE-HEP | numéro d'institution, à défaut nom d'affiliation + année | — | — |
| OPS | nom du déposant + année de priorité | — | numéro de brevet |

Le moissonnage par personne interroge les identifiants des personnes présentes dans le SI RH, confirmés ou authentifiés.

## Particularités

- **HAL** donne, pour chaque auteur, des structures de son référentiel, sans texte d'affiliation.
- **theses.fr** donne le rôle de chaque personne (auteur, direction, rapport, jury, présidence du jury) et son PPN IdRef, identifiant partagé avec d'autres sources. Les thèses récentes ont un DOI de l'ABES.
- **ScanR** et **Web of Science** attribuent les ORCID des auteurs par algorithme : le pipeline les écarte. Web of Science est interrogé seulement par un run qui le nomme (`--sources`), car son crédit d'API est limité.
- **OpenAlex** rattache chaque auteur à une entité construite par algorithme, souvent fautive. Le pipeline lit le nom et l'ORCID donnés par la source amont d'OpenAlex. Les réponses paginées s'arrêtent à 100 auteurs par publication.
- **Crossref** fait autorité, après theses.fr, sur les métadonnées de ses DOI. Ses affiliations sont rares : Crossref est interrogé par DOI et par ORCID, sans moissonnage par affiliation.
- **DataCite** : un entrepôt comme Zenodo attribue un DOI à chaque version d'un dépôt, et un DOI concept à l'ensemble des versions. Les DOI d'un entrepôt sans affiliation renseignée, comme NAKALA, entrent par la recherche par DOI et le moissonnage par personne.
- **INSPIRE-HEP** : ses équipes rattachent chaque auteur à ses institutions. Sa liste d'auteurs remplace celle d'OpenAlex pour le même document.
- **OPS** : un enregistrement source est une famille de brevets, c'est-à-dire les demandes déposées dans plusieurs offices pour une même invention. Le nom d'un déposant s'écrit différemment d'un office à l'autre.

Un [exemple de publication](02-exemple-de-publication.md) compare les métadonnées de cinq sources.

# Sources complémentaires et imports

*À jour le 2026-12-01.*

## Sources complémentaires

Les sources complémentaires renseignent les [DOI](../glossaire/01-metier.md#doi), les revues et l'[open access](../glossaire/01-metier.md#open-access). Leurs clients sont dans `pipeline/ingestion/complements/`.

| Source | Apport | Accès |
|---|---|---|
| Unpaywall | [Statut open access](../glossaire/02-application.md#statut-open-access) d'un DOI | adresse électronique de contact |
| [doi.org](../glossaire/01-metier.md#doiorg) | [Agence d'enregistrement](../glossaire/01-metier.md#agence-denregistrement) d'un préfixe DOI ; existence et URL de résolution d'un DOI, seule source de cette URL hors [Crossref](../glossaire/01-metier.md#crossref) et [DataCite](../glossaire/01-metier.md#datacite) | libre |
| [Sudoc](../glossaire/01-metier.md#sudoc) | Titres des revues et liens entre [ISSN](../glossaire/01-metier.md#issn) : titre précédent, titre suivant, supplément | libre, licence Etalab |
| [ISSN International Centre](../glossaire/01-metier.md#issn-international-centre) | ISSN-L de chaque ISSN, sans les ISSN annulés | table publique |
| [DOAJ](../glossaire/01-metier.md#doaj) | Conditions de publication des revues en open access : frais, licence, droits d'auteur | dump public |

## Imports

Les scripts de `interfaces/cli/imports/` chargent les données de l'établissement et des référentiels : l'extraction RH, les frais de publication, les [ORCID](../glossaire/01-metier.md#orcid) authentifiés, le dump [ROR](../glossaire/01-metier.md#ror), le DOAJ et les exports de [Web of Science](../glossaire/01-metier.md#web-of-science-wos). Chaque script documente le format qu'il lit.

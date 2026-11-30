# Sources complémentaires et imports

*À jour le 2026-12-01.*

## Sources complémentaires

Les sources complémentaires renseignent les DOI, les revues et l'open access. Leurs clients sont dans `pipeline/ingestion/complements/`.

| Source | Apport | Accès |
|---|---|---|
| Unpaywall | Statut open access d'un DOI | adresse électronique de contact ; 100 000 requêtes par jour |
| doi.org | Agence d'enregistrement d'un préfixe DOI ; existence et URL de résolution d'un DOI, seule source de cette URL hors Crossref et DataCite | libre |
| Sudoc | Titres des revues et liens entre ISSN : titre précédent, titre suivant, supplément | libre, licence Etalab |
| ISSN International Centre | ISSN-L de chaque ISSN, sans les ISSN annulés | table publique |
| DOAJ | Conditions de publication des revues en open access : frais, licence, droits d'auteur | dump public |

## Imports

Les scripts de `interfaces/cli/imports/` chargent les données de l'établissement et des référentiels : l'extraction RH, les frais de publication, les ORCID authentifiés, le dump ROR, le DOAJ et les exports de Web of Science. Chaque script documente le format qu'il lit.

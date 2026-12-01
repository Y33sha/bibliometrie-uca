# Modèle de données

*À jour le 2026-12-01.*

Le modèle sépare les données des sources et le référentiel déduit par le pipeline.

| Niveau | Notion | Table | Définition |
|---|---|---|---|
| source | enregistrement source | `source_records` | Description d'un document par une source ([HAL](../glossaire/01-metier.md#hal), [OpenAlex](../glossaire/01-metier.md#openalex), [Crossref](../glossaire/01-metier.md#crossref)…) |
| source | contribution source | `source_contributions` | Personne nommée par la source dans un enregistrement source, avec son [rôle](../glossaire/02-application.md#rôle-de-contributeur) (auteur, direction de thèse, jury…) |
| référentiel | publication | `publications` | Document unique, qui réunit les enregistrements sources qui le décrivent |
| référentiel | contribution | `contributions` | Participation d'une personne à une publication, qui réunit ses contributions sources |
| référentiel | personne | `persons` | Personne réelle, identifiée à travers les sources |
| référentiel | structure | `structures` | Établissement, [unité de recherche](../glossaire/01-metier.md#unité-de-recherche), équipe, fédération, site ou service |

```mermaid
flowchart TB
    subgraph sources["Sources"]
        staging --> source_records --> source_contributions
        source_contributions --> addresses
    end
    subgraph referentiel["Référentiel"]
        publications
        contributions
        persons
        structures
        perimeters
    end
    subgraph edition["Édition"]
        serials --> publishers
        monographs --> serials
        platforms
    end
    source_records -->|résolution| publications
    source_contributions -->|alignement| contributions
    contributions --> publications
    contributions -->|rattachement| persons
    addresses -->|reconnaissance| structures
    perimeters --> structures
    publications --- edition
```

Chaque domaine a son schéma PostgreSQL. Le `search_path` de la base liste ces schémas, et les requêtes nomment les tables sans leur schéma.

`infrastructure/db/tables.py` déclare les tables et leurs colonnes, avec leurs commentaires. L'instantané `infrastructure/db/schema.sql` donne le schéma complet.

## Pages

- [Entités](02-entites.md) : les entités du référentiel et leurs liens
- [Entrées et décisions humaines](03-entrees-et-decisions.md) : données que le pipeline ne recalcule jamais
- [Données dérivées](04-donnees-derivees.md) : vues matérialisées, colonnes recopiées, traitement incrémental

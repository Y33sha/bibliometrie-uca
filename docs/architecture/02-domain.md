# Domain — noyau métier

*À jour le 2026-12-01.*

Le noyau contient les règles métier. Il n'ouvre aucune connexion, ignore la base et le protocole HTTP, et importe seulement la bibliothèque standard. Un contrat d'import-linter le vérifie.

Le [modèle de données](../donnees/01-vue-d-ensemble.md) définit chaque entité. Les docstrings de chaque module, publiées dans la référence du code, décrivent ses règles.

## Entités

| Classe | Module | Entité |
|---|---|---|
| `SourceRecord` | `domain/source_records/` | [enregistrement source](../donnees/02-entites.md#publications-et-contributions) |
| `Publication` | `domain/publications/` | [publication](../donnees/02-entites.md#publications-et-contributions) |
| `IdentifierAttribution` | `domain/persons/` | attribution d'un identifiant à une [personne](../donnees/02-entites.md#publications-et-contributions) |
| `Perimeter` | `domain/perimeters/` | [périmètre](../donnees/02-entites.md#structures-et-périmètres) |
| `Serial` | `domain/serials/` | [publication en série](../donnees/02-entites.md#édition) |

## Value objects

Les value objects sont immuables, et égaux quand leur contenu est égal. Les identifiants en sont l'essentiel : ceux des documents (`domain/documents/identifiers.py`), des personnes (`domain/persons/identifiers.py`) et des structures (`domain/structures/identifiers.py`).

## Chargement des entités

Une entité se charge en objet là où le traitement porte sur une entité à la fois. Les éditions de l'administration chargent, modifient et enregistrent l'entité éditée, par le `find_by_id` de son repository. `refresh_from_sources` recalcule une `Publication` depuis ses enregistrements sources.

Les traitements en masse du pipeline opèrent en SQL sur tout le corpus : résolution des affiliations, des publications et des personnes.

Une entité en référence une autre par son identifiant : `Serial.publisher_id`, `Perimeter.root_structure_ids`. Le chargement d'une entité s'arrête donc à ses propres value objects.

# Données dérivées

*À jour le 2026-12-01.*

Les données dérivées recopient ou agrègent d'autres tables, pour épargner aux lectures des jointures et des agrégations coûteuses :

- les vues matérialisées, rafraîchies par le pipeline, jamais écrites directement (liste dans la docstring de `infrastructure/db/tables.py`) ;
- les colonnes recopiées : indices de périmètre, pays, nombres de publications. Chaque tâche du pipeline déclare les colonnes qu'elle écrit (`Task.writes`).

## Incrémental ou recalcul complet

Les phases coûteuses retraitent seulement ce qui a changé depuis la dernière exécution. Une file d'attente du schéma `queues` liste les lignes à reprendre (`infrastructure/db/queues.py`). Deux marques sont des colonnes : `authors_hash` vide sur `source_records` pour les contributions sources à resynchroniser, `subjects_ingested_at` vide sur `publications` pour les sujets à ingérer.

Le mode incrémental suppose que l'état antérieur est correct. Une règle modifiée laisse donc des dérivés calculés selon l'ancienne règle, jamais marqués. Les [options de reconstruction](../exploitation/03-pipeline.md#reconstructions) marquent tout le stock. Le traitement ordinaire applique ensuite la règle modifiée.

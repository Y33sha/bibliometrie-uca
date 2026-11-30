# Architecture

*À jour le 2026-12-01.*

## Deux programmes, une base

Le code contient deux programmes qui communiquent seulement par la base PostgreSQL.

- **L'application web** (`interfaces/api/` et `interfaces/frontend/`) : un processus FastAPI permanent, qui répond aux requêtes des utilisateurs. Elle sert les pages, les listes, les tableaux de bord et les exports CSV.
- **Le pipeline** (paquet `pipeline/`, commande `run_pipeline`) : un traitement par lots, lancé par un ordonnanceur. Il moissonne les sources et en déduit le référentiel.

```
  sources externes
        │
        ▼  moissonnage
  ┌──────────────┐                ┌──────────────┐               ┌───────────────┐
  │   pipeline   │ ── écrit ────► │  base        │ ── lit ─────► │  application  │ ◄── utilisateurs
  │   (batch)    │                │  PostgreSQL  │               │  web (API     │
  │              │ ◄── relit ──── │              │ ◄── écrit ─── │  + frontend)  │
  └──────────────┘                └──────────────┘               └───────────────┘
```

Les données saisies dans l'administration (structures, périmètres, configuration, décisions humaines) sont des entrées relues et conservées par le pipeline à chaque exécution.

## Couches

Le code de l'application web suit une architecture hexagonale. Le pipeline, traitement par lots, se tient hors de ces couches.

- `domain/` contient les règles métier, sans entrée-sortie. Toutes les autres parties l'importent.
- `application/` contient les services d'écriture. Ils atteignent l'extérieur par des ports (`Protocol`) déclarés dans `application/ports/`.
- `infrastructure/` contient les adaptateurs sortants : SQL, journalisation. Ses repositories implémentent les ports de `application/ports/repositories/`.
- `interfaces/` contient les adaptateurs entrants : routes HTTP, frontend, scripts en ligne de commande. Son composition root instancie les implémentations des ports et les remet aux services.
- `pipeline/` contient les phases du traitement par lots. Il importe `domain/` et `infrastructure/`. Seul `interfaces/` l'importe, par `pipeline/public.py`. Ses recalculs implémentent les ports de `application/ports/pipeline/` ([page](06-pipeline.md)).

```
┌───────────────────────┐                     ┌────────────────────────┐
│ interfaces/           │                     │ pipeline/              │
│ routes, frontend, CLI │───── public.py ────►│ phases et tâches       │
│ composition roots     │                     └───┬────────────────┬───┘
└──┬────────────────┬───┘                         │                │
   │                ▼                             ▼                │
   │          ┌────────────────────────────────────────────┐       │
   │          │ infrastructure/                            │       │
   │          │ SQL, journalisation                        │       │
   │          └──────────────────────┬─────────────────────┘       │
   ▼                                 │                             │
┌───────────────────────┐            │                             │
│ application/          │            │                             │
│ services │ ports      │            │                             │
└───────────┬───────────┘            │                             │
            ▼                        ▼                             ▼
┌──────────────────────────────────────────────────────────────────────┐
│ domain/   règles métier, sans entrée-sortie                          │
└──────────────────────────────────────────────────────────────────────┘
```

Les flèches sont les imports. Un port est un `Protocol` : ses implémentations le satisfont sans importer `application/`.

## Contrats d'import

Des contrats `import-linter` vérifient ces règles, et d'autres plus fines : l'API n'atteint aucun client réseau ni aucun lanceur de processus, le noyau d'exécution du pipeline ignore les modules des phases. `pyproject.toml` déclare chaque contrat, avec le commentaire qui le justifie.

## Pages

- [`domain/`](02-domain.md)
- [`application/`](03-application.md)
- [`infrastructure/`](04-infrastructure.md), avec les transactions
- [`interfaces/`](05-interfaces.md), avec les composition roots
- [`pipeline/`](06-pipeline.md)
- [Tests](07-tests.md)

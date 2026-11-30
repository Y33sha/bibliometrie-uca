# Interfaces — adaptateurs entrants

*À jour le 2026-12-01.*

`interfaces/` reçoit les demandes extérieures et les traduit en appels aux services : HTTP pour l'API et le frontend, ligne de commande pour les scripts.

## Contenu

- **`api/`** — l'application FastAPI.
  - `app.py` assemble les routers, la traduction des erreurs métier en codes HTTP, et les middlewares (authentification des écritures, plafonds de lecture, en-têtes de sécurité, journalisation des requêtes) ;
  - `routers/` contient un module par ressource, `models/` les corps des requêtes d'écriture ;
  - `deps.py` contient les fabriques reçues par les routes via `Depends`.
  - S'y ajoutent la session d'administration (`session.py`), les limiteurs de débit (`rate_limit.py`) et le service du frontend buildé (`spa.py`).
- **`frontend/`** — l'application SvelteKit (Svelte 5), servie par l'API une fois buildée.
- **`cli/`** — les programmes lancés en ligne de commande :
  - `imports/` — imports de fichiers externes
  - `maintenance/` — opérations rejouables sur la base
  - `dev/` — outils de développement : artefacts du dépôt (schéma SQL, contrat OpenAPI, seed), migrations, instances, captures d'écran
  - `oneshot/` — scripts écrits pour une seule exécution, conservés comme trace

## Composition roots

Un composition root instancie les adaptateurs concrets et les remet aux services. Le reste du code reçoit ses dépendances en paramètre.

- L'API en a deux. `app.py` construit l'engine au démarrage et le libère à l'arrêt. Les fabriques de `deps.py` construisent les lectures et les services d'écriture sur la connexion de la requête, et les routes les reçoivent par `Depends`.
- Chaque programme en ligne de commande est son propre composition root. Dans `run_pipeline`, la fonction de chaque tâche instancie ses requêtes et ses clients. Un script qui appelle un service d'écriture le construit par la fabrique de `deps.py`, sur sa propre connexion.

## Routes synchrones

Les routes sont synchrones : FastAPI les exécute dans le threadpool d'anyio. Les fonctions `async` sont seulement celles qu'impose Starlette (cycle de vie, gestionnaires d'erreurs, middlewares), et aucune ne touche la base.

La concurrence de l'API est donc celle du threadpool, dimensionné par `API_THREADPOOL_SIZE`. Le plafond du pool de connexions (`DB_POOL_MAX`) doit être au moins égal.

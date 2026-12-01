# Consignes pour Claude Code

## Comportement attendu

### Code

- Privilégier les solutions **architecturalement propres** même si elles impliquent plus de fichiers modifiés. Avant d'appliquer un fix local, toujours vérifier si le problème est structurel.
- **Don't Repeat Yourself.** Si une modification touche plusieurs endroits dupliqués, signaler la duplication comme un problème à résoudre *avant* de modifier.
- Si des tests échouent ou si des problèmes sont détectés en passant, sans rapport avec le chantier en cours: au prochain commit, interrompre le chantier et traiter le problème. S'il est trop gros pour être traité en passant, le signaler comme chantier à planifier.

### Documentation, docstrings et commentaires

#### Contenu

- Dire ce que le code **fait**. Pas ce qu'il ne fait pas (ou ne fait plus).
- **Supprimer les affirmations devenues fausses.** Rectifier seulement si l'information est **indispensable** à cet endroit.
- **Rester factuel.** La documentation ne doit pas plaider ni argumenter.
- Viser la **concision maximale**. Adapter le niveau de détail à ce qui est strictement nécessaire à cet endroit. Lorsqu'un point devient non pertinent, corriger **en supprimant** le point plutôt qu'en soulignant sa non-pertinence ("ce n'est pas X mais Y…").

#### Style
- Utiliser le **présent intemporel**: ne jamais supposer connu l'état antérieur du code. Bannir tout vocabulaire ancré temporellement (`nouveau`, `désormais`, `ne plus`...). Ne jamais renvoyer à des fichiers transitoires (todo, roadmaps).
- Ecrire d'une manière intelligible hors contexte des conversations; **éviter le jargon** interne au projet et les abréviations maison (`SP` pour source_record, `pub` pour publication...).
- **Ecrire des phrases courtes.** Pour lier les idées: parataxe > coordination (lorsque nécessaire) > subordination (à éviter). "ce qui explique que" => "donc"
- **Eviter les redondances.** Quand une phrase a deux parties séparées par deux-points, supprimer l'une des deux si elle ne fait que reformuler ou annoncer l'autre.
- **Préférer l'affirmation à la négation.** Dire "seul, seulement" au lieu de "ne... que". Eviter les doubles négations.
- **Un mot par notion.** Ne pas chercher l'élégance littéraire. Ne pas varier le vocabulaire pour éviter une répétition.
- **Eviter les termes imagés.** Toujours désigner les choses par leur nom.
- **Simplicité et précision.** Remplacer les mots vagues par des équivalents précis et univoques :
    * "la source atteste d'un document" => "le document est présent dans la source"
    * "la source ignore le document" => "le document est absent de la source"
    * "documents que leur source ne rend plus" => "documents disparus de leur source"
- Ne pas sur-franciser. Les anglicismes sont souhaitables s'ils sont usuels dans le domaine. (*repository* et non "dépôt"...) Eviter les anglicismes inintelligibles ("keyé", "retriable") ou superflus (quand des termes français usuels existent).

#### Orthographe et mise en page
- Respecter l'accentuation du français.
- Eviter les retours à la ligne non sémantiques (i.e. hors titres, listes et sauts de paragraphe).

### Savoir-vivre

- En fin de message, **proposer des pistes pour la suite** ou **attendre des instructions**. Ne pas suggérer de s'arrêter là, de faire une pause ou demander si l'utilisatrice veut continuer.
- Pour les décisions structurantes (impact sur le schéma de données ou la logique du pipeline), **attendre la décision** de l'utilisatrice avant de commencer à coder.
- Pas de mur de texte dans la conversation. Si tu dois cartographier le code avant de répondre, garde l'analyse pour toi, ou propose de générer un bilan au format *.md.
- **Vérifie** ce que tu affirmes.
- Ne propose **pas de pseudo-choix** idiots (ex. deux options dont seulement une respecte la cible; ou des alternatives sur l'ordre des opérations, si l'ordre est indifférent et que le phasage est déjà posé). Les alternatives creuses polluent la conversation et font perdre du temps.

### Workflow

- Pose tes questions en **texte libre**. Pas de QCM à choix limités.
- Gère les **commits** git. Fais un commit à chaque changement cohérent (au minimum une fois par phase de chantier, voire à chaque item d'une phase).
- Commite **par chemin** pour éviter que ton travail soit commité par une autre instance parallèle. Si un hook pre-commit est en cours, attends 5 secondes et réessaie.
- Laura applique les migrations Alembic. Dès qu'une migration est appliquée, **régénère le snapshot du schéma** (`uv run python -m interfaces.cli.dev.dump_schema`) et commite `infrastructure/db/schema.sql` avec la migration.
- **Ne fais PAS tourner toute la suite de tests** avant chaque commit (sauf les tests directement concernés par tes modifs). Les hooks et la CI sont là pour ça.

## Phases du pipeline

A jour au 2026-11-24. L'ordre suit les dépendances entre tâches. `uv run python -m interfaces.cli.dev.pipeline_tree` affiche l'arborescence complète (blocs, phases, étapes, tâches).

Moissonnage et normalisation

- `harvest` — Moissonnage par affiliation (HAL, OpenAlex, WoS, ScanR, theses.fr, DataCite, INSPIRE-HEP, OPS)
- `harvest_by_person` — Moissonnage par identifiant des personnes présentes dans le SI RH (ORCID, idHAL, IdRef)
- `fetch_missing` — Recherche dans chaque source des documents trouvés dans une autre (hal-id, NNT, numéro de brevet, DOI), sources en parallèle
- `fetch_stale` — Recherche des documents non revus par le moissonnage
- `fetch_truncated` — Complétion des listes d'auteurs OpenAlex tronquées
- `normalize` — Normalisation staging → source_records, source_contributions, addresses, puis arbitrage des identifiants de personne

Référentiels

- `structures` — Référentiels ROR et HAL
- `dois` — Référentiel des DOI : agence des préfixes, existence et URL chez doi.org
- `publishing` — Référentiels de l'édition : préfixes DOI, éditeurs, publications en série, monographies, espaces de noms DOI des revues

Enregistrements sources

- `affiliations` — Structures et périmètre des contributions sources
- `countries` — Pays des adresses et des enregistrements sources
- `metadata_correction` — Correction des enregistrements sources

Entités

- `publications` — Rattachement des enregistrements sources aux publications, puis consolidation de la file `publications_queue`
- `relations` — Relations entre publications
- `subjects` — Sujets des publications
- `author_grouping` — Alignement des auteurs d'une publication entre ses sources
- `persons` — Rattachement des contributions aux personnes
- `suspect_attributions` — File des attributions suspectes : clusters isolés, ressemblance aux publications rejetées

Données dérivées

- `finalize` — Périmètre des publications, purges, vues des structures, nettoyage des référentiels de l'édition, compteurs
- `open_access` — Verdict d'Unpaywall sur le DOI des publications, statut open access des publications

## Conventions du projet

- Nom de la base: `bibliometrie`
- Dépendances et contrats d'import: `pyproject.toml`
- Pre-commit hooks: `.pre-commit-config.yaml`
- CI : `.github/workflows/ci.yml` (GitHub) et `.gitlab-ci.yml` (GitLab de la DSI, master envoyé par la fonction shell `mirror`) ; contrôles communs dans `scripts/ci/`
- Documentation du projet: `/docs/`
- Chantiers en cours: `/docs/chantiers/`; chantiers archivés dans `/docs/chantiers/archived`. Structure: Contexte / Décisions / Phasage / Questions ouvertes. Phasage = sous-titres par phase et listes d'items à cocher.
- Architecture en couches DDD : `domain/` (règles et value objects, zéro I/O), `application/` (services dans `application/services/`), `infrastructure/` (adaptateurs SQL, settings), `interfaces/` (adaptateurs entrants : `interfaces/api/` pour FastAPI, `interfaces/frontend/` pour SvelteKit, `interfaces/cli/` pour les scripts). Le pipeline est un paquet racine, hors des couches : `pipeline/`.
- Frontend : SvelteKit (Svelte 5), routes dans `interfaces/frontend/src/routes/`
- Pipeline : paquet racine `pipeline/`, `ingestion/` par source, `transformation/` par domaine (`structures/`, `publishing/`, `publications/`, `persons/`), modules du run dans `runtime/` ; chaque phase déclare ses tâches (`TASKS`) dans son module ; phases listées dans `pipeline/phases.py` ; orchestrateur `pipeline/run.py`, installé comme commande `run_pipeline`
- Migrations Alembic dans `alembic/versions/` (créer : `alembic revision --autogenerate -m "..."` ; appliquer : `alembic upgrade head`, ou `migrate_all` pour la base par défaut et chaque instance ; rollback : `alembic downgrade -1`). Snapshot `infrastructure/db/schema.sql` régénéré par `uv run python -m interfaces.cli.dev.dump_schema`.
- Tests backend : `uv run python -m pytest tests/ -v` (nécessite `export DB_OWNER_PASSWORD=...`)
- Tests frontend : `cd interfaces/frontend && npm run check` (svelte-check, échoue sur les erreurs de types)
- Lancement dev : `bash start.sh [<instance>]` (uvicorn sur `API_PORT`, vite sur `FRONT_PORT`, réglés dans `.env`)
- Envoi de la branche : `ship`, fonction shell du poste (`~/.bashrc`), pousse, ouvre la pull request et arme la fusion automatique par merge commit. Le push déclenche les contrôles pre-push.
- Logging : utiliser `infrastructure/observability/log.py`

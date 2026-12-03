# Chantier — Page d'administration du pipeline

## Contexte

Le pipeline tourne par crontab. La page `admin/pipeline` sert à suivre ses runs : statut de chaque phase, métriques, motif d'un échec.

## Décisions

## Phasage

### Phase 1 — Défauts relevés

- [x] `harvest_by_person` : même table par source que `harvest` (b5d44ca8e).
- [ ] Motif d'un échec : le message de l'exception, sans la requête SQL ni ses paramètres. La trace complète reste dans le journal.
- [ ] Phase en échec : résumé sans tirets à la place des valeurs absentes (« résolus en — publications »).
- [ ] `fetch_missing` : colonnes Màj et Inchangés. Une ligne « 2 interrogés, 1 nouveau, 0 introuvable » se lit alors seule.

## Questions ouvertes

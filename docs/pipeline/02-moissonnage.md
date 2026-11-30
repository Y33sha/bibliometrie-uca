# Moissonnage

*À jour le 2026-11-30.*

Le moissonnage écrit dans `staging` les documents renvoyés par les [sources](../sources/01-sources-bibliographiques.md). La phase `normalize` les convertit en [enregistrements sources](../donnees/02-entites.md#publications-et-contributions), contributions sources et adresses. Elle traduit les données de chaque source dans un vocabulaire commun : type de document, langue, licence, forme des identifiants.

## Retrouver tous les documents

Chaque source déclare ses propres affiliations, souvent incomplètes ou erronées. Un document du périmètre peut donc être absent du moissonnage par affiliation d'une source, et présent dans une autre. Quatre recherches se complètent :

- `harvest` interroge chaque source sur les structures du [périmètre](03-affiliations.md) ;
- `harvest_by_person` interroge les sources sur les identifiants des personnes présentes dans le SI RH : ORCID, idHAL, IdRef ;
- `fetch_missing` cherche dans chaque source les documents trouvés dans une autre, par DOI, hal-id, NNT ou numéro de brevet ;
- `fetch_stale` cherche de nouveau les documents non revus depuis un délai.

Un document disparu de sa source perd son enregistrement source à la normalisation suivante.

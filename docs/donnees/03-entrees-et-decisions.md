# Entrées et décisions humaines

*À jour le 2026-12-01.*

Le pipeline déduit le référentiel de ses entrées : documents moissonnés, décisions de l'administration, imports et configuration. Il recalcule les données déduites. Les décisions et les imports sont les seules données qu'aucun run ne reconstitue.

## Décisions de l'administration

| Décision | Tables |
|---|---|
| Épinglage d'une contribution source à une personne | `confirmed_source_contributions` |
| Rejet d'une personne pour une publication | `rejected_contributions` |
| Fusion manuelle de publications | `manual_merges`, `manual_merge_source_records` |
| Statut d'un identifiant ou d'une forme de nom | `person_identifiers`, `person_name_forms` |
| Personnes déclarées distinctes, exclusion d'une personne | `distinct_persons`, `persons.exclusion` |
| Rattachement d'une adresse à une structure, pays d'une adresse | `address_structures`, `address_country_candidates` |
| Champs d'une publication en série, rattachement d'une série par son titre | `serials.manual_fields`, `serial_title_decisions` |
| Fusion de personnes, de publications en série, de monographies ou d'éditeurs | `merge_redirects` |
| Structures, formes de nom, périmètres, configuration | `structures`, `structure_name_forms`, `perimeters`, `config` |

Les verdicts sur les attributions suspectes s'enregistrent en rejets ou en épinglages.

## Imports

Les scripts de `interfaces/cli/imports/` chargent l'extraction RH, les ORCID authentifiés, les frais de publication et le dump ROR. `infrastructure/db/seed.sql` charge les pays, les langues et les noms de lieux.

## Décisions et recalcul

Une décision reste attachée à son objet quand le pipeline recalcule :

- **clé naturelle** : un rejet et une fusion manuelle s'enregistrent sous la clé `(source, source_id)` des enregistrements sources. Ils suivent ces enregistrements sources d'une publication à l'autre, et ils s'appliquent au retour d'un enregistrement source disparu ;
- **identifiant stable** : les publications, les contributions et les contributions sources gardent leur identifiant quand le pipeline les recalcule. Un épinglage reste ainsi sur sa contribution source ;
- **redirection de fusion** : l'identifiant d'une entité absorbée par une fusion redirige vers l'entité conservée (`merge_redirects`).

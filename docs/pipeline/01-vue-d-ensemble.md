# Pipeline

*À jour le 2026-11-30.*

Le pipeline moissonne les sources, normalise leurs données, puis en déduit les publications, les contributions et les personnes du référentiel. Le [guide d'exploitation](../exploitation/03-pipeline.md) décrit son lancement et ses options.

Le [déroulement du pipeline](deroulement.html) montre le circuit des données, des sources aux personnes. Chaque tâche de la page renvoie à son code.

- [Moissonnage](02-moissonnage.md) : retrouver tous les documents du périmètre, quand chaque source déclare ses propres affiliations.
- [Périmètre](03-perimetre.md) : décider quelles contributions relèvent des structures étudiées.
- [Publications](04-publications.md) : reconnaître le même document d'une source à l'autre.
- [Personnes](05-personnes.md) : aligner les auteurs d'une publication d'une source à l'autre, puis attribuer chaque contribution à une personne.

## Entrées et données déduites

Les entrées du pipeline persistent d'un run à l'autre : documents moissonnés, décisions de l'administration, données importées comme le référentiel RH. Le reste se déduit de ces entrées.

Les publications, les contributions et les contributions sources gardent leur identifiant quand le pipeline les recalcule. Une décision humaine reste ainsi attachée à son objet : épinglage d'une contribution source, correction d'une publication.

Les corrections des enregistrements sources, l'alignement des auteurs, l'arbitrage des identifiants de personne et les relations entre publications repartent de leurs entrées à chaque traitement. Leur résultat est indépendant de l'ordre d'arrivée des documents. Le rattachement d'une contribution à sa personne persiste d'un run à l'autre, jusqu'à sa [redécision](05-personnes.md#redécision).

## Traitement incrémental

Les étapes coûteuses traitent seulement ce qui a changé depuis le run précédent, inscrit dans des [files d'attente](../donnees/09-donnees-derivees.md#incrémental-ou-recalcul-complet). Une règle modifiée s'applique au stock par une [option de reconstruction](../exploitation/03-pipeline.md#reconstructions).

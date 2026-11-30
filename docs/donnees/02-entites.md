# Entités

*À jour le 2026-12-01.*

## Enregistrements sources

Un enregistrement source est la description d'un document par une source : HAL, OpenAlex, Web of Science, ScanR, OPS, theses.fr, Crossref, DataCite ou INSPIRE-HEP. Une contribution source est une personne nommée par la source dans un enregistrement source, avec son rôle. Toutes les sources partagent les mêmes tables, et la colonne `source` les distingue.

Seul le pipeline écrit ces tables. Une métadonnée fausse se corrige par une règle de [correction](../pipeline/04-publications.md#corriger-avant-de-regrouper), qui garde la valeur d'origine. Un document disparu de sa source perd son enregistrement source.

## Publications

Une publication réunit les enregistrements sources qui décrivent le même document, quelle que soit leur source. Le preprint d'un article, sa version publiée et ses copies d'archives forment une seule publication. Les jeux de données, les logiciels et les thèses sont aussi des publications.

Une publication a au moins un enregistrement source et un type de document retenu (`OUT_OF_SCOPE_DOC_TYPES`). Les autres conditions de son existence relèvent du [périmètre](../pipeline/03-perimetre.md#créations-et-suppressions).

Un sujet est un terme d'un vocabulaire contrôlé : classement OpenAlex, domaine HAL, vedette RAMEAU, discipline de thèse. Les pages publiques regroupent les sujets de même libellé normalisé, tous vocabulaires confondus : « Chimie » réunit le domaine HAL, la vedette RAMEAU et la discipline de thèse.

## Contributions

Une contribution est la participation d'une personne à une publication. Elle réunit les contributions sources de cette personne, au plus une par enregistrement source de la publication. Elle désigne la personne quand le [rattachement](../pipeline/05-personnes.md) l'a trouvée ; sinon, la contribution est orpheline. Une personne a au plus une contribution par publication.

## Personnes

Une personne est une personne réelle, identifiée à travers les sources. La phase `persons` crée les personnes des contributions du périmètre, et l'import du référentiel RH en crée aussi. Une personne a au moins une contribution du périmètre, une fiche RH ou une décision humaine. Les coauteurs extérieurs au périmètre n'ont donc pas de personne.

Une fiche RH donne les périodes de présence de la personne dans ses unités. Les lectures bornent une période à la fermeture de sa structure. La suite de la période désigne l'héritière de la structure. Une période dans une structure intégrée désigne la structure qui l'intègre.

## Structures, périmètres et adresses

Une structure est un établissement (université, école, CHU, organisme de recherche), une unité de recherche, une équipe, une plateforme, une fédération de recherche, un institut, un site ou un service. Une structure a des dates de validité : elle est fermée après sa date de fin, et une date absente est une borne ouverte. Des relations datées la rattachent à ses structures parentes, comme la [tutelle](../glossaire.md#tutelle) (`domain/structures/relations.py`). Des [filiations](../glossaire.md#filiation) la relient aux structures qui en sont issues : fusion, succession, intégration, essaimage, éclatement (`domain/structures/filiations.py`).

Un périmètre est un ensemble de structures, désigné par ses racines. Il comprend leurs descendantes par les relations qui étendent un périmètre, chacune avec ses intervalles de validité dans le périmètre.

Deux clés de la configuration désignent les périmètres en service. `perimeter_extraction` désigne les structures interrogées au moissonnage et l'appartenance des contributions sources au périmètre. `perimeter_persons` désigne le périmètre de création des personnes.

Une adresse est le texte d'affiliation donné par une source pour une contribution source. Le pipeline y [reconnaît des structures](../pipeline/03-perimetre.md#indices-de-périmètre).

## Édition

Les référentiels de l'édition décrivent où paraissent les publications. Une publication en série réunit des documents sous un même titre : revue, collection d'ouvrages, recueil d'actes, média. Une monographie est un livre ou un volume d'actes. Un éditeur publie les documents et reçoit les frais de publication. Une plateforme héberge des copies sans les publier : entrepôt, serveur de preprints, plateforme d'éditeurs.

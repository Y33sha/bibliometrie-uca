# Pipeline

## Configuration `/admin/config`

Réglages du pipeline : années interrogées, délais de réinterrogation des sources et périmètres. Le [workflow](04-workflow.md#configuration-du-pipeline) décrit chaque réglage.

![Configuration](../../img/screenshots/admin_config.png)

## Pipeline `/admin/pipeline`

Historique des runs du pipeline.

![Historique des runs](../../img/screenshots/admin_pipeline.png)

## Modifications pendant un run

Pendant un run, une modification qui touche les données de la tâche en cours est refusée, avec le nom de la phase. Elle redevient possible à la fin de la phase. Le moissonnage laisse passer toutes les modifications.

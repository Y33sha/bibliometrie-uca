# Adresses

## Affiliations `/admin/addresses`

La [phase `affiliations`](../../pipeline/03-affiliations.md) du pipeline rattache chaque adresse aux structures reconnues par leurs [formes de nom](../../glossaire/02-application.md#forme-de-nom). La page permet de confirmer ou de rejeter chaque [rattachement](../../glossaire/02-application.md#rattachement), un par un ou par lot. Le bouton « Qualité de la détection » liste les rattachements créés ou rejetés à la main ([contrôle des affiliations](04-workflow.md#contrôle-des-affiliations)).

![Affiliations des adresses](../../img/screenshots/admin_addresses.png)

## Onglets Adresses d'une personne et d'une structure

En session d'administration, la fiche d'une personne ou d'une structure à [adresses brutes](../../glossaire/01-metier.md#adresse-brute) a un onglet Adresses. Il montre seulement ces adresses. La phase `affiliations` en écarte les libellés [HAL](../../glossaire/01-metier.md#hal) et les noms seuls.

L'onglet mesure le rattachement des publications dans les bases lues par les classements internationaux : [WoS](../../glossaire/01-metier.md#web-of-science-wos) et [OpenAlex](../../glossaire/01-metier.md#openalex). Il retient seulement les adresses de ces deux sources, sur les articles, les reviews, les communications, les ouvrages et les chapitres. Pour une personne, il lit ses publications. Pour une structure, il lit les publications de ses membres parues pendant leur [période de présence](../../glossaire/02-application.md#période-de-présence) ; une publication datée à l'année ou au mois compte si toute l'année ou tout le mois tombe dans la période. Seules les personnes présentes dans le [SI RH](../../glossaire/02-application.md#si-rh) sont membres.

Un graphique compte, par année, les publications avec adresse. Un clic sur une structure de la légende colore, dans chaque barre, les publications dont une adresse est rattachée à la structure, et affiche leur nombre et leur part sur toutes les années. La légende sélectionne d'office la structure de la fiche, ou, sur la fiche d'une personne, la structure la plus fréquente.

## Pays des adresses `/admin/countries`

Correction des pays des adresses. Une correction se propage aux publications, sans relancer le pipeline.

![Pays des adresses](../../img/screenshots/admin_countries.png)

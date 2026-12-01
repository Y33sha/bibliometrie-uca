# Entités

*À jour le 2026-12-01.*

## Publications et contributions

Une **publication** réunit les **enregistrements sources** qui décrivent le même document dans les différentes sources. Le [preprint](../glossaire/01-metier.md#preprint) d'un article, sa version publiée et ses copies d'archives forment une seule publication.

Chaque enregistrement source liste ses auteurs : ses **contributions sources**. Une **contribution** réunit les contributions sources d'un même auteur. Elle désigne sa **personne** quand le pipeline l'a trouvée.

```mermaid
flowchart LR
    subgraph publication["Publication"]
        hal["Enregistrement source HAL"]
        openalex["Enregistrement source OpenAlex"]
        crossref["Enregistrement source Crossref"]
    end
    hal --> h["Contribution source « Dupont, J. »"]
    openalex --> o["Contribution source « Jean Dupont »"]
    crossref --> c["Contribution source « J. Dupont »"]
    h & o & c --> contribution["Contribution"]
    contribution --> personne["Personne"]
```

Les coauteurs extérieurs au périmètre n'ont pas de personne.

Un **sujet** est un terme d'un vocabulaire contrôlé : [classement OpenAlex](../glossaire/01-metier.md#topics-openalex), [domaine HAL](../glossaire/01-metier.md#domaine-hal), vedette [RAMEAU](../glossaire/01-metier.md#rameau), [discipline de thèse](../glossaire/01-metier.md#discipline-de-thèse). Les pages publiques regroupent les sujets de même libellé.

## Structures et périmètres

Une **structure** est un établissement, une [unité de recherche](../glossaire/01-metier.md#unité-de-recherche), une équipe, un institut, un site ou un service. Les structures se rattachent les unes aux autres : une université est [tutelle](../glossaire/01-metier.md#tutelle) d'un laboratoire, une équipe fait partie d'un laboratoire. Un **périmètre** réunit les structures étudiées : quelques structures racines, et les structures qui en dépendent.

```mermaid
flowchart TB
    subgraph perimetre["Périmètre"]
        universite["Université (racine)"]
        laboratoire["Laboratoire"]
        equipe["Équipe"]
    end
    organisme["Organisme national"]
    universite -->|tutelle| laboratoire
    organisme -->|tutelle| laboratoire
    laboratoire -->|composante| equipe
```

Les structures ont des dates d'ouverture et de fermeture. Une **filiation** relie une structure fermée aux structures qui en sont issues : fusion, succession, intégration, essaimage, éclatement.

```mermaid
flowchart LR
    a["Laboratoire A, fermé fin 2026"] -->|fusion| c["Laboratoire C, ouvert en 2027"]
    b["Laboratoire B, fermé fin 2026"] -->|fusion| c
```

Une **adresse** est le texte d'affiliation d'une contribution source. Le pipeline y reconnaît des structures.

## Édition

Une publication paraît dans une **publication en série** (revue, [collection d'ouvrages](../glossaire/01-metier.md#collection-douvrages), recueil d'[actes](../glossaire/01-metier.md#actes)) ou dans une **monographie** (livre, volume d'actes). L'**éditeur** publie les documents et reçoit les frais de publication. Une **plateforme** héberge des copies sans les publier : [entrepôt](../glossaire/01-metier.md#entrepôt), [serveur de preprints](../glossaire/01-metier.md#serveur-de-preprints).

```mermaid
flowchart LR
    publication["Publication"] --> serie["Publication en série"]
    publication --> monographie["Monographie"]
    monographie -->|collection| serie
    serie --> editeur["Éditeur"]
    monographie --> editeur
```

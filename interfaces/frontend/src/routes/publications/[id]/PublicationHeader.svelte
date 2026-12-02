<script lang="ts">
  import Link2 from "@lucide/svelte/icons/link-2";
  import TriangleExclamationPoint from "@lucide/svelte/icons/triangle-exclamation-point";
  import { resolve } from "$app/paths";
  import DocTypePill from "#lib/components/DocTypePill.svelte";
  import PublicationTitle from "#lib/components/PublicationTitle.svelte";
  import TitleRow from "#lib/components/TitleRow.svelte";
  import { relationTypeLabel, relationTier, relationTierRank } from "#lib/labels.js";
  import { doiUrl, formatPublicationDate } from "#lib/utils.js";
  import type { PubDetail, RelatedPublication } from "./types";

  const {
    pub,
    relations = [],
    onopenDrawer,
  }: {
    pub: PubDetail;
    relations?: RelatedPublication[];
    /** Ouvre le volet de la publication ; fourni en session admin. */
    onopenDrawer?: () => void;
  } = $props();

  // Trié par niveau de gravité (rétractation, erratum, rattachement, secondaire) ; l'ordre d'origine est conservé à l'intérieur d'un niveau (le tri JS est stable).
  const sortedRelations = $derived(
    [...relations].sort(
      (a, b) =>
        relationTierRank[relationTier[a.relation_type] ?? "secondary"] -
        relationTierRank[relationTier[b.relation_type] ?? "secondary"],
    ),
  );

  // Un jeu de données rattachant chacune de ses pièces génère une longue liste de relations. On n'en affiche que les premières (les plus graves, le tri les remonte) et on plie le reste derrière une bascule pour garder le header lisible.
  const RELATION_CAP = 5;
  let showAllRelations = $state(false);
  const visibleRelations = $derived(
    showAllRelations ? sortedRelations : sortedRelations.slice(0, RELATION_CAP),
  );

  // Lien vers la publication liée : interne si elle est au corpus, sinon vers doi.org. Une cible hors corpus a toujours son DOI ; sans lui, le lien reste sans adresse.
  function relHref(r: RelatedPublication): string | undefined {
    if (r.publication_id) return resolve(`publications/${r.publication_id}`);
    return r.doi ? doiUrl(r.doi) : undefined;
  }
</script>

<div class="publication-header">
  <div class="publication-meta">
    {#if pub.doc_type}<DocTypePill docType={pub.doc_type} />{/if}
    <span class="publication-date">{formatPublicationDate(pub.publication_date, pub.publication_date_precision)}</span>
    {#if pub.doi}<span class="publication-doi"><span class="doi-label">DOI</span> <a href={doiUrl(pub.doi)} target="_blank" rel="noopener">{pub.doi}</a></span>{/if}
  </div>
  <div class="publication-title-row">
    <TitleRow onopen={onopenDrawer}>
      <h1 class="publication-title-main"><PublicationTitle titre={pub.title} /></h1>
    </TitleRow>
  </div>

  {#if pub.monograph_id || pub.journal_title || pub.container_title}
    <div class="publication-journal-line">
      <!-- Le livre ou le volume d'actes, puis sa collection ; sans monographie, la revue ou le titre brut du conteneur. -->
      {#if pub.monograph_id}
        <a href={resolve(`monographs/${pub.monograph_id}`)} class="journal-name"><PublicationTitle titre={pub.monograph_title} /></a>
        {#if pub.serial_id}
          <a href={resolve(`journals/${pub.serial_id}`)} class="collection-name">{pub.journal_title}</a>
        {/if}
      {:else if pub.serial_id}
        <a href={resolve(`journals/${pub.serial_id}`)} class="journal-name">{pub.journal_title || pub.container_title}</a>
      {:else}
        <span class="journal-name" class:container={!pub.journal_title}>{pub.journal_title || pub.container_title}</span>
      {/if}
      {#if pub.publisher_name}
        <!-- Le tiret passe à la ligne avec l'éditeur. -->
        <span class="publisher">
          <span class="muted-small">—</span>
          {#if pub.publisher_id}
            <a href={resolve(`publishers/${pub.publisher_id}`)} class="publisher-name">{pub.publisher_name}</a>
          {:else}
            <span class="publisher-name">{pub.publisher_name}</span>
          {/if}
        </span>
      {/if}
    </div>
  {/if}

  {#if sortedRelations.length}
    <div class="rel-banner">
      {#each visibleRelations as r (r.relation_type + (r.publication_id ?? r.doi))}
        {@const tier = relationTier[r.relation_type] ?? "secondary"}
        <a
          class="rel-item tier-{tier}"
          href={relHref(r)}
          target={r.publication_id ? undefined : "_blank"}
          rel={r.publication_id ? undefined : "noopener"}
        >
          <span class="rel-label">
            {#if tier === "danger" || tier === "warning"}
              <TriangleExclamationPoint class="rel-icon" strokeWidth={2.2} />
            {:else}
              <Link2 class="rel-icon" strokeWidth={2.2} />
            {/if}
            <span class="rel-kind">{relationTypeLabel[r.relation_type] ?? r.relation_type}</span>
          </span>
          <span class="rel-title"><PublicationTitle titre={r.title ?? r.doi} /></span>
        </a>
      {/each}
      {#if sortedRelations.length > RELATION_CAP}
        <button type="button" class="btn-text rel-toggle" onclick={() => (showAllRelations = !showAllRelations)}>
          {showAllRelations
            ? "Afficher moins"
            : `Afficher les ${sortedRelations.length - RELATION_CAP} autres`}
        </button>
      {/if}
    </div>
  {/if}

</div>

<style>
  .publication-header {
    margin-bottom: 28px;
  }
  .publication-title-row {
    margin: 12px 0;
  }
  .publication-title-main {
    margin: 0;
    font-size: var(--fs-3xl);
    font-weight: 700;
    line-height: 1.25;
    letter-spacing: var(--tracking-tight);
  }
  .publication-meta {
    display: flex;
    gap: 6px 14px;
    align-items: center;
    flex-wrap: wrap;
    font-size: var(--fs-md);
    color: var(--text-secondary);
  }
  .publication-date {
    font-weight: 600;
  }
  .publication-doi {
    overflow-wrap: anywhere;
  }
  .publication-doi a {
    color: var(--text-secondary);
  }
  .publication-doi a:hover {
    color: var(--accent);
  }
  .doi-label {
    font-size: var(--fs-sm);
    font-weight: 600;
    letter-spacing: var(--tracking-caps);
    color: var(--muted);
  }

  /* Bandeau des relations, en pied de header : volontairement voyant (fond teinté + filet d'accent épais), hiérarchisé par niveau de gravité (couleur + ordre) pour qu'on saisisse au premier coup d'œil qu'une publication est rattachée, corrigée ou rétractée. */
  .rel-banner {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin: 0 0 12px;
  }
  .rel-item {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 10px 14px;
    border-left: 4px solid;
    border-radius: var(--radius);
    text-decoration: none;
  }
  /* Icône + type de relation forment un bloc « libellé » centré ensemble ; il s'aligne sur la première ligne du titre (via `align-items: baseline` du `.rel-item`) et y reste quand le titre passe sur plusieurs lignes. */
  .rel-label {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    flex: none;
  }
  .rel-label :global(.rel-icon) {
    width: 16px;
    height: 16px;
    flex: none;
  }
  .rel-kind {
    text-transform: uppercase;
    font-size: var(--fs-xs);
    font-weight: 700;
    letter-spacing: var(--tracking-caps);
    white-space: nowrap;
  }
  .rel-title {
    font-size: var(--fs-base);
    font-weight: 600;
    color: var(--text);
    min-width: 0;
  }
  .rel-item:hover .rel-title {
    text-decoration: underline;
  }
  /* Bascule « afficher plus / moins » du bandeau : discrète, alignée à gauche comme un lien. */
  .rel-toggle {
    align-self: flex-start;
    margin-top: 2px;
  }
  /* Niveaux : la couleur porte sur le filet, l'icône et le libellé ; le titre reste lisible. */
  .tier-danger {
    background: var(--danger-light);
    border-left-color: var(--danger);
  }
  .tier-danger :global(.rel-icon),
  .tier-danger .rel-kind {
    color: var(--danger);
  }
  .tier-danger:hover {
    background: color-mix(in srgb, var(--danger) 20%, white);
  }
  .tier-warning {
    background: var(--warning-light);
    border-left-color: var(--warning);
  }
  .tier-warning :global(.rel-icon),
  .tier-warning .rel-kind {
    color: var(--warning-text);
  }
  .tier-warning:hover {
    background: color-mix(in srgb, var(--warning) 20%, white);
  }
  .tier-parent {
    background: var(--accent-light);
    border-left-color: var(--accent);
  }
  .tier-parent :global(.rel-icon),
  .tier-parent .rel-kind {
    color: var(--accent);
  }
  .tier-parent:hover {
    background: color-mix(in srgb, var(--accent) 20%, white);
  }
  .tier-secondary {
    background: var(--surface);
    border-left-color: var(--text-faint);
  }
  .tier-secondary :global(.rel-icon),
  .tier-secondary .rel-kind {
    color: var(--muted);
  }
  .tier-secondary:hover {
    background: var(--hover);
  }

  .publication-journal-line {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
    font-size: var(--fs-md);
    margin-bottom: 8px;
  }
  .journal-name {
    font-weight: 500;
  }
  span.journal-name {
    color: var(--text);
  }
  span.journal-name.container {
    color: var(--muted);
    font-weight: 400;
  }
  .collection-name,
  .publisher-name {
    font-size: var(--fs-sm);
  }
  span.publisher-name {
    color: var(--muted);
  }
  .publisher {
    display: inline-flex;
    gap: 10px;
    align-items: center;
  }
</style>

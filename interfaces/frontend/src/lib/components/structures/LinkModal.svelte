<script lang="ts" module>
  /** Lien en cours de saisie : relation (type, début, fin) ou filiation (type, date d'effet). */
  export interface LinkDraft {
    kind: "relation" | "filiation";
    direction: string;
    /** Structure de l'autre extrémité du lien. */
    otherId: number;
    otherLabel: string;
    /** Lien édité ; absent pour une création. */
    key: number | null;
    type: string;
    startDate: string;
    endDate: string;
    effectiveDate: string;
  }
</script>

<script lang="ts">
  import Modal from "#lib/components/Modal.svelte";
  import { FILIATION_TYPES, RELATION_TYPES } from "#lib/structureLinks.js";

  let {
    draft = $bindable(),
    onclose,
    onsubmit,
  }: {
    draft: LinkDraft;
    onclose: () => void;
    onsubmit: () => void | Promise<void>;
  } = $props();

  const types = $derived(draft.kind === "relation" ? RELATION_TYPES : FILIATION_TYPES);
</script>

<Modal
  title={draft.kind === "relation" ? `Relation avec ${draft.otherLabel}` : `Filiation avec ${draft.otherLabel}`}
  maxWidth="420px"
  {onclose}
  {onsubmit}
>
  <label>Type <select class="select" bind:value={draft.type}>
    {#each types as t (t.value)}
      <option value={t.value}>{t.label}</option>
    {/each}
  </select></label>
  {#if draft.kind === "relation"}
    <label>Début <input type="date" bind:value={draft.startDate} /></label>
    <label>Fin <input type="date" bind:value={draft.endDate} /></label>
  {:else}
    <label>Date d'effet <input type="date" bind:value={draft.effectiveDate} required /></label>
    <p class="muted hint">Selon le type, la structure d'origine est fermée la veille de la date d'effet, et la structure issue ouverte à cette date.</p>
  {/if}
  {#snippet actions()}
    <button class="btn" onclick={onclose}>Annuler</button>
    <button class="btn btn-primary" onclick={onsubmit}>{draft.key === null ? "Ajouter" : "Enregistrer"}</button>
  {/snippet}
</Modal>

<style>
  .hint {
    font-size: var(--fs-sm);
    margin-top: 8px;
  }
</style>

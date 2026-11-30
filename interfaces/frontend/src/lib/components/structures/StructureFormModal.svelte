<script lang="ts">
  import Modal from "#lib/components/Modal.svelte";
  import { loadStructureIdSources, structureIdSourceOptions } from "#lib/sources.svelte.js";
  import { STRUCTURE_TYPES } from "#lib/structureTypes.js";
  import type { StructureFormState } from "./types";

  let {
    editMode,
    form = $bindable(),
    onclose,
    onsubmit,
  }: {
    editMode: boolean;
    form: StructureFormState;
    onclose: () => void;
    onsubmit: () => void | Promise<void>;
  } = $props();

  loadStructureIdSources();
</script>

<Modal
  title={editMode ? "Modifier la structure" : "Nouvelle structure"}
  maxWidth="460px"
  {onclose}
  {onsubmit}
>
    <label>Code (unique) <input placeholder="ex: lpc, chu_clermont, site_cezeaux" bind:value={form.code} disabled={editMode} /></label>
    <label>Nom complet <input placeholder="ex: Laboratoire de Physique de Clermont" bind:value={form.name} /></label>
    <label>Acronyme <input placeholder="ex: LPC" bind:value={form.acronym} /></label>
    <label>Type <select class="select" bind:value={form.type}>
      {#each STRUCTURE_TYPES as t (t.value)}
        <option value={t.value}>{t.label}</option>
      {/each}
    </select></label>
    <label>ROR ID <input placeholder="0xxxxxxxxx" bind:value={form.ror} /></label>
    <label>Numéros RNSR <input placeholder="ex: 199412376H, 201722570N" bind:value={form.rnsr} /></label>
    <label>Collection HAL <input placeholder="ex: INSTITUT_PASCAL" bind:value={form.hal} /></label>
    <div class="validity">
      <label>Ouverture <input type="date" bind:value={form.startDate} /></label>
      <label>Fermeture <input type="date" bind:value={form.endDate} /></label>
    </div>
    <details class="api-ids-section">
      <summary>Identifiants API par source</summary>
      {#each structureIdSourceOptions() as src (src.value)}
        <label class="api-id-label">{src.label_fr} <input placeholder="ex: id1, id2" bind:value={form.apiIds[src.value]} /></label>
      {/each}
    </details>
    {#snippet actions()}
      <button class="btn" onclick={onclose}>Annuler</button>
      <button class="btn btn-primary" onclick={onsubmit}>
        {editMode ? "Enregistrer" : "Créer"}
      </button>
    {/snippet}
</Modal>

<style>
  .validity {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .api-ids-section {
    margin-top: 10px;
    padding: 8px;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-hover);
  }
  .api-ids-section summary {
    cursor: pointer;
    font-size: var(--fs-sm);
    color: var(--muted);
    font-weight: 500;
  }
  .api-id-label {
    font-size: var(--fs-sm);
    color: var(--muted);
    margin-top: 6px;
  }
</style>

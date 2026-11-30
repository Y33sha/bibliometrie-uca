<script lang="ts" module>
  /** Structure reliée, avec le libellé de son lien : « tutelle principale », « fusion au 01/01/2027 ». */
  export interface StructureLink {
    /** Identifiant du lien : relation ou filiation. */
    key: number;
    structure: { id: number; code: string; name: string; acronym: string | null; type: string };
    caption: string;
  }

  /** Ligne de la section : une direction du lien (structures parentes, prédécesseurs…). */
  export interface LinkRow {
    label: string;
    direction: string;
    emptyText: string;
    links: StructureLink[];
  }
</script>

<script lang="ts">
  import Picker from "#lib/components/Picker.svelte";
  import { structureLabel } from "#lib/structureLabels.js";
  import StructureTypeTag from "./StructureTypeTag.svelte";
  import type { Structure } from "./types";
  import IconButton from "#lib/components/IconButton.svelte";

  let {
    title,
    rows,
    pickerOpen,
    pickerDirection,
    pickerResults,
    pickerSearch = $bindable(),
    pickerEl = $bindable(),
    onselect,
    onedit,
    ondelete,
    onopenPicker,
    onpickStructure,
    onclosePicker,
  }: {
    title: string;
    rows: LinkRow[];
    pickerOpen: boolean;
    /** Ligne où le sélecteur est ouvert. */
    pickerDirection: string;
    pickerResults: Structure[];
    pickerSearch: string;
    pickerEl: HTMLDivElement | undefined;
    onselect: (id: number) => void | Promise<void>;
    /** Ouvre l'édition d'un lien ; sans `onedit`, les liens se suppriment seulement. */
    onedit?: (direction: string, key: number) => void;
    ondelete: (direction: string, key: number) => void | Promise<void>;
    onopenPicker: (direction: string) => void;
    onpickStructure: (otherId: number) => void | Promise<void>;
    onclosePicker: () => void;
  } = $props();
</script>

<h3 class="section-title">{title}</h3>

<div class="links">
  {#each rows as row (row.direction)}
    <span class="link-label">{row.label}</span>
    <div class="link-values">
      {#if row.links.length === 0}
        <span class="muted">{row.emptyText}</span>
      {:else}
        {#each row.links as link (link.key)}
          <span class="tag tag-pill tag-accent tag-removable">
            <button class="tag-action" onclick={() => onselect(link.structure.id)}>{structureLabel(link.structure)}</button>
            <span class="link-caption">· {link.caption}</span>
            {#if onedit}
              <IconButton icon="edit" small label="Modifier le lien avec {structureLabel(link.structure)}" onclick={() => onedit(row.direction, link.key)} />
            {/if}
            <IconButton icon="reject" small label="Retirer {structureLabel(link.structure)}" onclick={() => ondelete(row.direction, link.key)} />
          </span>
        {/each}
      {/if}
      {#if pickerOpen && pickerDirection === row.direction}
        <Picker
          floating
          results={pickerResults}
          bind:search={pickerSearch}
          bind:element={pickerEl}
          onpick={(rs) => onpickStructure(rs.id)}
          onclose={onclosePicker}
          placeholder="Rechercher une structure"
        >
          {#snippet item(rs)}
            <StructureTypeTag type={rs.type} />
            {rs.acronym ? rs.acronym + " — " : ""}{rs.name}
          {/snippet}
        </Picker>
      {:else}
        <button class="btn-add" onclick={() => onopenPicker(row.direction)}>+ Ajouter</button>
      {/if}
    </div>
  {/each}
</div>

<style>
  .links {
    display: grid;
    grid-template-columns: 180px 1fr;
    gap: 12px 20px;
    align-items: baseline;
    font-size: var(--fs-md);
    margin-bottom: 8px;
  }
  .link-label {
    color: var(--text-secondary);
  }
  .link-values {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .link-caption {
    color: var(--text-secondary);
    font-size: var(--fs-sm);
  }
</style>

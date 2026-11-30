<script lang="ts">
  // Volet d'édition d'une structure, réservé à la session admin : identifiants, validité, relations, filiations et formes de nom.
  import { tooltip } from "#lib/actions/tooltip.svelte.js";
  import Drawer from "#lib/components/Drawer.svelte";
  import IconButton from "#lib/components/IconButton.svelte";
  import { useDrawerEntity } from "#lib/composables/useDrawerEntity.svelte.js";
  import { onMount, onDestroy } from "svelte";
  import { resolve } from "$app/paths";
  import { api, nameForms, structures as structuresApi } from "#lib/api/index.js";
  import { confirmDialog, toast, toastError } from "#lib/dialogs.svelte.js";
  import {
    ROR_FORMAT_ERROR,
    SHORT_FORM_MAX_LENGTH,
    emptyStructureForm,
    structureForm,
    structureFormBody,
    type EditFormState,
    type NameForm,
    type Structure,
    type StructureDetail,
    type StructureFormState,
  } from "./types";
  import type { components } from "#lib/api/schema.js";
  import { halCollectionUrl, rorFullUrl, rorShortId } from "#lib/utils.js";
  import { filiationCaption, relationCaption, validityCaption } from "#lib/structureLinks.js";
  import { structureLabel } from "#lib/structureLabels.js";
  import LinkedStructuresSection, { type LinkRow } from "./LinkedStructuresSection.svelte";
  import LinkModal, { type LinkDraft } from "./LinkModal.svelte";
  import NameFormsSection from "./NameFormsSection.svelte";
  import EditFormModal from "./EditFormModal.svelte";
  import StructureFormModal from "./StructureFormModal.svelte";
  import StructureTypeTag from "./StructureTypeTag.svelte";

  type StructureDeletionImpact = components["schemas"]["StructureDeletionImpact"];

  let {
    id,
    onclose,
    onchange,
    onopenStructure,
    ondeleted,
  }: {
    id: number;
    onclose: () => void;
    /** Appelé après une modification de la structure, de ses relations, de ses filiations ou de ses formes de nom, ou après sa suppression, pour que la page hôte recharge ses données. */
    onchange: () => void;
    /** Ouvre le volet d'une autre structure. */
    onopenStructure: (id: number) => void;
    /** Appelé après la suppression de la structure, à la place de `onchange` et `onclose`. */
    ondeleted?: () => void;
  } = $props();

  /* ── State ── */

  let allStructuresCache: Structure[] = $state([]);

  // Sélecteur de la structure à relier : direction `parent`, `child`, `predecessor` ou `successor`.
  let relationPickerOpen = $state(false);
  let relationPickerSearch = $state("");
  let pickerDirection = $state("");
  let relationPickerEl: HTMLDivElement | undefined = $state();
  let linkDraft: LinkDraft | null = $state(null);

  // Context picker state
  let ctxPickerOpen = $state(false);
  let ctxPickerSearch = $state("");
  let ctxPickerFormId: number | null = $state(null);
  let ctxPickerCurrentCtx: (number | string)[] = $state([]);
  let ctxPickerEl: HTMLDivElement | undefined = $state();

  // New form state
  let addFormText = $state("");
  let addFormWordBoundary = $state(false);
  let addFormExcluding = $state(false);
  let editFormModal: EditFormState | null = $state(null);
  let newFormCtx: (number | string)[] = $state([]);

  let formsHelpOpen = $state(false);

  // Edit modal state
  let editModalOpen = $state(false);
  let editForm: StructureFormState = $state(emptyStructureForm());

  /* ── Data loading ── */

  async function refreshCache() {
    allStructuresCache = await api<Structure[]>("/api/structures/all");
  }

  // Chaque chargement de la structure ferme les sélecteurs et l'aide des formes de nom.
  const entity = useDrawerEntity({
    id: () => id,
    fetch: (id) => api<StructureDetail>("/api/structures/" + id),
    onload(data) {
      localStorage.setItem("admin_structure_id", String(data.structure.id));
      relationPickerOpen = false;
      ctxPickerOpen = false;
      formsHelpOpen = false;
      newFormCtx = [];
    },
  });

  /* ── Derived ── */

  const detail = $derived(entity.data);

  // Contextes requis par chaque forme de nom, pour l'édition des contextes.
  const formsData = $derived(
    Object.fromEntries((detail?.forms ?? []).map((f) => [f.id, f.requires_context_of || []])) as Record<number, (number | string)[]>,
  );

  const relationRows: LinkRow[] = $derived(
    detail
      ? [
          { label: "Structures parentes", direction: "parent", emptyText: "Aucune", links: detail.parents.map((r) => ({ key: r.relation_id, structure: r, caption: relationCaption(r.relation_type, r.start_date, r.end_date) })) },
          { label: "Structures filles", direction: "child", emptyText: "Aucune", links: detail.children.map((r) => ({ key: r.relation_id, structure: r, caption: relationCaption(r.relation_type, r.start_date, r.end_date) })) },
        ]
      : [],
  );

  const filiationRows: LinkRow[] = $derived(
    detail
      ? [
          { label: "Prédécesseurs", direction: "predecessor", emptyText: "Aucun", links: detail.predecessors.map((f) => ({ key: f.filiation_id, structure: f, caption: filiationCaption(f.filiation_type, f.effective_date) })) },
          { label: "Successeurs", direction: "successor", emptyText: "Aucun", links: detail.successors.map((f) => ({ key: f.filiation_id, structure: f, caption: filiationCaption(f.filiation_type, f.effective_date) })) },
        ]
      : [],
  );

  // Structures exclues du sélecteur : la structure elle-même et les structures déjà reliées dans la direction du sélecteur.
  const pickerExclude = $derived(
    new Set<number>([
      ...(detail ? [detail.structure.id] : []),
      ...[...relationRows, ...filiationRows].filter((r) => r.direction === pickerDirection).flatMap((r) => r.links.map((l) => l.structure.id)),
    ]),
  );

  const structLookup = $derived.by(() => {
    const lookup: Record<number, string> = {};
    for (const s of allStructuresCache) {
      lookup[s.id] = s.acronym || s.code || s.name;
    }
    return lookup;
  });

  const relationPickerResults = $derived.by(() => {
    const q = relationPickerSearch.toLowerCase();
    return allStructuresCache
      .filter(
        (s) =>
          !pickerExclude.has(s.id) &&
          (s.name.toLowerCase().includes(q) ||
            (s.acronym || "").toLowerCase().includes(q) ||
            s.code.toLowerCase().includes(q)),
      )
      .slice(0, 12);
  });

  const ctxPickerResults = $derived.by(() => {
    const q = ctxPickerSearch.toLowerCase();
    const existing = new Set(ctxPickerCurrentCtx.map((x) => String(x)));
    return allStructuresCache
      .filter(
        (s) =>
          !existing.has(String(s.id)) &&
          (s.name.toLowerCase().includes(q) ||
            (s.acronym || "").toLowerCase().includes(q) ||
            s.code.toLowerCase().includes(q)),
      )
      .slice(0, 10);
  });

  const tutelles = $derived(detail ? detail.parents : []);

  /* ── Relations et filiations ── */

  const isRelation = (direction: string) => direction === "parent" || direction === "child";

  function openPicker(direction: string) {
    pickerDirection = direction;
    relationPickerSearch = "";
    relationPickerOpen = true;
    ctxPickerOpen = false;
  }

  // Le choix d'une structure ouvre la fenêtre du type et des dates du lien.
  function pickStructure(otherId: number) {
    relationPickerOpen = false;
    linkDraft = {
      kind: isRelation(pickerDirection) ? "relation" : "filiation",
      direction: pickerDirection,
      otherId,
      otherLabel: structLookup[otherId] ?? `#${otherId}`,
      key: null,
      type: isRelation(pickerDirection) ? "principal_supervisor" : "merger",
      startDate: "",
      endDate: "",
      effectiveDate: "",
    };
  }

  function editRelation(direction: string, relationId: number) {
    const relation = [...(detail?.parents ?? []), ...(detail?.children ?? [])].find((r) => r.relation_id === relationId);
    if (!relation) return;
    linkDraft = {
      kind: "relation",
      direction,
      otherId: relation.id,
      otherLabel: structureLabel(relation),
      key: relationId,
      type: relation.relation_type,
      startDate: relation.start_date ?? "",
      endDate: relation.end_date ?? "",
      effectiveDate: "",
    };
  }

  async function submitLink() {
    if (!linkDraft) return;
    const d = linkDraft;
    try {
      if (d.kind === "relation") {
        const dates = { start_date: d.startDate || null, end_date: d.endDate || null };
        if (d.key !== null) {
          await structuresApi.updateRelation(d.key, { relation_type: d.type, ...dates });
        } else {
          const [parent, child] = d.direction === "parent" ? [d.otherId, id] : [id, d.otherId];
          await structuresApi.createRelation({ parent_id: parent, child_id: child, relation_type: d.type, ...dates });
        }
      } else {
        if (!d.effectiveDate) {
          toast("Date d'effet requise", "error");
          return;
        }
        const [origin, successor] = d.direction === "predecessor" ? [d.otherId, id] : [id, d.otherId];
        await structuresApi.createFiliation({ origin_id: origin, successor_id: successor, filiation_type: d.type, effective_date: d.effectiveDate });
      }
    } catch (e) {
      toastError(e);
      return;
    }
    linkDraft = null;
    await reloadAfterLinkChange();
  }

  async function deleteLink(direction: string, key: number) {
    try {
      if (isRelation(direction)) await structuresApi.deleteRelation(key);
      else await structuresApi.deleteFiliation(key);
    } catch (e) {
      toastError(e, "Suppression impossible");
      return;
    }
    await reloadAfterLinkChange();
  }

  async function reloadAfterLinkChange() {
    await entity.reload();
    refreshCache();
    onchange();
  }

  function selectRelatedStructure(otherId: number) {
    onopenStructure(otherId);
  }

  /* ── Forms ── */

  async function reloadAfterFormChange() {
    await entity.reload();
    onchange();
  }

  async function addForm(structId: number) {
    const text = addFormText.trim();
    if (!text) return;
    const ctx = newFormCtx.length ? newFormCtx : null;

    try {
      await nameForms.create({
        structure_id: structId,
        form_text: text,
        is_word_boundary: addFormWordBoundary || text.length <= SHORT_FORM_MAX_LENGTH,
        is_excluding: addFormExcluding,
        requires_context_of: ctx,
      });
    } catch (e) {
      toastError(e);
      return;
    }
    addFormText = "";
    addFormWordBoundary = false;
    addFormExcluding = false;
    newFormCtx = [];
    await reloadAfterFormChange();
  }

  async function deleteForm(formId: number) {
    if (!(await confirmDialog({ message: "Supprimer cette forme ?", danger: true }))) return;
    try {
      await nameForms.remove(formId);
    } catch (e) {
      toastError(e, "Suppression impossible");
      return;
    }
    await reloadAfterFormChange();
  }

  function openEditFormModal(f: NameForm) {
    editFormModal = {
      id: f.id,
      form_text: f.form_text,
      is_word_boundary: f.is_word_boundary,
      is_excluding: f.is_excluding,
    };
  }

  async function saveEditForm() {
    if (!editFormModal) return;
    const text = editFormModal.form_text.trim();
    await nameForms.update(editFormModal.id, {
      form_text: text,
      is_word_boundary: editFormModal.is_word_boundary || text.length <= SHORT_FORM_MAX_LENGTH,
      is_excluding: editFormModal.is_excluding,
    });
    editFormModal = null;
    await reloadAfterFormChange();
  }

  /* ── Context picker ── */

  function openCtxPicker(formId: number | null) {
    const currentCtx = formId === null ? [...newFormCtx] : [...(formsData[formId] || [])];
    ctxPickerFormId = formId;
    ctxPickerCurrentCtx = currentCtx;
    ctxPickerSearch = "";
    ctxPickerOpen = true;
    relationPickerOpen = false;
  }

  async function pickCtx(item: number | string) {
    if (!ctxPickerCurrentCtx.includes(item)) {
      ctxPickerCurrentCtx = [...ctxPickerCurrentCtx, item];
    }
    ctxPickerOpen = false;

    if (ctxPickerFormId === null) {
      newFormCtx = [...ctxPickerCurrentCtx];
    } else {
      await nameForms.update(ctxPickerFormId, {
        requires_context_of: ctxPickerCurrentCtx,
      });
      await reloadAfterFormChange();
    }
  }

  async function pickCtxClear() {
    ctxPickerOpen = false;

    if (ctxPickerFormId === null) {
      newFormCtx = [];
    } else {
      await nameForms.update(ctxPickerFormId, { requires_context_of: [] });
      await reloadAfterFormChange();
    }
  }

  function pickCtxShortcutTutelles() {
    for (const t of tutelles) pickCtx(t.id);
  }

  async function removeCtx(formId: number, itemToRemove: number | string) {
    const currentCtx = formsData[formId] || [];
    const newCtx = currentCtx.filter((x) => x !== itemToRemove);
    await nameForms.update(formId, { requires_context_of: newCtx });
    await reloadAfterFormChange();
  }

  function removeNewCtx(item: number | string) {
    newFormCtx = newFormCtx.filter((x) => x !== item);
  }

  function ctxLabel(x: number | string): string {
    return structLookup[x as number] || "id:" + x;
  }

  /* ── Delete structure ── */

  async function deleteStructure() {
    const impact = await api<StructureDeletionImpact>(
      `/api/structures/${id}/deletion-impact`,
    );
    const lines = [
      `${impact.name_forms} forme(s) de nom`,
      `${impact.relations} relation(s)`,
      `${impact.filiations} filiation(s)`,
      `${impact.confirmed_links} lien(s) adresse-structure confirmé(s)`,
      `${impact.rejected_links} lien(s) adresse-structure rejeté(s)`,
    ];
    if (impact.perimeter_codes.length)
      lines.push(`racine des périmètres : ${impact.perimeter_codes.join(", ")}`);
    if (
      !(await confirmDialog({
        message:
          `Supprimer cette structure ? La suppression emporte :\n${lines.map((l) => `• ${l}`).join("\n")}\n\n` +
          "Une structure disparue se ferme par une date de fin (Modifier la structure) : ses publications et son historique restent.",
        danger: true,
      }))
    )
      return;
    await structuresApi.remove(id);
    if (ondeleted) {
      ondeleted();
      return;
    }
    onchange();
    onclose();
  }

  /* ── Edit modal ── */

  function openEditModal() {
    if (!detail) return;
    editForm = structureForm(detail.structure);
    editModalOpen = true;
  }

  async function submitEdit() {
    const body = structureFormBody(editForm);
    if (body === null) {
      toast(ROR_FORMAT_ERROR, "error");
      return;
    }
    try {
      await structuresApi.update(id, body);
      editModalOpen = false;
      await entity.reload();
      refreshCache();
      onchange();
    } catch (e) {
      toastError(e);
    }
  }

  // Échap ferme d'abord un sélecteur ouvert, puis le volet.
  function onescape() {
    if (linkDraft) linkDraft = null;
    else if (relationPickerOpen) relationPickerOpen = false;
    else if (ctxPickerOpen) ctxPickerOpen = false;
    else onclose();
  }

  /* ── Click-outside handling ── */

  function handleDocumentClick(e: MouseEvent) {
    const target = e.target as HTMLElement;
    if (
      relationPickerOpen &&
      relationPickerEl &&
      !relationPickerEl.contains(target) &&
      !target.classList.contains("btn-add")
    ) {
      relationPickerOpen = false;
    }
    if (
      ctxPickerOpen &&
      ctxPickerEl &&
      !ctxPickerEl.contains(target) &&
      !target.classList.contains("btn-add")
    ) {
      ctxPickerOpen = false;
    }
  }

  /* ── Lifecycle ── */

  onMount(() => {
    refreshCache();
    document.addEventListener("click", handleDocumentClick);
  });

  onDestroy(() => {
    document.removeEventListener("click", handleDocumentClick);
  });
</script>

<Drawer width="67vw" {onclose} {onescape}>
  {#snippet head()}
    {#if detail}
      {@const s = detail.structure}
      <div class="drawer-head-row">
        <a class="drawer-name-link" href={resolve(`structures/${s.id}`)} target="_blank" rel="noopener" use:tooltip={'Voir la fiche publique'}>
          {#if s.acronym}<span class="drawer-acronym">{s.acronym}</span>{/if}
          {s.name}
        </a>
        <div class="drawer-head-actions">
          <IconButton icon="edit" label="Modifier la structure" onclick={openEditModal} />
          <IconButton icon="delete" label="Supprimer la structure" onclick={deleteStructure} />
        </div>
      </div>
    {/if}
  {/snippet}

  {#if !detail}
    <p class="muted">Chargement…</p>
  {:else}
    {@const s = detail.structure}
    <div class="structure-meta">
      <StructureTypeTag type={s.type} />
      <span><span class="field-label">Code</span> {s.code}</span>
      {#if s.start_date || s.end_date}
        <span>{validityCaption(s.start_date, s.end_date)}</span>
      {/if}
    </div>
    {#if s.ror_id || s.rnsr_ids?.length || s.hal_collection}
      <div class="structure-meta">
        {#if s.ror_id}
          <span><span class="field-label">ROR</span> <a href={rorFullUrl(s.ror_id)} target="_blank" rel="noopener">{rorShortId(s.ror_id)}</a></span>
        {/if}
        {#if s.rnsr_ids?.length}
          <span><span class="field-label">RNSR</span> {s.rnsr_ids.join(", ")}</span>
        {/if}
        {#if s.hal_collection}
          <span><span class="field-label">Collection HAL</span> <a href={halCollectionUrl(s.hal_collection)} target="_blank" rel="noopener">{s.hal_collection}</a></span>
        {/if}
      </div>
    {/if}
    {#if s.api_ids && Object.keys(s.api_ids).length}
      <div class="api-ids-display">
        <span class="field-label">Paramètres requête API&nbsp;:</span>
        {#each Object.entries(s.api_ids) as [src, ids]}
          <span class="api-id-item">
            <span class="api-id-source">{src}</span>
            {(ids as string[]).join(", ")}
          </span>
        {/each}
      </div>
    {/if}

    <LinkedStructuresSection
      title="Relations"
      rows={relationRows}
      pickerOpen={relationPickerOpen}
      {pickerDirection}
      pickerResults={relationPickerResults}
      bind:pickerSearch={relationPickerSearch}
      bind:pickerEl={relationPickerEl}
      onselect={selectRelatedStructure}
      onedit={editRelation}
      ondelete={deleteLink}
      onopenPicker={openPicker}
      onpickStructure={pickStructure}
      onclosePicker={() => (relationPickerOpen = false)}
    />

    <LinkedStructuresSection
      title="Filiation"
      rows={filiationRows}
      pickerOpen={relationPickerOpen}
      {pickerDirection}
      pickerResults={relationPickerResults}
      bind:pickerSearch={relationPickerSearch}
      bind:pickerEl={relationPickerEl}
      onselect={selectRelatedStructure}
      ondelete={deleteLink}
      onopenPicker={openPicker}
      onpickStructure={pickStructure}
      onclosePicker={() => (relationPickerOpen = false)}
    />

    <NameFormsSection
      structureId={s.id}
      forms={detail.forms}
      bind:formsHelpOpen
      bind:addFormText
      bind:addFormWordBoundary
      bind:addFormExcluding
      {newFormCtx}
      {ctxPickerOpen}
      {ctxPickerFormId}
      {ctxPickerResults}
      bind:ctxPickerSearch
      bind:ctxPickerEl
      {ctxLabel}
      onaddForm={addForm}
      oneditForm={openEditFormModal}
      ondeleteForm={deleteForm}
      onremoveCtx={removeCtx}
      onremoveNewCtx={removeNewCtx}
      onopenCtxPicker={openCtxPicker}
      onpickCtx={pickCtx}
      onpickCtxShortcutTutelles={pickCtxShortcutTutelles}
      onpickCtxClear={pickCtxClear}
      oncloseCtxPicker={() => (ctxPickerOpen = false)}
    />
  {/if}
</Drawer>

{#if editFormModal}
  <EditFormModal
    bind:state={editFormModal}
    onsave={saveEditForm}
    onclose={() => (editFormModal = null)}
  />
{/if}

{#if editModalOpen}
  <StructureFormModal
    editMode={true}
    bind:form={editForm}
    onclose={() => (editModalOpen = false)}
    onsubmit={submitEdit}
  />
{/if}

{#if linkDraft}
  <LinkModal
    bind:draft={linkDraft}
    onclose={() => (linkDraft = null)}
    onsubmit={submitLink}
  />
{/if}

<style>
  .drawer-acronym {
    font-weight: 600;
    margin-right: 6px;
  }
  .structure-meta {
    display: flex;
    align-items: center;
    gap: 14px;
    margin-bottom: 8px;
    font-size: var(--fs-md);
  }
  .field-label {
    color: var(--muted);
    font-weight: 500;
    font-size: var(--fs-sm);
  }

  .api-ids-display {
    margin-top: 8px;
    font-size: var(--fs-sm);
    color: var(--muted);
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
    align-items: baseline;
  }
  .api-id-item {
    color: var(--text);
  }
  .api-id-source {
    font-weight: 600;
    text-transform: uppercase;
    font-size: var(--fs-xs);
    color: var(--muted);
  }
</style>

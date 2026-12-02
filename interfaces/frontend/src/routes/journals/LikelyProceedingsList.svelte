<script lang="ts">
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { api, serials as serialsApi } from '#lib/api/index.js';
	import { confirmDialog, toastError } from '#lib/dialogs.svelte.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCount } from '#lib/plural.js';
	import { columnLabels } from '#lib/labels.js';
	import ListStatus from '#lib/components/ListStatus.svelte';

	type Response = components['schemas']['LikelyProceedingsResponse'];
	type Item = components['schemas']['LikelyProceedingsItem'];

	let {
		onchange,
	}: {
		/** Appelé après chaque typage, pour rafraîchir les compteurs des onglets. */
		onchange: () => void;
	} = $props();

	let items: Item[] = $state([]);
	let loading = $state(true);
	let busy = $state(false);

	async function load() {
		loading = true;
		try {
			items = (await api<Response>('/api/serials/likely-proceedings')).serials;
		} catch (e) {
			toastError(e, 'Chargement de la file impossible');
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		untrack(load);
	});

	async function markProceedings(item: Item) {
		const j = item.serial;
		busy = true;
		try {
			const impact = await serialsApi.typeChangeImpact(j.id, 'proceedings');
			const recalcul = impact.count
				? ` Le type de document de ${formatCount(impact.count, 'publication')} sera recalculé.`
				: '';
			const message = `Typer « ${j.title} » en recueil d'actes ?${recalcul}`;
			if (!(await confirmDialog({ message }))) return;
			await serialsApi.update(j.id, { serial_type: 'proceedings' });
			await load();
			onchange();
		} catch (e) {
			toastError(e);
		} finally {
			busy = false;
		}
	}

	function issns(item: Item): string {
		const j = item.serial;
		return j.issns.join(' / ') || 'sans ISSN';
	}
</script>

<ListStatus list={{ loading, error: null, items }} emptyText="Aucune publication en série.">
	<p class="muted intro">
		Publications en série typées « revue » dont la majorité des publications sont de congrès : une source au moins type la publication en article de congrès. Les publications en série sans ISSN viennent en tête.
	</p>
	<table class="data-table triage-table">
		<colgroup>
			<col class="col-title" />
			<col class="col-publisher" />
			<col class="col-issn" />
			<col class="col-share" />
			<col class="col-action" />
		</colgroup>
		<thead>
			<tr>
				<th>Publication en série</th><th>{columnLabels.publisher}</th><th>ISSN</th><th class="num">Publications de congrès</th><th></th>
			</tr>
		</thead>
		<tbody>
			{#each items as item (item.serial.id)}
				<tr>
					<td>
						<a href={resolve(`journals/${item.serial.id}`)}>{item.serial.title}</a>
						<span class="muted">#{item.serial.id}</span>
					</td>
					<td>{item.serial.publisher_name ?? '—'}</td>
					<td>{issns(item)}</td>
					<td class="num">{item.conference_publications} / {item.publications}</td>
					<td class="action">
						<button class="btn btn-sm" disabled={busy} onclick={() => markProceedings(item)}>
							Recueil d'actes
						</button>
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
</ListStatus>

<style>
	.intro { margin: 0 0 12px; }
	.col-title { width: 40%; }
	.col-publisher { width: 22%; }
	.col-issn { width: 14%; }
	.col-share { width: 11%; }
	.col-action { width: 13%; }
</style>

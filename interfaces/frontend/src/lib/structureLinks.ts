/**
 * Libellés des types de relation (`structure_relations`) et de filiation (`structure_filiations`) entre structures. Alignés sur `StructureRelationType` et `FiliationType` (domaine).
 */

import { formatDate } from './utils';

export const RELATION_TYPES: readonly { value: string; label: string }[] = [
	{ value: 'principal_supervisor', label: 'tutelle principale' },
	{ value: 'associate_supervisor', label: 'tutelle associée' },
	{ value: 'participant', label: 'établissement participant' },
	{ value: 'host', label: 'hébergement' },
	{ value: 'integrated', label: 'intégration' },
	{ value: 'participating', label: 'participation' },
	{ value: 'member', label: 'appartenance' },
	{ value: 'grouping', label: 'groupement' },
];

export const FILIATION_TYPES: readonly { value: string; label: string }[] = [
	{ value: 'merger', label: 'fusion' },
	{ value: 'succession', label: 'succession' },
	{ value: 'integration', label: 'intégration' },
	{ value: 'spin_off', label: 'essaimage' },
	{ value: 'split', label: 'éclatement' },
];

function labelOf(types: readonly { value: string; label: string }[], value: string): string {
	return types.find((t) => t.value === value)?.label ?? value;
}

/** Libellé d'une relation et de sa période : « tutelle principale depuis le 01/01/2027 ». */
export function relationCaption(
	type: string,
	start: string | null | undefined,
	end: string | null | undefined,
): string {
	const label = labelOf(RELATION_TYPES, type);
	if (start && end) return `${label} du ${formatDate(start)} au ${formatDate(end)}`;
	if (start) return `${label} depuis le ${formatDate(start)}`;
	if (end) return `${label} jusqu'au ${formatDate(end)}`;
	return label;
}

/** Libellé d'une filiation et de sa date d'effet : « fusion au 01/01/2027 ». */
export function filiationCaption(type: string, effectiveDate: string): string {
	return `${labelOf(FILIATION_TYPES, type)} au ${formatDate(effectiveDate)}`;
}

/** Vrai pour une structure à date de fin passée, au jour local. */
export function isClosed(end: string | null | undefined): boolean {
	if (!end) return false;
	const now = new Date();
	const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
	return end < today;
}

/** Période de validité d'une structure : « Ouverte le 01/01/2027 », « Fermée le 31/12/2026 », ou les deux ; vide sans date. */
export function validityCaption(start: string | null | undefined, end: string | null | undefined): string {
	const parts = [];
	if (start) parts.push(`Ouverte le ${formatDate(start)}`);
	if (end) parts.push(`${start ? 'fermée' : 'Fermée'} le ${formatDate(end)}`);
	return parts.join(', ');
}

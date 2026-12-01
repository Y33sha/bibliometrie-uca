import { api, del, post, put } from './client';
import type { components } from './schema';
import { compareStructureLabels } from '../structureLabels';

type StructureListItem = components['schemas']['StructureListItem'];
type StructureOut = components['schemas']['StructureOut'];
type StructureRelationOut = components['schemas']['StructureRelationOut'];
type StructureFiliationOut = components['schemas']['StructureFiliationOut'];
type DeletedResponse = components['schemas']['DeletedResponse'];

/**
 * Structures dont la détection d'adresses s'évalue, hors sites, triées par libellé.
 *
 * Un site sert seulement de contexte à la reconnaissance des formes de nom.
 */
export async function listDetectable(): Promise<StructureListItem[]> {
	const all = await api<StructureListItem[]>('/api/structures/all');
	return all.filter((s) => s.type !== 'site').sort(compareStructureLabels);
}

export function create(body: Record<string, unknown>): Promise<StructureOut> {
	return post<StructureOut>('/api/structures', body);
}

export function update(id: number, body: Record<string, unknown>): Promise<StructureOut> {
	return put<StructureOut>(`/api/structures/${id}`, body);
}

export function remove(id: number): Promise<DeletedResponse> {
	return del<DeletedResponse>(`/api/structures/${id}`);
}

export function createRelation(body: Record<string, unknown>): Promise<StructureRelationOut> {
	return post<StructureRelationOut>('/api/structures/relations', body);
}

export function updateRelation(
	relationId: number,
	body: Record<string, unknown>
): Promise<StructureRelationOut> {
	return put<StructureRelationOut>(`/api/structures/relations/${relationId}`, body);
}

export function deleteRelation(relationId: number): Promise<DeletedResponse> {
	return del<DeletedResponse>(`/api/structures/relations/${relationId}`);
}

export function createFiliation(body: Record<string, unknown>): Promise<StructureFiliationOut> {
	return post<StructureFiliationOut>('/api/structures/filiations', body);
}

export function deleteFiliation(filiationId: number): Promise<DeletedResponse> {
	return del<DeletedResponse>(`/api/structures/filiations/${filiationId}`);
}

/**
 * Types et helpers partagés par la liste des structures, l'onglet « Gestion » de leur fiche et ses sous-composants.
 *
 * Les types de réponses API proviennent du schéma OpenAPI généré (`#lib/api/schema.ts`) ; seuls les états d'UI locaux et helpers restent ici.
 */

import type { components } from "#lib/api/schema.js";

// ── Types API (générés) ──
export type Structure = components["schemas"]["StructureOut"];
export type StructureListItem = components["schemas"]["StructureListItem"];
export type Perimeter = components["schemas"]["PerimeterOut"];
export type RelatedStructure = components["schemas"]["RelatedStructureOut"];
export type NameForm = components["schemas"]["NameFormOut"];
export type StructureDetail = components["schemas"]["StructureDetailResponse"];

// ── État UI local ──

/** Champs du formulaire de création et de modification d'une structure. */
export interface StructureFormState {
  code: string;
  name: string;
  acronym: string;
  type: string;
  ror: string;
  /** Numéros RNSR séparés par des virgules. */
  rnsr: string;
  hal: string;
  /** Dates `AAAA-MM-JJ`, vides pour une borne ouverte. */
  startDate: string;
  endDate: string;
  /** Identifiants de chaque source, séparés par des virgules. */
  apiIds: Record<string, string>;
}

export function emptyStructureForm(): StructureFormState {
  return { code: "", name: "", acronym: "", type: "labo", ror: "", rnsr: "", hal: "", startDate: "", endDate: "", apiIds: {} };
}

export function structureForm(s: Structure): StructureFormState {
  return {
    code: s.code,
    name: s.name,
    acronym: s.acronym ?? "",
    type: s.type,
    ror: s.ror_id ?? "",
    rnsr: (s.rnsr_ids ?? []).join(", "),
    hal: s.hal_collection ?? "",
    startDate: s.start_date ?? "",
    endDate: s.end_date ?? "",
    apiIds: Object.fromEntries(Object.entries(s.api_ids ?? {}).map(([src, ids]) => [src, (ids ?? []).join(", ")])),
  };
}

/** Corps de la requête de création ou de modification d'une structure, ou `null` si le ROR est mal formé. Le code se fixe à la création. */
export function structureFormBody(form: StructureFormState): Record<string, unknown> | null {
  const ror = normalizeRorId(form.ror);
  if (ror === null) return null;
  const rnsr = form.rnsr.split(",").map((s) => s.trim()).filter(Boolean);
  return {
    name: form.name.trim(),
    acronym: form.acronym.trim() || null,
    type: form.type,
    ror_id: ror || null,
    rnsr_ids: rnsr.length ? rnsr : null,
    hal_collection: form.hal.trim() || null,
    start_date: form.startDate || null,
    end_date: form.endDate || null,
    api_ids: buildApiIds(form.apiIds),
  };
}

export interface EditFormState {
  id: number;
  form_text: string;
  is_word_boundary: boolean;
  is_excluding: boolean;
}

// ── Constantes ──

// Longueur (caractères) au-dessous de laquelle une forme de nom exige une frontière de mot. Alignée sur `domain.structures.name_forms.SHORT_FORM_MAX_LENGTH` (invariant verrouillé côté base par une contrainte CHECK).
export const SHORT_FORM_MAX_LENGTH = 6;

export const ROR_FORMAT_ERROR =
  "Format ROR invalide. Attendu : 0xxxxxxxxx (ou https://ror.org/0xxxxxxxxx)";

/**
 * Normalise un ROR ID vers sa forme canonique (id court 9 caractères), acceptant une URL `https://ror.org/…` ou un id nu. Retourne la forme canonique, `""` pour une entrée vide, ou `null` si le format est invalide. Le backend re-normalise de toute façon via le value object RorId.
 */
export function normalizeRorId(raw: string): string | null {
  const ror = raw.trim().replace(/^https?:\/\/ror\.org\//, "");
  if (!ror) return "";
  return /^0[a-z0-9]{8}$/.test(ror) ? ror : null;
}

/**
 * Construit le payload `api_ids` (source → liste d'identifiants) depuis les champs texte du formulaire, les identifiants étant séparés par des virgules. Retourne `null` si aucune source n'est renseignée.
 */
export function buildApiIds(
  apiIds: Record<string, string>,
): Record<string, string[]> | null {
  const result: Record<string, string[]> = {};
  let hasAny = false;
  for (const [src, value] of Object.entries(apiIds)) {
    const raw = (value || "").trim();
    if (raw) {
      result[src] = raw
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      hasAny = true;
    }
  }
  return hasAny ? result : null;
}

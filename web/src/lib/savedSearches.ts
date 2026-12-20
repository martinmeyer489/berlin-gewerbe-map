import { listingMatcher, type SearchFilters } from "./filters";
import { fmt0, FOUNDER_PRESETS } from "./format";
import type { AssessSummary, Listing } from "./types";

const KEY = "gewerbe-map:searches";
export const MAX_SEARCHES = 10;

export interface SavedSearch {
  id: string;
  name: string;
  filters: SearchFilters;
  /** newest crawl day in the data when the search was last opened */
  dataDay: string;
  /** what it showed then: listing id -> price */
  known: Record<string, number | null>;
}

export type Fresh = Map<string, "new" | "drop">;

export function loadSearches(): SavedSearch[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || "[]");
    if (!Array.isArray(raw)) return [];
    return raw.filter(
      (s) => s && typeof s.id === "string" && s.filters && Array.isArray(s.filters.types) && s.known
    );
  } catch {
    return [];
  }
}

export function storeSearches(list: SavedSearch[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {}
}

export const dataDayOf = (listings: Listing[]) =>
  listings.reduce((d, l) => (l.last_seen && l.last_seen > d ? l.last_seen : d), "");

export function snapshot(filters: SearchFilters, listings: Listing[], assess: AssessSummary | null) {
  const known: SavedSearch["known"] = {};
  for (const l of listings.filter(listingMatcher(filters, assess))) known[l.id] = l.price_eur;
  return { known, dataDay: dataDayOf(listings) };
}

/** What is new or cheaper since the search was last opened. An unknown ad only counts as new
 *  when it really appeared since then: another filter result or a merged cross-post does not. */
export function freshSince(s: SavedSearch, listings: Listing[], assess: AssessSummary | null): Fresh {
  const out: Fresh = new Map();
  for (const l of listings.filter(listingMatcher(s.filters, assess))) {
    const before = s.known[l.id];
    if (before !== undefined) {
      if (before != null && l.price_eur != null && l.price_eur < before) out.set(l.id, "drop");
    } else if ((l.relisted_on || l.first_seen || "") >= s.dataDay) {
      out.set(l.id, "new");
    } else if (
      l.price_prev != null &&
      l.price_eur != null &&
      l.price_eur < l.price_prev &&
      (l.price_changed_on || "") >= s.dataDay
    ) {
      out.set(l.id, "drop"); // a price cut brought it into this search
    }
  }
  return out;
}

export function searchName(f: SearchFilters, useLabel: string): string {
  const parts = [FOUNDER_PRESETS.find((p) => p.id === f.useCase)?.shortLabel || useLabel];
  if (f.kiez) parts.push(f.kiez.name);
  if (f.district) parts.push(f.district);
  if (f.query.trim()) parts.push(`„${f.query.trim()}“`);
  if (f.maxRent) parts.push(`bis ${fmt0(Number(f.maxRent))} €`);
  if (f.minArea && f.maxArea) parts.push(`${f.minArea}–${f.maxArea} m²`);
  else if (f.minArea) parts.push(`ab ${f.minArea} m²`);
  else if (f.maxArea) parts.push(`bis ${f.maxArea} m²`);
  if (f.idealSize) parts.push("Idealgröße");
  if (f.verdict === "recommended") parts.push("Top-Matches");
  if (f.ground) parts.push("EG");
  if (f.commissionFree) parts.push("provisionsfrei");
  return parts.join(" · ");
}

import { FOUNDER_PRESETS, monthlyRentOf, TYPE_GROUP } from "./format";
import type { AssessSummary, Listing } from "./types";

/** Everything that narrows the list, except the personal "Merkliste". Saved searches store this. */
export interface SearchFilters {
  useCase: string;
  query: string;
  types: string[];
  maxRent: string;
  minArea: string;
  maxArea: string;
  district: string;
  kiez: { id: string; name: string } | null;
  vibe: string;
  pricedOnly: boolean;
  hideUnfit: boolean;
  verdict: "all" | "recommended" | "shortlist";
  idealSize: boolean;
  ground: boolean;
  commissionFree: boolean;
}

export const evalUseOf = (useCase: string) => (useCase === "generic" ? "cafe" : useCase);
export const presetOf = (useCase: string) =>
  FOUNDER_PRESETS.find((p) => p.id === evalUseOf(useCase)) || FOUNDER_PRESETS[0];

export function listingMatcher(f: SearchFilters, assess: AssessSummary | null): (l: Listing) => boolean {
  const q = f.query.trim().toLowerCase();
  const maxR = f.maxRent ? Number(f.maxRent) : null;
  const minA = f.minArea ? Number(f.minArea) : null;
  const maxA = f.maxArea ? Number(f.maxArea) : null;
  const preset = presetOf(f.useCase);
  const evalUse = evalUseOf(f.useCase);

  return (l) => {
    const entry = assess?.listings[l.id];
    if (q) {
      const hay = `${l.title} ${l.district ?? ""} ${l.plz ?? ""} ${entry?.kiez?.name ?? ""} ${
        l.source_label ?? ""
      } ${l.description ?? ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (f.kiez && entry?.kiez?.id !== f.kiez.id) return false;
    if (f.vibe && entry?.kiez?.vibe_id !== f.vibe) return false;

    const st = f.useCase !== "generic" ? entry?.status?.[f.useCase] : null;
    if (f.hideUnfit && st === "likely_unsuitable") return false;
    if (f.district && l.district !== f.district) return false;
    if (!f.types.includes(TYPE_GROUP(l))) return false;
    if (f.pricedOnly && l.price_eur == null) return false;

    const rent = monthlyRentOf(l);
    if (maxR != null && Number.isFinite(maxR) && (rent == null || rent > maxR)) return false;
    if (minA != null && Number.isFinite(minA) && (l.area_sqm == null || l.area_sqm < minA)) return false;
    if (maxA != null && Number.isFinite(maxA) && (l.area_sqm == null || l.area_sqm > maxA)) return false;

    if (
      f.idealSize &&
      (l.area_sqm == null || l.area_sqm < preset.idealMinSqm || l.area_sqm > preset.idealMaxSqm)
    ) {
      return false;
    }

    const vCode = entry?.fit?.[evalUse]?.[5];
    if (f.verdict === "recommended" && vCode !== "r") return false;
    if (f.verdict === "shortlist" && vCode !== "r" && vCode !== "w") return false;
    if (f.ground && l.floor_hint !== "ground" && l.space_category !== "retail_gastro") return false;
    if (f.commissionFree && !l.commission_free && !l.signals?.commission_free) return false;
    return true;
  };
}

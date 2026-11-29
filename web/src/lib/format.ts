import type { CafeVerdict, Listing, ListingType, VerdictCode } from "./types";

const nf0 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });

export function fmt0(v: number | null | undefined): string {
  return v == null || !Number.isFinite(v) ? "–" : nf0.format(v);
}

export function fmt1(v: number | null | undefined): string {
  return v == null || !Number.isFinite(v) ? "–" : nf1.format(v);
}

export function monthlyRentOf(l: Listing): number | null {
  if (l.price_kind === "monthly" && l.price_eur != null) return l.price_eur;
  if (l.price_kind === "per_sqm" && l.price_eur != null && l.area_sqm) {
    return l.price_eur * l.area_sqm;
  }
  return null;
}

export function priceText(l: Listing): string {
  if (l.price_eur == null) {
    return l.price && !["VB", "1 €", "1 € VB"].includes(l.price.trim())
      ? l.price
      : "Preis auf Anfrage";
  }
  const vb = l.negotiable ? " VB" : "";
  const p = nf0.format(l.price_eur) + " €";
  if (l.price_kind === "monthly") return `${p}/Monat${vb}`;
  if (l.price_kind === "per_sqm") return `${p}/m²${vb}`;
  if (l.price_kind === "purchase") return `${p}${vb} (Kauf/Ablöse)`;
  return p + vb;
}

export function areaText(l: Listing): string {
  if (l.area_sqm != null) {
    return `${nf1.format(l.area_sqm)} m²${l.area_source === "title" ? "*" : ""}`;
  }
  return l.area_m2 ? `${l.area_m2} m²` : "";
}

export function epsText(l: Listing): string {
  return l.eur_per_sqm != null ? `${nf1.format(l.eur_per_sqm)} €/m²` : "";
}

export function median(xs: Array<number | null | undefined>): number | null {
  const a = xs
    .filter((x): x is number => x != null && Number.isFinite(x))
    .sort((x, y) => x - y);
  if (!a.length) return null;
  const m = a.length >> 1;
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}

export const TYPE_GROUP = (l: Listing): "rent" | "sale" | "cowork" | "misc" => {
  const map: Partial<Record<ListingType, "rent" | "sale" | "cowork">> = {
    rent: "rent",
    sale: "sale",
    coworking: "cowork",
  };
  return (l.listing_type ? map[l.listing_type] : undefined) ?? "misc";
};

export const TYPE_LABELS: Record<string, string> = {
  sale: "Kauf/Ablöse",
  coworking: "Coworking",
  virtual_office: "Virtual Office",
  other: "Sonstiges",
};

export const VERDICT_FROM_CODE: Record<VerdictCode, CafeVerdict> = {
  r: "recommended",
  w: "worth_checking",
  c: "challenging",
  u: "unsuitable",
};

export const VERDICT_META: Record<
  CafeVerdict,
  {
    label: string;
    shortLabel: string;
    colorClass: string;
    badgeVariant: "success" | "info" | "warning" | "danger";
  }
> = {
  recommended: {
    label: "Top-Match (Empfohlen)",
    shortLabel: "Top-Match",
    colorClass: "text-emerald-600 dark:text-emerald-400",
    badgeVariant: "success",
  },
  worth_checking: {
    label: "Gute Option",
    shortLabel: "Gute Option",
    colorClass: "text-indigo-600 dark:text-indigo-400",
    badgeVariant: "info",
  },
  challenging: {
    label: "Mit Hürden",
    shortLabel: "Mit Hürden",
    colorClass: "text-amber-600 dark:text-amber-400",
    badgeVariant: "warning",
  },
  unsuitable: {
    label: "Unpassend",
    shortLabel: "Unpassend",
    colorClass: "text-rose-600 dark:text-rose-400",
    badgeVariant: "danger",
  },
};

export interface FounderPreset {
  id: string;
  emoji: string;
  shortLabel: string;
  idealMinSqm: number;
  idealMaxSqm: number;
  breakevenUnit: string;
}

export const FOUNDER_PRESETS: FounderPreset[] = [
  { id: "cafe", emoji: "☕", shortLabel: "Café", idealMinSqm: 35, idealMaxSqm: 160, breakevenUnit: "Kaffees/Tag" },
  { id: "fitness_studio", emoji: "🏋️", shortLabel: "Fitness", idealMinSqm: 180, idealMaxSqm: 950, breakevenUnit: "Mitglieder" },
  { id: "yoga_pilates", emoji: "🧘", shortLabel: "Yoga/Pilates", idealMinSqm: 65, idealMaxSqm: 240, breakevenUnit: "Mitglieder" },
  { id: "gym_crossfit", emoji: "💪", shortLabel: "CrossFit/Kraft", idealMinSqm: 200, idealMaxSqm: 1200, breakevenUnit: "Mitglieder" },
  { id: "restaurant", emoji: "🍽️", shortLabel: "Restaurant", idealMinSqm: 65, idealMaxSqm: 280, breakevenUnit: "Gäste/Tag" },
  { id: "retail", emoji: "🛍️", shortLabel: "Laden", idealMinSqm: 30, idealMaxSqm: 220, breakevenUnit: "Verkäufe/Tag" },
  { id: "medical_practice", emoji: "🩺", shortLabel: "Praxis", idealMinSqm: 70, idealMaxSqm: 280, breakevenUnit: "Patienten/Tag" },
  { id: "beauty_salon", emoji: "✂️", shortLabel: "Beauty/Friseur", idealMinSqm: 30, idealMaxSqm: 140, breakevenUnit: "Termine/Tag" },
];

export const BREAKEVEN_UNIT_BY_USE: Record<string, string> = {
  cafe: "Kaffees/Tag",
  restaurant: "Gäste/Tag",
  bar: "Gäste/Abend",
  fitness_studio: "Mitglieder",
  gym_crossfit: "Mitglieder",
  yoga_pilates: "Mitglieder",
  retail: "Verkäufe/Tag",
  medical_practice: "Patienten/Tag",
  physiotherapy: "Termine/Tag",
  beauty_salon: "Termine/Tag",
  office: "Arbeitsplätze",
  warehouse_storage: "€/Tag",
  workshop: "Aufträge/Tag",
  childcare: "Plätze",
};

export const STATUS_COLORS: Record<string, string> = {
  potentially_suitable: "#16a34a",
  further_investigation_required: "#d9a400",
  potential_change_of_use_required: "#ea580c",
  likely_unsuitable: "#dc2626",
  insufficient_information: "#9ca3af",
};

export const scoreTierColor = (s: number | null | undefined): string => {
  if (s == null) return "#64748b";
  if (s >= 70) return "#16a34a";
  if (s >= 45) return "#d97706";
  return "#dc2626";
};

export const DAY_MS = 86_400_000;

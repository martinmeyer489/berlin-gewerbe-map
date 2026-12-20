"use client";

import * as React from "react";
import type { Listing, SpaceCategory } from "./types";

// Files written by insights.py. Each one is optional: without it the UI says so.

export interface OfferFact {
  type: string | null;
  category: SpaceCategory | null;
  area: number | null;
  eps: number | null;
  kiez: string | null;
  district: string | null;
  first_seen: string | null;
  last_seen: string | null;
  gone_on: string | null;
  days: number | null;
}

/** Figures are only present when the sample is large enough. */
export interface Summary {
  n: number;
  median?: number;
  p25?: number;
  p75?: number;
  min?: number;
  max?: number;
}

export interface TimeOnline {
  n_ended: number;
  n: number;
  median_days?: number;
}

export interface Comparables extends Partial<Summary> {
  status: "ok" | "few" | "not_rent" | "no_area";
  radius?: number;
  category?: SpaceCategory | null;
  area_min?: number;
  area_max?: number;
  n_current?: number;
  n_earlier?: number;
  /** [€/m², 1 = currently online] */
  values?: Array<[number, 0 | 1]>;
  current?: string[];
  earlier?: OfferFact[];
  time_online?: TimeOnline;
}

export interface ListingInsight {
  id: string;
  day: string;
  since: string | null;
  tracked_days: number;
  first_seen: string | null;
  last_seen: string | null;
  relisted_on: string | null;
  days_online: number | null;
  confirmed: boolean;
  price_kind: Listing["price_kind"];
  prices: Array<{ on: string; price: number }>;
  earlier: OfferFact[];
  n_earlier: number;
  comps: Comparables;
  deal: { verdict: "low" | "usual" | "high" | "check"; eps: number; pct: number; n: number } | null;
}

export interface TrendWeek {
  from: string;
  to: string;
  new: number;
  gone: number;
  cuts: number;
  n_eps: number;
  median_eps: number | null;
}

export interface RegionInsight {
  name: string | null;
  day: string;
  since: string | null;
  tracked_days: number;
  online: number;
  unconfirmed: number;
  online_rent: number;
  eps: Summary;
  eps_by_category: Partial<Record<SpaceCategory, Summary>>;
  weeks: TrendWeek[];
  n_weeks: number;
  time_online: TimeOnline;
}

export interface NotableOffers {
  day: string;
  since: string | null;
  n: number;
  max_days: number;
  offers: Array<OfferFact & { pct: number; n: number }>;
}

export const CATEGORY_LABELS: Record<string, string> = {
  retail_gastro: "Laden/Gastro",
  office: "Büro/Praxis",
  industrial: "Lager/Werkstatt",
  other: "Sonstige Fläche",
};

const cache = new Map<string, Promise<unknown>>();

function load<T>(path: string): Promise<T | null> {
  let p = cache.get(path);
  if (!p) {
    p = fetch(`/data/insights/${path.split("/").map(encodeURIComponent).join("/")}.json`)
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null);
    cache.set(path, p);
  }
  return p as Promise<T | null>;
}

/** undefined = loading, null = not available */
export function useInsight<T>(path: string | null): T | null | undefined {
  const [state, setState] = React.useState<{ path: string | null; data: T | null } | null>(null);
  React.useEffect(() => {
    if (!path) return;
    let alive = true;
    load<T>(path).then((data) => alive && setState({ path, data }));
    return () => {
      alive = false;
    };
  }, [path]);
  if (!path) return null;
  return state?.path === path ? state.data : undefined;
}

export const districtPath = (name: string) => `ortsteil/${name.replace(/\//g, "_")}`;

export function dateDe(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  return m ? `${m[3]}.${m[2]}.${m[1]}` : "–";
}

export const daysDe = (n: number) => (n === 1 ? "1 Tag" : `${n} Tage`);

/** A real price cut, as in insights.py: coworking operators rotate prices through their ads,
 *  and less than half the price is another offer under the same ad. */
export function isPriceCut(l: Listing, before: number | null | undefined): boolean {
  return (
    (l.listing_type === "rent" || l.listing_type === "sale") &&
    l.price_eur != null &&
    before != null &&
    l.price_eur < before &&
    l.price_eur * 2 >= before
  );
}

/** Last price change as recorded by the history store. */
export function priceDropPct(l: Listing): number | null {
  if (l.price_eur == null || !l.price_prev || !isPriceCut(l, l.price_prev)) return null;
  return Math.round(100 * (1 - l.price_eur / l.price_prev));
}

export type ListingType = "rent" | "sale" | "coworking" | "virtual_office" | "other";
export type SpaceCategory = "retail_gastro" | "office" | "industrial" | "other";
export type FloorHint = "ground" | "upper_or_basement" | "unknown";
export type CafeVerdict = "recommended" | "worth_checking" | "challenging" | "unsuitable";
export type AssessmentStatus =
  | "potentially_suitable"
  | "further_investigation_required"
  | "potential_change_of_use_required"
  | "likely_unsuitable"
  | "insufficient_information";

export interface ListingSignals {
  existing_gastro?: boolean;
  no_gastro?: boolean;
  has_exhaust?: boolean;
  has_terrace?: boolean;
  has_shopfront?: boolean;
  has_ablose?: boolean;
}

export interface ListingNearby {
  transit?: number;
  retail?: number;
  gastro?: number;
  education?: number;
  culture?: number;
  cafes?: number;
  cafes_150m?: number;
  bakeries?: number;
  restaurants_bars?: number;
  fitness?: number;
  rail_stations?: number;
  tram_stops?: number;
  bus_stops?: number;
  supermarkets?: number;
  unis_colleges?: number;
  schools_kitas?: number;
}

export interface ListingDistances {
  nearest_rail_m?: number | null;
  nearest_cafe_m?: number | null;
  nearest_pedestrian_m?: number | null;
}

export interface Listing {
  id: string;
  url: string;
  title: string;
  description?: string;
  image?: string;
  plz?: string;
  district?: string;
  price?: string;
  area_m2?: string;
  lat: number | null;
  lon: number | null;
  first_seen?: string;
  last_seen?: string;
  price_eur: number | null;
  negotiable?: boolean;
  price_kind?: "monthly" | "per_sqm" | "purchase" | null;
  area_sqm: number | null;
  area_source?: "listing" | "title" | null;
  listing_type?: ListingType;
  eur_per_sqm: number | null;
  space_category?: SpaceCategory;
  floor_hint?: FloorHint;
  signals?: ListingSignals;
  days_on_market?: number;
  nearby?: ListingNearby;
  distances?: ListingDistances;
  pedestrian_zone?: boolean;
  foot_traffic: number | null;
  // dynamic score computed client-side for selected business use
  _score?: number | null;
}

export interface BusinessUse {
  id: string;
  label: string;
  hint: string;
  w: Record<string, number>;
  ped: number;
  layers: string[];
  competition: string | null;
  requirements?: string[];
}

export interface CafeSummaryEval {
  score: number;
  verdict: CafeVerdict;
  eps_vs_district_pct: number | null;
  coffees_per_day_breakeven: number | null;
  competition_density: string;
}

export interface AssessSummaryEntry {
  zone_class: string | null;
  zone_label: string | null;
  status: Record<string, AssessmentStatus>;
  cafe?: CafeSummaryEval | null;
}

export interface AssessSummary {
  _meta: {
    generated_at: string;
    disclaimer: string;
    status_labels: Record<string, string>;
    uses: Array<{ id: string; label: string; requirements: string[] }>;
  };
  listings: Record<string, AssessSummaryEntry>;
}

export interface CafeDecision {
  score: number;
  verdict: CafeVerdict;
  pillars: {
    demand: number;
    competition: number;
    space: number;
    economics: number;
    zoning: number;
  };
  metrics: {
    monthly_rent_eur: number | null;
    district_median_eps: number | null;
    eps_vs_district_pct: number | null;
    daily_rent_eur: number | null;
    coffees_per_day_breakeven: number | null;
    negotiation_leverage: "hoch" | "mittel" | "gering";
    competition_density: string;
  };
  pros: string[];
  risks: string[];
  landlord_questions: string[];
}

export interface BPlanFeature {
  planname?: string;
  planartname?: string;
  bezirk?: string;
  bp_rechtsstand?: string;
  scan_www?: string;
  grund_www?: string;
  inhalt?: string;
}

export interface UseAssessment {
  use_id: string;
  status: AssessmentStatus;
  zone_class: string | null;
  zone_label: string | null;
  confidence: "high" | "medium" | "low";
  reasons: string[];
  evidence: string[];
  sources: Array<{
    name: string;
    service?: string;
    dataset?: string;
    license?: string;
    retrieved_at?: string;
  }>;
  missing: string[];
  next_steps: string[];
}

export interface AssessDetail {
  zone_class: string | null;
  zone_label: string | null;
  planning: {
    fnp?: Array<{ nutzungsart?: string; zweckbestimmung?: string }>;
    bplan_fest?: BPlanFeature[];
    bplan_pending?: BPlanFeature[];
  };
  assessments: Record<string, UseAssessment>;
  cafe_decision?: CafeDecision;
}

export interface DistrictBenchmark {
  listing_count: number;
  retail_count: number;
  median_rent_eur: number | null;
  median_eps: number | null;
  p25_eps: number | null;
  p75_eps: number | null;
  median_area_sqm: number | null;
  median_foot_traffic: number | null;
  median_cafes_400m: number | null;
}

export type HeatMode = "off" | "count" | "eps" | "score" | "cafe" | "soft";
export type SortMode = "cafe" | "score" | "rent" | "eps" | "area" | "new" | "title";

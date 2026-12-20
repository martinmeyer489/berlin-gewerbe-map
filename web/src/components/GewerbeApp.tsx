"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import {
  Building2,
  Compass,
  List,
  Map as MapIcon,
  Moon,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Star,
  Sun,
  X,
} from "lucide-react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { CompareDialog } from "@/components/CompareDialog";
import { DistrictBenchmarksDialog } from "@/components/DistrictBenchmarksDialog";
import { KiezTrendDialog } from "@/components/KiezTrendDialog";
import { ListingInspector } from "@/components/ListingInspector";
import { SavedSearches } from "@/components/SavedSearches";
import { evalUseOf, listingMatcher, presetOf, type SearchFilters } from "@/lib/filters";
import { dateDe, priceDropPct } from "@/lib/insights";
import {
  freshSince,
  loadSearches,
  MAX_SEARCHES,
  searchName,
  snapshot,
  storeSearches,
  type Fresh,
  type SavedSearch,
} from "@/lib/savedSearches";
import {
  areaText,
  BREAKEVEN_UNIT_BY_USE,
  DAY_MS,
  epsText,
  fmt0,
  fmt1,
  FOUNDER_PRESETS,
  median,
  monthlyRentOf,
  priceText,
  scoreTierColor,
  TYPE_LABELS,
  VERDICT_FROM_CODE,
  VERDICT_META,
} from "@/lib/format";
import type {
  AssessDetail,
  AssessSummary,
  BusinessUse,
  DistrictBenchmark,
  HeatMode,
  Listing,
  SortMode,
} from "@/lib/types";

const MapView = dynamic(() => import("@/components/MapView").then((m) => m.MapView), {
  ssr: false,
  loading: () => (
    <div className="flex h-full w-full items-center justify-center bg-muted/30 text-sm text-muted-foreground">
      Karte wird geladen…
    </div>
  ),
});

const GENERIC_USE: BusinessUse = {
  id: "generic",
  label: "Alle Flächen",
  hint: "Wähle oben dein Vorhaben (z. B. Café, Fitnessstudio, Yoga, Laden) für eine maßgeschneiderte Kiez- & Flächen-Bewertung.",
  w: { transit: 3, retail: 2, gastro: 1.5, education: 1.5, culture: 1 },
  ped: 15,
  layers: ["transit", "pedestrian"],
  competition: null,
};

const FAV_KEY = "gewerbe-map:favs";
const THEME_KEY = "gewerbe-map:theme";
const PAGE_SIZE = 60;

export function GewerbeApp() {
  const [listings, setListings] = React.useState<Listing[]>([]);
  const [uses, setUses] = React.useState<Record<string, BusinessUse>>({ generic: GENERIC_USE });
  const [assessSummary, setAssessSummary] = React.useState<AssessSummary | null>(null);
  const [benchmarks, setBenchmarks] = React.useState<Record<string, DistrictBenchmark>>({});
  const [detailsCache, setDetailsCache] = React.useState<Record<string, AssessDetail | null>>({});
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

  const [isDark, setIsDark] = React.useState(false);
  const [mobileView, setMobileView] = React.useState<"map" | "list">("list");

  // Founder selection & filters
  const [currentCase, setCurrentCase] = React.useState<string>("cafe");
  const [query, setQuery] = React.useState("");
  const [sortMode, setSortMode] = React.useState<SortMode>("fit");
  const [types, setTypes] = React.useState<string[]>(["rent"]);
  const [maxRent, setMaxRent] = React.useState<string>("");
  const [minArea, setMinArea] = React.useState<string>("");
  const [maxArea, setMaxArea] = React.useState<string>("");
  const [district, setDistrict] = React.useState<string>("");
  const [selectedKiez, setSelectedKiez] = React.useState<{ id: string; name: string } | null>(null);
  const [pricedOnly, setPricedOnly] = React.useState(false);
  const [favOnly, setFavOnly] = React.useState(false);
  const [hideUnfit, setHideUnfit] = React.useState(false);

  // Simple 1-click Founder filters
  const [verdictFilter, setVerdictFilter] = React.useState<"all" | "recommended" | "shortlist">("all");
  const [onlyIdealSize, setOnlyIdealSize] = React.useState(false);
  const [onlyGround, setOnlyGround] = React.useState(false);
  const [onlyCommissionFree, setOnlyCommissionFree] = React.useState(false);
  const [vibeFilter, setVibeFilter] = React.useState<string>("");

  const [heatMode, setHeatMode] = React.useState<HeatMode>("off");
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const [favs, setFavs] = React.useState<Set<string>>(new Set());
  const [listLimit, setListLimit] = React.useState(PAGE_SIZE);
  const [searches, setSearches] = React.useState<SavedSearch[]>([]);
  // what was new when a saved search was opened; stays marked until other filters are used
  const [opened, setOpened] = React.useState<{ id: string; key: string; fresh: Fresh } | null>(null);

  React.useEffect(() => {
    try {
      const savedTheme = localStorage.getItem(THEME_KEY);
      const parsedTheme = savedTheme ? JSON.parse(savedTheme) : null;
      const dark =
        parsedTheme === "dark" ||
        (parsedTheme == null && window.matchMedia("(prefers-color-scheme: dark)").matches);
      setIsDark(dark);
      document.documentElement.classList.toggle("dark", dark);

      const savedFavs = localStorage.getItem(FAV_KEY);
      if (savedFavs) setFavs(new Set(JSON.parse(savedFavs)));
    } catch {}
    setSearches(loadSearches());

    const p = new URLSearchParams(window.location.hash.slice(1));
    if (p.get("use")) setCurrentCase(p.get("use")!);
    if (p.get("q")) setQuery(p.get("q")!);
    if (p.get("sort")) setSortMode(p.get("sort") as SortMode);
    if (p.get("ortsteil")) setDistrict(p.get("ortsteil")!);
    if (p.get("maxrent")) setMaxRent(p.get("maxrent")!);
    if (p.get("minarea")) setMinArea(p.get("minarea")!);
    if (p.get("maxarea")) setMaxArea(p.get("maxarea")!);
    if (p.has("priced")) setPricedOnly(true);
    if (p.has("fav")) setFavOnly(true);
    if (p.has("hideunfit")) setHideUnfit(true);
    if (p.get("heat")) setHeatMode(p.get("heat") as HeatMode);
    if (p.get("id")) setActiveId(p.get("id"));
    const t = p.get("types");
    if (t != null) setTypes(t === "none" ? [] : t.split(","));
  }, []);

  const toggleTheme = () => {
    const next = !isDark;
    setIsDark(next);
    document.documentElement.classList.toggle("dark", next);
    try {
      localStorage.setItem(THEME_KEY, JSON.stringify(next ? "dark" : "light"));
    } catch {}
  };

  React.useEffect(() => {
    const bust = `?v=${Date.now()}`;
    Promise.all([
      fetch(`/data/listings.json${bust}`).then((r) => {
        if (!r.ok) throw new Error(`listings.json HTTP ${r.status}`);
        return r.json();
      }),
      fetch(`/data/business_uses.json${bust}`)
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null),
      fetch(`/data/assess_summary.json${bust}`)
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null),
      fetch(`/data/benchmarks.json${bust}`)
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null),
    ])
      .then(([rawListings, catalog, summary, bench]) => {
        setListings(rawListings);
        if (catalog?.uses) {
          const map: Record<string, BusinessUse> = { generic: GENERIC_USE };
          for (const u of catalog.uses) map[u.id] = u;
          setUses(map);
        }
        if (summary) setAssessSummary(summary);
        if (bench) setBenchmarks(bench);
        setLoading(false);
      })
      .catch((err) => {
        setLoadError(err.message);
        setLoading(false);
      });
  }, []);

  React.useEffect(() => {
    if (!activeId || activeId in detailsCache) return;
    fetch(`/data/assess/${encodeURIComponent(activeId)}.json`)
      .then((r) => (r.ok ? r.json() : null))
      .then((rec) => setDetailsCache((prev) => ({ ...prev, [activeId]: rec })))
      .catch(() => setDetailsCache((prev) => ({ ...prev, [activeId]: null })));
  }, [activeId, detailsCache]);

  React.useEffect(() => {
    if (loading) return;
    const p = new URLSearchParams();
    if (currentCase !== "cafe") p.set("use", currentCase);
    if (query.trim()) p.set("q", query.trim());
    if (sortMode !== "fit") p.set("sort", sortMode);
    if (types.join(",") !== "rent") p.set("types", types.join(",") || "none");
    if (maxRent) p.set("maxrent", maxRent);
    if (minArea) p.set("minarea", minArea);
    if (maxArea) p.set("maxarea", maxArea);
    if (district) p.set("ortsteil", district);
    if (pricedOnly) p.set("priced", "1");
    if (favOnly) p.set("fav", "1");
    if (hideUnfit) p.set("hideunfit", "1");
    if (heatMode !== "off") p.set("heat", heatMode);
    if (activeId) p.set("id", activeId);
    const h = p.toString();
    window.history.replaceState(null, "", h ? `#${h}` : window.location.pathname);
  }, [
    loading,
    currentCase,
    query,
    sortMode,
    types,
    maxRent,
    minArea,
    maxArea,
    district,
    pricedOnly,
    favOnly,
    hideUnfit,
    heatMode,
    activeId,
  ]);

  const currentUse = uses[currentCase] ?? GENERIC_USE;
  const evalUseId = evalUseOf(currentCase);
  const activePreset = presetOf(currentCase);

  const scoredListings = React.useMemo(() => {
    if (!listings.length) return [];
    const raws = listings.map((l) => {
      if (!l.nearby) return null;
      let raw = 0;
      for (const [k, w] of Object.entries(currentUse.w)) {
        raw += ((l.nearby as Record<string, number>)[k] || 0) * w;
      }
      if (l.pedestrian_zone) raw += currentUse.ped;
      return raw;
    });
    const validRaws = raws.filter((x): x is number => x != null);
    const maxLog = Math.log1p(Math.max(...validRaws, 1));
    return listings.map((l, idx) => {
      const r = raws[idx];
      return {
        ...l,
        _score: r == null ? l.foot_traffic : Math.round((100 * Math.log1p(r)) / maxLog),
      };
    });
  }, [listings, currentUse]);

  const districtCounts = React.useMemo(() => {
    const c: Record<string, number> = {};
    for (const l of listings) {
      if (l.district) c[l.district] = (c[l.district] || 0) + 1;
    }
    return Object.entries(c).sort((a, b) => a[0].localeCompare(b[0], "de"));
  }, [listings]);

  const nearbyMax = React.useMemo(() => {
    const keys = [
      "rail_stations",
      "tram_stops",
      "bus_stops",
      "supermarkets",
      "retail",
      "cafes",
      "cafes_150m",
      "bakeries",
      "fitness",
      "restaurants_bars",
      "unis_colleges",
      "schools_kitas",
      "culture",
    ] as const;
    const out: Record<string, number> = {};
    for (const k of keys) {
      const xs = listings
        .map((l) => l.nearby?.[k])
        .filter((x): x is number => x != null)
        .sort((a, b) => a - b);
      out[k] = Math.max(1, xs[Math.floor(xs.length * 0.95)] ?? 1);
    }
    return out;
  }, [listings]);

  const baselineFirstSeen = React.useMemo(() => {
    const dates = listings.map((l) => l.first_seen).filter((x): x is string => !!x).sort();
    return dates[0] ?? null;
  }, [listings]);

  const isNewListing = React.useCallback(
    (l: Listing) =>
      Boolean(
        l.first_seen &&
          baselineFirstSeen &&
          l.first_seen > baselineFirstSeen &&
          Date.now() - Date.parse(l.first_seen) < 7 * DAY_MS
      ),
    [baselineFirstSeen]
  );

  const filters = React.useMemo<SearchFilters>(
    () => ({
      useCase: currentCase,
      query,
      types,
      maxRent,
      minArea,
      maxArea,
      district,
      kiez: selectedKiez,
      vibe: vibeFilter,
      pricedOnly,
      hideUnfit,
      verdict: verdictFilter,
      idealSize: onlyIdealSize,
      ground: onlyGround,
      commissionFree: onlyCommissionFree,
    }),
    [
      currentCase,
      query,
      types,
      maxRent,
      minArea,
      maxArea,
      district,
      selectedKiez,
      vibeFilter,
      pricedOnly,
      hideUnfit,
      verdictFilter,
      onlyIdealSize,
      onlyGround,
      onlyCommissionFree,
    ]
  );

  const filtered = React.useMemo(() => {
    const matches = listingMatcher(filters, assessSummary);
    return scoredListings.filter((l) => (!favOnly || favs.has(l.id)) && matches(l));
  }, [scoredListings, assessSummary, filters, favOnly, favs]);

  // Saved searches: kept in this browser only
  const filterKey = React.useMemo(() => JSON.stringify(filters), [filters]);
  const savedMatch = searches.find((s) => JSON.stringify(s.filters) === filterKey) || null;
  const freshBySearch = React.useMemo(
    () => new Map(loading ? [] : searches.map((s) => [s.id, freshSince(s, listings, assessSummary)])),
    [searches, listings, assessSummary, loading]
  );
  const activeFresh = opened && opened.key === filterKey ? opened.fresh : null;

  const updateSearches = (next: SavedSearch[]) => {
    setSearches(next);
    storeSearches(next);
  };

  const saveSearch = () => {
    if (loading || savedMatch || searches.length >= MAX_SEARCHES) return;
    updateSearches([
      ...searches,
      {
        id: String(Date.now()),
        name: searchName(filters, currentUse.label),
        filters,
        ...snapshot(filters, listings, assessSummary),
      },
    ]);
  };

  const openSearch = (s: SavedSearch) => {
    if (loading) return;
    const f = s.filters;
    const key = JSON.stringify(f);
    setCurrentCase(f.useCase);
    setQuery(f.query);
    setTypes(f.types);
    setMaxRent(f.maxRent);
    setMinArea(f.minArea);
    setMaxArea(f.maxArea);
    setDistrict(f.district);
    setSelectedKiez(f.kiez);
    setVibeFilter(f.vibe);
    setPricedOnly(f.pricedOnly);
    setHideUnfit(f.hideUnfit);
    setVerdictFilter(f.verdict);
    setOnlyIdealSize(f.idealSize);
    setOnlyGround(f.ground);
    setOnlyCommissionFree(f.commissionFree);
    setFavOnly(false);
    const fresh = freshBySearch.get(s.id) ?? new Map();
    // clicking the open search again must not wipe its markers
    if (opened?.id !== s.id || opened.key !== filterKey || fresh.size) setOpened({ id: s.id, key, fresh });
    updateSearches(
      searches.map((x) => (x.id === s.id ? { ...x, ...snapshot(f, listings, assessSummary) } : x))
    );
  };

  // Sort listings
  const sorted = React.useMemo(() => {
    const byNum =
      (get: (l: Listing) => number | null | undefined, dir: 1 | -1) => (a: Listing, b: Listing) => {
        const x = get(a);
        const y = get(b);
        if (x == null) return y == null ? 0 : 1;
        if (y == null) return -1;
        return dir * (x - y);
      };
    const arr = [...filtered];
    if (sortMode === "fit") {
      arr.sort(
        byNum((l) => assessSummary?.listings[l.id]?.fit?.[evalUseId]?.[0] ?? l._score, -1)
      );
    } else if (sortMode === "rent") {
      arr.sort(byNum(monthlyRentOf, 1));
    } else if (sortMode === "eps") {
      arr.sort(byNum((l) => l.eur_per_sqm, 1));
    } else if (sortMode === "area") {
      arr.sort(byNum((l) => l.area_sqm, -1));
    } else if (sortMode === "new") {
      arr.sort(byNum((l) => (l.first_seen ? Date.parse(l.first_seen) : null), -1));
    } else if (sortMode === "title") {
      arr.sort((a, b) => (a.title || "").localeCompare(b.title || "", "de"));
    }
    if (activeFresh?.size) {
      arr.sort((a, b) => Number(activeFresh.has(b.id)) - Number(activeFresh.has(a.id)));
    }
    return arr;
  }, [filtered, sortMode, assessSummary, evalUseId, activeFresh]);

  React.useEffect(() => {
    setListLimit(PAGE_SIZE);
  }, [filtered.length, sortMode]);

  const toggleFav = (id: string) => {
    setFavs((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      try {
        localStorage.setItem(FAV_KEY, JSON.stringify([...next]));
      } catch {}
      return next;
    });
  };

  const resetAllFilters = () => {
    setQuery("");
    setTypes(["rent"]);
    setMaxRent("");
    setMinArea("");
    setMaxArea("");
    setDistrict("");
    setSelectedKiez(null);
    setVibeFilter("");
    setPricedOnly(false);
    setFavOnly(false);
    setHideUnfit(false);
    setVerdictFilter("all");
    setOnlyIdealSize(false);
    setOnlyGround(false);
    setOnlyCommissionFree(false);
  };

  const activeFilterCount =
    (types.join(",") !== "rent" ? 1 : 0) +
    (maxRent ? 1 : 0) +
    (minArea ? 1 : 0) +
    (maxArea ? 1 : 0) +
    (district ? 1 : 0) +
    (selectedKiez ? 1 : 0) +
    (vibeFilter ? 1 : 0) +
    (pricedOnly ? 1 : 0) +
    (favOnly ? 1 : 0) +
    (hideUnfit ? 1 : 0);

  const medRent = React.useMemo(() => median(filtered.map(monthlyRentOf)), [filtered]);
  const medEps = React.useMemo(() => median(filtered.map((l) => l.eur_per_sqm)), [filtered]);
  const topMatches = React.useMemo(
    () =>
      filtered.filter((l) => {
        const c = assessSummary?.listings[l.id]?.fit?.[evalUseId]?.[5];
        return c === "r" || c === "w";
      }).length,
    [filtered, assessSummary, evalUseId]
  );

  const starredListings = React.useMemo(
    () => scoredListings.filter((l) => favs.has(l.id)),
    [scoredListings, favs]
  );

  const listingsById = React.useMemo(() => new Map(listings.map((l) => [l.id, l])), [listings]);

  const activeListing = React.useMemo(
    () => scoredListings.find((l) => l.id === activeId) || null,
    [scoredListings, activeId]
  );

  const otherUses = React.useMemo(
    () =>
      Object.values(uses).filter(
        (u) => u.id !== "generic" && !FOUNDER_PRESETS.some((p) => p.id === u.id)
      ),
    [uses]
  );

  const beUnit = BREAKEVEN_UNIT_BY_USE[evalUseId] || "Einheiten";

  return (
    <div className="flex h-dvh w-screen flex-col overflow-hidden bg-background text-foreground">
      {/* Top Navbar */}
      <header className="flex shrink-0 flex-col border-b bg-card">
        <div className="flex h-13 items-center justify-between gap-2 px-3 py-2 sm:px-4">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-sm font-extrabold text-white shadow-sm">
              G
            </div>
            <div className="min-w-0">
              <h1 className="truncate text-sm font-extrabold tracking-tight sm:text-base">
                Gewerbeflächen Berlin
              </h1>
              <p className="hidden truncate text-[11px] text-muted-foreground lg:block">
                Standort-Finder für Gründer · 542 Kieze · Nachbarschafts-Stil · Wettbewerb & Miete
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2">
            <CompareDialog
              starredListings={starredListings}
              assessSummary={assessSummary}
              currentUse={currentUse}
              onSelectListing={(id) => setActiveId(id)}
            />

            <Button
              variant={heatMode === "kieze" ? "default" : "outline"}
              size="sm"
              onClick={() => setHeatMode((m) => (m === "kieze" ? "off" : "kieze"))}
              className="hidden h-8 gap-1.5 text-xs sm:inline-flex"
            >
              <Compass className="h-3.5 w-3.5" />
              542 Kieze
            </Button>

            {Object.keys(benchmarks).length > 0 && (
              <DistrictBenchmarksDialog
                benchmarks={benchmarks}
                selectedDistrict={district}
                onSelectDistrict={setDistrict}
              />
            )}

            <div className="flex rounded-lg border bg-muted p-0.5 md:hidden">
              <Button
                size="sm"
                variant={mobileView === "list" ? "secondary" : "ghost"}
                className="h-7 px-2 text-xs"
                onClick={() => setMobileView("list")}
              >
                <List className="h-3.5 w-3.5" />
              </Button>
              <Button
                size="sm"
                variant={mobileView === "map" ? "secondary" : "ghost"}
                className="h-7 px-2 text-xs"
                onClick={() => setMobileView("map")}
              >
                <MapIcon className="h-3.5 w-3.5" />
              </Button>
            </div>

            <Button
              size="icon"
              variant="outline"
              onClick={toggleTheme}
              aria-label="Hell/Dunkel umschalten"
              className="h-8 w-8"
            >
              {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
          </div>
        </div>

        {/* Simple 1-Click Founder Presets Strip */}
        <div className="flex items-center gap-1.5 overflow-x-auto border-t bg-muted/30 px-3 py-1.5 sm:px-4">
          <span className="shrink-0 text-[11px] font-semibold text-muted-foreground">
            Was eröffnest du?
          </span>
          {FOUNDER_PRESETS.map((p) => {
            const active = currentCase === p.id;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => setCurrentCase(p.id)}
                className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold transition-all ${
                  active
                    ? "border-primary bg-primary text-primary-foreground shadow-sm"
                    : "border-border bg-card text-foreground hover:bg-muted"
                }`}
              >
                <span>{p.emoji}</span>
                <span>{p.shortLabel}</span>
              </button>
            );
          })}
          {otherUses.length > 0 && (
            <Select
              value={otherUses.some((u) => u.id === currentCase) ? currentCase : "__more__"}
              onValueChange={(v) => {
                if (v !== "__more__") setCurrentCase(v);
              }}
            >
              <SelectTrigger className="h-7 w-[152px] shrink-0 rounded-full text-xs">
                <SelectValue placeholder="Weitere…" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__more__" disabled>
                  Weitere Konzepte…
                </SelectItem>
                {otherUses.map((u) => (
                  <SelectItem key={u.id} value={u.id} className="text-xs">
                    {u.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
        </div>
      </header>

      {/* Main Workspace */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {/* Left Sidebar */}
        <aside
          className={`flex min-h-0 w-full shrink-0 flex-col border-r bg-card md:w-[420px] xl:w-[450px] ${
            mobileView === "map" ? "hidden md:flex" : "flex"
          }`}
        >
          {/* Controls Header */}
          <div className="shrink-0 space-y-2.5 border-b p-3">
            {/* KPI Strip */}
            <div className="grid grid-cols-4 gap-1.5">
              <div className="rounded-lg bg-muted/60 px-2.5 py-1.5">
                <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                  Flächen
                </div>
                <div id="k-count" className="text-sm font-bold">
                  {fmt0(filtered.length)}
                </div>
              </div>
              <div className="rounded-lg bg-muted/60 px-2.5 py-1.5">
                <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                  Gute Matches
                </div>
                <div className="truncate text-sm font-bold text-emerald-600 dark:text-emerald-400">
                  {fmt0(topMatches)}
                </div>
              </div>
              <div className="rounded-lg bg-muted/60 px-2.5 py-1.5">
                <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                  Miete Med.
                </div>
                <div id="k-rent" className="truncate text-sm font-bold">
                  {medRent != null ? `${fmt0(medRent)} €` : "–"}
                </div>
              </div>
              <div className="rounded-lg bg-muted/60 px-2.5 py-1.5">
                <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                  €/m² Med.
                </div>
                <div id="k-eps" className="truncate text-sm font-bold">
                  {medEps != null ? `${fmt1(medEps)} €` : "–"}
                </div>
              </div>
            </div>

            {/* Active Kiez / Ortsteil Chip */}
            {(selectedKiez || district) && (
              <div className="flex items-center justify-between gap-2 rounded-lg border border-primary/40 bg-primary/10 px-2.5 py-1.5 text-xs">
                <span className="min-w-0 truncate font-medium">
                  {selectedKiez ? "Kiez" : "Ortsteil"}: <b>{selectedKiez?.name || district}</b>
                </span>
                <span className="flex shrink-0 items-center gap-1">
                  <KiezTrendDialog
                    kiez={selectedKiez}
                    district={
                      district ||
                      listings.find((l) => assessSummary?.listings[l.id]?.kiez?.id === selectedKiez?.id)
                        ?.district ||
                      ""
                    }
                  />
                  <button
                    type="button"
                    aria-label="Gebietsfilter entfernen"
                    onClick={() => (selectedKiez ? setSelectedKiez(null) : setDistrict(""))}
                    className="rounded p-0.5 hover:bg-primary/20"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </span>
              </div>
            )}

            {/* Search & Sort */}
            <div className="flex gap-1.5">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Suche: Kiez (z.B. Reuterkiez), Ortsteil, PLZ…"
                  className="h-9 pl-8 text-xs"
                />
              </div>
              <Select value={sortMode} onValueChange={(v) => setSortMode(v as SortMode)}>
                <SelectTrigger className="h-9 w-[138px] text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="fit">Beste Eignung ↓</SelectItem>
                  <SelectItem value="rent">Miete ↑</SelectItem>
                  <SelectItem value="eps">€/m² ↑</SelectItem>
                  <SelectItem value="area">Fläche ↓</SelectItem>
                  <SelectItem value="new">Neueste</SelectItem>
                  <SelectItem value="title">Titel</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {/* Simple Founder Filter Pills */}
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() =>
                  setVerdictFilter((v) => (v === "recommended" ? "all" : "recommended"))
                }
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  verdictFilter === "recommended"
                    ? "border-emerald-500 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "hover:bg-muted"
                }`}
              >
                <Sparkles className="h-3 w-3" /> Top-Matches
              </button>
              <button
                type="button"
                onClick={() => setOnlyIdealSize((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyIdealSize ? "border-primary bg-primary/15 text-primary" : "hover:bg-muted"
                }`}
              >
                Idealgröße ({activePreset.idealMinSqm}–{activePreset.idealMaxSqm} m²)
              </button>
              <button
                type="button"
                onClick={() => setOnlyGround((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyGround ? "border-primary bg-primary/15 text-primary" : "hover:bg-muted"
                }`}
              >
                Erdgeschoss
              </button>
              <button
                type="button"
                onClick={() => setOnlyCommissionFree((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyCommissionFree
                    ? "border-emerald-500 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "hover:bg-muted"
                }`}
              >
                Provisionsfrei
              </button>
            </div>

            <SavedSearches
              searches={searches}
              fresh={freshBySearch}
              activeId={savedMatch?.id ?? null}
              isSaved={!!savedMatch}
              onSave={saveSearch}
              onOpen={openSearch}
              onDelete={(id) => updateSearches(searches.filter((s) => s.id !== id))}
            />

            {/* Collapsible Advanced & Vibe Filters */}
            <Accordion type="single" collapsible className="rounded-lg border px-2.5">
              <AccordionItem value="filters" className="border-0">
                <AccordionTrigger className="py-2 text-xs font-semibold hover:no-underline">
                  <span className="flex items-center gap-1.5">
                    <SlidersHorizontal className="h-3.5 w-3.5 text-muted-foreground" />
                    Budget, Kiez-Stil & weitere Filter
                    {activeFilterCount > 0 && (
                      <Badge className="h-4 px-1.5 text-[10px]">{activeFilterCount}</Badge>
                    )}
                  </span>
                </AccordionTrigger>
                <AccordionContent className="space-y-2.5 pb-3 pt-1 text-xs">
                  <div className="grid grid-cols-3 gap-2">
                    <Input
                      type="number"
                      min={0}
                      step={100}
                      placeholder="Max €/Monat"
                      value={maxRent}
                      onChange={(e) => setMaxRent(e.target.value)}
                      className="h-8 text-xs"
                    />
                    <Input
                      type="number"
                      min={0}
                      step={10}
                      placeholder="Min m²"
                      value={minArea}
                      onChange={(e) => setMinArea(e.target.value)}
                      className="h-8 text-xs"
                    />
                    <Input
                      type="number"
                      min={0}
                      step={10}
                      placeholder="Max m²"
                      value={maxArea}
                      onChange={(e) => setMaxArea(e.target.value)}
                      className="h-8 text-xs"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <Select
                      value={vibeFilter || "__all__"}
                      onValueChange={(v) => setVibeFilter(v === "__all__" ? "" : v)}
                    >
                      <SelectTrigger className="h-8 text-xs">
                        <SelectValue placeholder="Alle Kiez-Stile" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">Alle Kiez-Stile</SelectItem>
                        <SelectItem value="hip_gastro">🎨 Szene- & Gastro-Kiez</SelectItem>
                        <SelectItem value="affluent_residential">🌳 Kaufkraftstarker Wohn-Kiez</SelectItem>
                        <SelectItem value="commercial_hub">🛍️ 1A-Einkaufslage</SelectItem>
                        <SelectItem value="business_commuter">💼 Büro- & Pendler-Hub</SelectItem>
                        <SelectItem value="maker_industrial">🏭 Gewerbe- & Macher-Quartier</SelectItem>
                        <SelectItem value="neighborhood_local">🏘️ Nachbarschafts-Kiez</SelectItem>
                      </SelectContent>
                    </Select>

                    <Select
                      value={district || "__all__"}
                      onValueChange={(v) => setDistrict(v === "__all__" ? "" : v)}
                    >
                      <SelectTrigger className="h-8 text-xs">
                        <SelectValue placeholder="Alle Ortsteile" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">Alle Ortsteile</SelectItem>
                        {districtCounts.map(([d, n]) => (
                          <SelectItem key={d} value={d}>
                            {d} ({n})
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    {(
                      [
                        ["rent", "Miete"],
                        ["sale", "Kauf/Ablöse"],
                        ["cowork", "Coworking"],
                      ] as const
                    ).map(([t, lbl]) => (
                      <label key={t} className="flex cursor-pointer items-center gap-1.5">
                        <Checkbox
                          checked={types.includes(t)}
                          onCheckedChange={(chk) =>
                            setTypes((prev) =>
                              chk ? [...prev, t] : prev.filter((x) => x !== t)
                            )
                          }
                        />
                        <span>{lbl}</span>
                      </label>
                    ))}
                    <label className="flex cursor-pointer items-center gap-1.5">
                      <Checkbox checked={pricedOnly} onCheckedChange={(v) => setPricedOnly(!!v)} />
                      <span>nur mit Preis</span>
                    </label>
                    <label className="flex cursor-pointer items-center gap-1.5">
                      <Checkbox checked={favOnly} onCheckedChange={(v) => setFavOnly(!!v)} />
                      <span>Merkliste ★</span>
                    </label>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={resetAllFilters}
                      className="ml-auto h-7 px-2 text-xs text-muted-foreground"
                    >
                      <RotateCcw className="mr-1 h-3 w-3" /> Reset
                    </Button>
                  </div>
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          </div>

          {/* Listing Cards */}
          <div
            id="list"
            className="min-h-0 flex-1 space-y-2 overflow-y-auto p-2.5"
            onScroll={(e) => {
              const el = e.currentTarget;
              if (
                listLimit < sorted.length &&
                el.scrollTop + el.clientHeight > el.scrollHeight - 500
              ) {
                setListLimit((n) => n + PAGE_SIZE);
              }
            }}
          >
            {loading ? (
              <div className="py-12 text-center text-xs text-muted-foreground">
                Lade Berliner Gewerbeflächen & 542 Kiez-Profile…
              </div>
            ) : loadError ? (
              <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-xs text-destructive">
                Fehler beim Laden: {loadError}
              </div>
            ) : sorted.length === 0 ? (
              <div className="space-y-2 py-12 text-center text-xs text-muted-foreground">
                <p>Keine Flächen passen zu diesen Filtern.</p>
                <Button size="sm" variant="outline" onClick={resetAllFilters}>
                  Filter zurücksetzen
                </Button>
              </div>
            ) : (
              sorted.slice(0, listLimit).map((l) => {
                const entry = assessSummary?.listings[l.id];
                const fit = entry?.fit?.[evalUseId];
                const kiez = entry?.kiez;
                const displayScore = fit ? fit[0] : l._score ?? l.foot_traffic;
                const verdictInfo = fit ? VERDICT_META[VERDICT_FROM_CODE[fit[5]]] : null;
                const breakeven = fit?.[6];
                const isActive = l.id === activeId;
                const isFav = favs.has(l.id);

                return (
                  <div
                    key={l.id}
                    onClick={() => setActiveId(l.id)}
                    className={`card group flex cursor-pointer flex-col gap-2 rounded-xl border p-2.5 transition-all hover:bg-muted/40 ${
                      isActive
                        ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                        : "border-border/70 bg-card"
                    }`}
                  >
                    <div className="flex gap-2.5">
                      <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-lg bg-muted">
                        {l.image ? (
                          <img
                            src={l.image}
                            alt=""
                            loading="lazy"
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <div className="flex h-full w-full items-center justify-center text-muted-foreground/40">
                            <Building2 className="h-6 w-6" />
                          </div>
                        )}
                        <div
                          className="absolute bottom-1 left-1 flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-extrabold text-white shadow"
                          style={{ background: scoreTierColor(displayScore) }}
                        >
                          {displayScore ?? "–"}
                        </div>
                      </div>

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-start justify-between gap-1.5">
                          <h3 className="line-clamp-2 text-xs font-semibold leading-snug">
                            {l.title}
                          </h3>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleFav(l.id);
                            }}
                            aria-label="Auf die Merkliste"
                            className={`shrink-0 p-0.5 transition-colors ${
                              isFav
                                ? "text-amber-500"
                                : "text-muted-foreground/30 hover:text-amber-500"
                            }`}
                          >
                            <Star className={`h-4 w-4 ${isFav ? "fill-current" : ""}`} />
                          </button>
                        </div>

                        {kiez ? (
                          <div className="truncate text-[11px] text-muted-foreground">
                            <b className="text-foreground/90">{kiez.name}</b> · {kiez.vibe}
                          </div>
                        ) : (
                          <div className="text-[11px] text-muted-foreground">
                            {l.plz} {l.district}
                          </div>
                        )}

                        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
                          <span className="font-bold text-emerald-600 dark:text-emerald-400">
                            {priceText(l)}
                          </span>
                          {areaText(l) && (
                            <span className="text-muted-foreground">{areaText(l)}</span>
                          )}
                          {epsText(l) && (
                            <span className="text-muted-foreground">{epsText(l)}</span>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-1 text-[10px]">
                          {verdictInfo && (
                            <Badge variant={verdictInfo.badgeVariant} className="px-1.5 py-0 text-[10px]">
                              {verdictInfo.shortLabel}
                            </Badge>
                          )}
                          {breakeven != null && (
                            <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
                              ~{fmt0(breakeven)} {beUnit}
                            </Badge>
                          )}
                          {(l.commission_free || l.signals?.commission_free) && (
                            <Badge variant="success" className="px-1.5 py-0 text-[10px]">
                              Provisionsfrei
                            </Badge>
                          )}
                          {l.source && l.source !== "kleinanzeigen" && (
                            <Badge variant="info" className="px-1.5 py-0 text-[10px]">
                              {l.source_label || l.source}
                            </Badge>
                          )}
                          {activeFresh?.get(l.id) === "new" ? (
                            <Badge variant="success" className="px-1.5 py-0 text-[10px]">
                              Neu für dich
                            </Badge>
                          ) : (
                            isNewListing(l) && (
                              <Badge variant="success" className="px-1.5 py-0 text-[10px]">
                                Neu
                              </Badge>
                            )
                          )}
                          {(activeFresh?.get(l.id) === "drop" || priceDropPct(l) != null) && (
                            <Badge
                              variant="info"
                              className="px-1.5 py-0 text-[10px]"
                              title={l.price_changed_on ? `bemerkt am ${dateDe(l.price_changed_on)}` : undefined}
                            >
                              Preis gesenkt{priceDropPct(l) ? ` −${priceDropPct(l)} %` : ""}
                            </Badge>
                          )}
                          {l.stale && (
                            <Badge variant="warning" className="px-1.5 py-0 text-[10px]">
                              Zuletzt gesehen am {dateDe(l.last_seen)}
                            </Badge>
                          )}
                          {l.listing_type && l.listing_type !== "rent" && (
                            <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">
                              {TYPE_LABELS[l.listing_type]}
                            </Badge>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* 4-Pillar Mini Scorecard Bar */}
                    {fit && (
                      <div className="grid grid-cols-4 gap-1.5 rounded-lg bg-muted/40 px-2 py-1 text-[10px]">
                        <div>
                          <span className="text-muted-foreground">Kiez </span>
                          <b>{fit[1]}</b>
                        </div>
                        <div>
                          <span className="text-muted-foreground">Stil </span>
                          <b>{fit[2]}</b>
                        </div>
                        <div>
                          <span className="text-muted-foreground">Konk. </span>
                          <b>{fit[3]}</b>
                        </div>
                        <div>
                          <span className="text-muted-foreground">Fläche </span>
                          <b>{fit[4]}</b>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </aside>

        {/* Map Area */}
        <main
          className={`relative min-h-0 flex-1 ${
            mobileView === "list" ? "hidden md:block" : "block"
          }`}
        >
          <MapView
            listings={scoredListings}
            filtered={filtered}
            assessSummary={assessSummary}
            currentUse={currentUse}
            activeId={activeId}
            selectedKiezId={selectedKiez?.id || ""}
            favs={favs}
            hideUnfit={hideUnfit}
            isDark={isDark}
            heatMode={heatMode}
            onHeatModeChange={setHeatMode}
            onSelectListing={(id) => setActiveId(id)}
            onSelectKiez={(id, name) =>
              setSelectedKiez((prev) => (prev?.id === id ? null : { id, name }))
            }
          />
        </main>

        {/* Slide-Over / Docked Inspector */}
        {activeListing && (
          <aside className="absolute inset-0 z-[500] bg-card md:static md:w-[400px] md:shrink-0 md:border-l xl:w-[440px]">
            <ListingInspector
              listing={activeListing}
              detail={detailsCache[activeListing.id]}
              assessMeta={assessSummary?._meta}
              currentUse={currentUse}
              benchmark={activeListing.district ? benchmarks[activeListing.district] : undefined}
              berlinBenchmark={benchmarks._berlin}
              nearbyMax={nearbyMax}
              listingsById={listingsById}
              onSelectListing={setActiveId}
              isFav={favs.has(activeListing.id)}
              onToggleFav={toggleFav}
              onClose={() => setActiveId(null)}
            />
          </aside>
        )}
      </div>
    </div>
  );
}

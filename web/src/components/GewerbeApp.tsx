"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import {
  Building2,
  Coffee,
  List,
  Map as MapIcon,
  Moon,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Star,
  Sun,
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
import { DistrictBenchmarksDialog } from "@/components/DistrictBenchmarksDialog";
import { ListingInspector } from "@/components/ListingInspector";
import {
  areaText,
  DAY_MS,
  epsText,
  fmt0,
  fmt1,
  median,
  monthlyRentOf,
  priceText,
  scoreTierColor,
  STATUS_COLORS,
  TYPE_GROUP,
  TYPE_LABELS,
  VERDICT_META,
} from "@/lib/format";
import type {
  AssessDetail,
  AssessSummary,
  BusinessUse,
  CafeVerdict,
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
  label: "Alle Flächen (nur Lage-Score)",
  hint: "Ausgewogene Gewichtung aller Laufkunden-Faktoren — keine Nutzungsprüfung.",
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

  // Selection & Filters
  const [currentCase, setCurrentCase] = React.useState<string>("cafe");
  const [query, setQuery] = React.useState("");
  const [sortMode, setSortMode] = React.useState<SortMode>("cafe");
  const [types, setTypes] = React.useState<string[]>(["rent"]);
  const [maxRent, setMaxRent] = React.useState<string>("");
  const [minArea, setMinArea] = React.useState<string>("");
  const [maxArea, setMaxArea] = React.useState<string>("");
  const [district, setDistrict] = React.useState<string>("");
  const [pricedOnly, setPricedOnly] = React.useState(false);
  const [favOnly, setFavOnly] = React.useState(false);
  const [hideUnfit, setHideUnfit] = React.useState(false);

  // Café quick filters
  const [verdictFilter, setVerdictFilter] = React.useState<"all" | "recommended" | "shortlist">("all");
  const [onlyGround, setOnlyGround] = React.useState(false);
  const [onlyGastro, setOnlyGastro] = React.useState(false);
  const [onlyTerrace, setOnlyTerrace] = React.useState(false);
  const [onlyLeverage, setOnlyLeverage] = React.useState(false);

  const [heatMode, setHeatMode] = React.useState<HeatMode>("off");
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const [favs, setFavs] = React.useState<Set<string>>(new Set());
  const [listLimit, setListLimit] = React.useState(PAGE_SIZE);

  // Init theme & favs & URL hash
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
    } catch {
      // ignore storage errors
    }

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

  // Fetch data bundle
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

  // Fetch lazy assessment detail when activeId changes
  React.useEffect(() => {
    if (!activeId || activeId in detailsCache) return;
    fetch(`/data/assess/${encodeURIComponent(activeId)}.json`)
      .then((r) => (r.ok ? r.json() : null))
      .then((rec) => {
        setDetailsCache((prev) => ({ ...prev, [activeId]: rec }));
      })
      .catch(() => {
        setDetailsCache((prev) => ({ ...prev, [activeId]: null }));
      });
  }, [activeId, detailsCache]);

  // Write URL hash on state change
  React.useEffect(() => {
    if (loading) return;
    const p = new URLSearchParams();
    if (currentCase !== "cafe") p.set("use", currentCase);
    if (query.trim()) p.set("q", query.trim());
    if (sortMode !== "cafe") p.set("sort", sortMode);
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

  // Dynamic score per selected use case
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

  // Filter listings
  const filtered = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    const maxR = maxRent ? Number(maxRent) : null;
    const minA = minArea ? Number(minArea) : null;
    const maxA = maxArea ? Number(maxArea) : null;

    return scoredListings.filter((l) => {
      if (q) {
        const hay = `${l.title} ${l.district ?? ""} ${l.plz ?? ""} ${l.price ?? ""} ${
          l.description ?? ""
        }`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      const st = currentCase !== "generic" ? assessSummary?.listings[l.id]?.status?.[currentCase] : null;
      if (hideUnfit && st === "likely_unsuitable") return false;
      if (favOnly && !favs.has(l.id)) return false;
      if (district && l.district !== district) return false;
      if (!types.includes(TYPE_GROUP(l))) return false;
      if (pricedOnly && l.price_eur == null) return false;
      const rent = monthlyRentOf(l);
      if (maxR != null && Number.isFinite(maxR) && (rent == null || rent > maxR)) return false;
      if (minA != null && Number.isFinite(minA) && (l.area_sqm == null || l.area_sqm < minA))
        return false;
      if (maxA != null && Number.isFinite(maxA) && (l.area_sqm == null || l.area_sqm > maxA))
        return false;

      // Café quick filters
      const cv = assessSummary?.listings[l.id]?.cafe?.verdict;
      if (verdictFilter === "recommended" && cv !== "recommended") return false;
      if (verdictFilter === "shortlist" && cv !== "recommended" && cv !== "worth_checking")
        return false;
      if (onlyGround && l.floor_hint !== "ground" && l.space_category !== "retail_gastro")
        return false;
      if (onlyGastro && !l.signals?.existing_gastro) return false;
      if (onlyTerrace && !l.signals?.has_terrace) return false;
      if (onlyLeverage && !l.negotiable && (l.days_on_market ?? 0) < 14) return false;

      return true;
    });
  }, [
    scoredListings,
    query,
    maxRent,
    minArea,
    maxArea,
    currentCase,
    assessSummary,
    hideUnfit,
    favOnly,
    favs,
    district,
    types,
    pricedOnly,
    verdictFilter,
    onlyGround,
    onlyGastro,
    onlyTerrace,
    onlyLeverage,
  ]);

  // Sort listings
  const sorted = React.useMemo(() => {
    const byNum = (get: (l: Listing) => number | null | undefined, dir: 1 | -1) => (a: Listing, b: Listing) => {
      const x = get(a);
      const y = get(b);
      if (x == null) return y == null ? 0 : 1;
      if (y == null) return -1;
      return dir * (x - y);
    };
    const arr = [...filtered];
    if (sortMode === "cafe") {
      arr.sort(byNum((l) => assessSummary?.listings[l.id]?.cafe?.score ?? l._score, -1));
    } else if (sortMode === "score") {
      arr.sort(byNum((l) => l._score ?? l.foot_traffic, -1));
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
    return arr;
  }, [filtered, sortMode, assessSummary]);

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
    setPricedOnly(false);
    setFavOnly(false);
    setHideUnfit(false);
    setVerdictFilter("all");
    setOnlyGround(false);
    setOnlyGastro(false);
    setOnlyTerrace(false);
    setOnlyLeverage(false);
  };

  const activeFilterCount =
    (types.join(",") !== "rent" ? 1 : 0) +
    (maxRent ? 1 : 0) +
    (minArea ? 1 : 0) +
    (maxArea ? 1 : 0) +
    (district ? 1 : 0) +
    (pricedOnly ? 1 : 0) +
    (favOnly ? 1 : 0) +
    (hideUnfit ? 1 : 0) +
    (verdictFilter !== "all" ? 1 : 0) +
    (onlyGround ? 1 : 0) +
    (onlyGastro ? 1 : 0) +
    (onlyTerrace ? 1 : 0) +
    (onlyLeverage ? 1 : 0);

  const medRent = React.useMemo(() => median(filtered.map(monthlyRentOf)), [filtered]);
  const medEps = React.useMemo(() => median(filtered.map((l) => l.eur_per_sqm)), [filtered]);
  const topCandidates = React.useMemo(
    () =>
      filtered.filter((l) => {
        const v = assessSummary?.listings[l.id]?.cafe?.verdict;
        return v === "recommended" || v === "worth_checking";
      }).length,
    [filtered, assessSummary]
  );

  const activeListing = React.useMemo(
    () => scoredListings.find((l) => l.id === activeId) || null,
    [scoredListings, activeId]
  );

  const handleUseChange = (val: string) => {
    setCurrentCase(val);
    if (val === "cafe" && sortMode === "score") setSortMode("cafe");
    else if (val !== "cafe" && sortMode === "cafe") setSortMode("score");
  };

  const statusLabels = assessSummary?._meta?.status_labels || {};

  return (
    <div className="flex h-dvh w-screen flex-col overflow-hidden bg-background text-foreground">
      {/* Top Navbar */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b bg-card px-3 sm:px-4">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 font-extrabold text-white shadow-sm">
            G
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-extrabold tracking-tight sm:text-base">
              Gewerbeflächen Berlin
            </h1>
            <p className="hidden truncate text-[11px] text-muted-foreground sm:block">
              Standort- & Café-Mietentscheidung · FNP/B-Plan · OSM-Frequenz
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="hidden w-[220px] md:block">
            <Select value={currentCase} onValueChange={handleUseChange}>
              <SelectTrigger className="h-8 text-xs font-semibold">
                <SelectValue placeholder="Nutzung wählen" />
              </SelectTrigger>
              <SelectContent>
                {Object.values(uses).map((u) => (
                  <SelectItem key={u.id} value={u.id} className="text-xs">
                    {u.id === "generic" ? u.label : `Öffnen: ${u.label}`}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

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
      </header>

      {/* Main Workspace */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {/* Left Sidebar */}
        <aside
          className={`flex min-h-0 w-full shrink-0 flex-col border-r bg-card md:w-[410px] xl:w-[440px] ${
            mobileView === "map" ? "hidden md:flex" : "flex"
          }`}
        >
          {/* Controls Header */}
          <div className="shrink-0 space-y-2.5 border-b p-3">
            {/* Mobile Use Selector */}
            <div className="md:hidden">
              <Select value={currentCase} onValueChange={handleUseChange}>
                <SelectTrigger className="h-9 text-xs font-semibold">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.values(uses).map((u) => (
                    <SelectItem key={u.id} value={u.id} className="text-xs">
                      {u.id === "generic" ? u.label : `Öffnen: ${u.label}`}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {/* KPI Strip */}
            <div className="grid grid-cols-4 gap-1.5">
              <div className="rounded-lg bg-muted/60 px-2.5 py-1.5">
                <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                  Treffer
                </div>
                <div id="k-count" className="text-sm font-bold">
                  {fmt0(filtered.length)}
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
              <div className="rounded-lg bg-muted/60 px-2.5 py-1.5">
                <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                  Café Top
                </div>
                <div className="truncate text-sm font-bold text-emerald-600 dark:text-emerald-400">
                  {fmt0(topCandidates)}
                </div>
              </div>
            </div>

            {/* Search & Sort */}
            <div className="flex gap-1.5">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Suche: Titel, Ortsteil, PLZ…"
                  className="h-9 pl-8 text-xs"
                />
              </div>
              <Select value={sortMode} onValueChange={(v) => setSortMode(v as SortMode)}>
                <SelectTrigger className="h-9 w-[132px] text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="cafe">Café-Score ↓</SelectItem>
                  <SelectItem value="score">Lage-Score ↓</SelectItem>
                  <SelectItem value="rent">Miete ↑</SelectItem>
                  <SelectItem value="eps">€/m² ↑</SelectItem>
                  <SelectItem value="area">Fläche ↓</SelectItem>
                  <SelectItem value="new">Neueste</SelectItem>
                  <SelectItem value="title">Titel</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {/* Café Quick-Filter Pills */}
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
                <Coffee className="h-3 w-3" /> Top-Kandidat
              </button>
              <button
                type="button"
                onClick={() =>
                  setVerdictFilter((v) => (v === "shortlist" ? "all" : "shortlist"))
                }
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  verdictFilter === "shortlist"
                    ? "border-primary bg-primary/15 text-primary"
                    : "hover:bg-muted"
                }`}
              >
                Prüfenswert+
              </button>
              <button
                type="button"
                onClick={() => setOnlyGround((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyGround ? "border-primary bg-primary/15 text-primary" : "hover:bg-muted"
                }`}
              >
                EG / Laden
              </button>
              <button
                type="button"
                onClick={() => setOnlyGastro((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyGastro ? "border-primary bg-primary/15 text-primary" : "hover:bg-muted"
                }`}
              >
                Gastro-Bezug
              </button>
              <button
                type="button"
                onClick={() => setOnlyTerrace((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyTerrace ? "border-primary bg-primary/15 text-primary" : "hover:bg-muted"
                }`}
              >
                Terrasse
              </button>
              <button
                type="button"
                onClick={() => setOnlyLeverage((v) => !v)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  onlyLeverage ? "border-primary bg-primary/15 text-primary" : "hover:bg-muted"
                }`}
              >
                VB / ≥14 T.
              </button>
            </div>

            {/* Collapsible Advanced Filters */}
            <Accordion type="single" collapsible className="rounded-lg border px-2.5">
              <AccordionItem value="filters" className="border-0">
                <AccordionTrigger className="py-2 text-xs font-semibold hover:no-underline">
                  <span className="flex items-center gap-1.5">
                    <SlidersHorizontal className="h-3.5 w-3.5 text-muted-foreground" />
                    Weitere Filter
                    {activeFilterCount > 0 && (
                      <Badge className="h-4 px-1.5 text-[10px]">{activeFilterCount}</Badge>
                    )}
                  </span>
                </AccordionTrigger>
                <AccordionContent className="space-y-2.5 pb-3 pt-1 text-xs">
                  <div className="flex flex-wrap items-center gap-3">
                    {(
                      [
                        ["rent", "Miete"],
                        ["sale", "Kauf/Ablöse"],
                        ["cowork", "Coworking"],
                        ["misc", "Sonstiges"],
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
                  </div>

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

                  <div className="flex items-center gap-2">
                    <Select
                      value={district || "__all__"}
                      onValueChange={(v) => setDistrict(v === "__all__" ? "" : v)}
                    >
                      <SelectTrigger className="h-8 flex-1 text-xs">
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
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={resetAllFilters}
                      className="h-8 px-2 text-xs text-muted-foreground"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                    </Button>
                  </div>

                  <div className="flex flex-wrap items-center gap-3 pt-0.5">
                    <label className="flex cursor-pointer items-center gap-1.5">
                      <Checkbox
                        checked={pricedOnly}
                        onCheckedChange={(v) => setPricedOnly(!!v)}
                      />
                      <span>nur mit Preis</span>
                    </label>
                    <label className="flex cursor-pointer items-center gap-1.5">
                      <Checkbox checked={favOnly} onCheckedChange={(v) => setFavOnly(!!v)} />
                      <span>nur Merkliste ★</span>
                    </label>
                    {currentCase !== "generic" && (
                      <label className="flex cursor-pointer items-center gap-1.5">
                        <Checkbox
                          checked={hideUnfit}
                          onCheckedChange={(v) => setHideUnfit(!!v)}
                        />
                        <span>„Ungeeignet“ ausblenden</span>
                      </label>
                    )}
                  </div>
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          </div>

          {/* Listing Cards */}
          <div
            id="list"
            className="min-h-0 flex-1 overflow-y-auto p-2.5 space-y-2"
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
                Lade Berliner Gewerbedaten…
              </div>
            ) : loadError ? (
              <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-xs text-destructive">
                Fehler beim Laden: {loadError}
              </div>
            ) : sorted.length === 0 ? (
              <div className="py-12 text-center text-xs text-muted-foreground space-y-2">
                <p>Keine Anzeigen passen zu den aktiven Filtern.</p>
                <Button size="sm" variant="outline" onClick={resetAllFilters}>
                  Filter zurücksetzen
                </Button>
              </div>
            ) : (
              sorted.slice(0, listLimit).map((l) => {
                const cafe = assessSummary?.listings[l.id]?.cafe;
                const displayScore =
                  currentCase === "cafe" && cafe ? cafe.score : l._score ?? l.foot_traffic;
                const verdictInfo = cafe ? VERDICT_META[cafe.verdict as CafeVerdict] : null;
                const st =
                  currentCase !== "generic"
                    ? assessSummary?.listings[l.id]?.status?.[currentCase]
                    : undefined;
                const isActive = l.id === activeId;
                const isFav = favs.has(l.id);

                return (
                  <div
                    key={l.id}
                    onClick={() => setActiveId(l.id)}
                    className={`card group flex cursor-pointer gap-2.5 rounded-xl border p-2.5 transition-all hover:bg-muted/50 ${
                      isActive
                        ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                        : "border-border/70 bg-card"
                    }`}
                  >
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
                        className="absolute bottom-1 left-1 flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold text-white shadow"
                        style={{ background: scoreTierColor(displayScore) }}
                        title={currentCase === "cafe" ? "Café-Score" : "Lage-Score"}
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

                      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                        <span className="text-muted-foreground">
                          {l.plz} {l.district}
                        </span>
                        {isNewListing(l) && <Badge variant="success">Neu</Badge>}
                        {l.listing_type && l.listing_type !== "rent" && (
                          <Badge variant="secondary">{TYPE_LABELS[l.listing_type]}</Badge>
                        )}
                        {verdictInfo && (
                          <Badge variant={verdictInfo.badgeVariant}>
                            {verdictInfo.shortLabel}
                          </Badge>
                        )}
                        {cafe?.eps_vs_district_pct != null && (
                          <Badge
                            variant={cafe.eps_vs_district_pct <= 0 ? "success" : "warning"}
                          >
                            {cafe.eps_vs_district_pct > 0 ? "+" : ""}
                            {fmt0(cafe.eps_vs_district_pct)}% vs. Bezirk
                          </Badge>
                        )}
                      </div>

                      {st && (
                        <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
                          <span
                            className="h-2 w-2 shrink-0 rounded-full"
                            style={{ background: STATUS_COLORS[st] || "#9ca3af" }}
                          />
                          <span className="truncate">{statusLabels[st] || st}</span>
                        </div>
                      )}
                    </div>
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
            favs={favs}
            hideUnfit={hideUnfit}
            isDark={isDark}
            heatMode={heatMode}
            onHeatModeChange={setHeatMode}
            onSelectListing={(id) => setActiveId(id)}
          />
        </main>

        {/* Slide-Over / Docked Inspector */}
        {activeListing && (
          <aside className="absolute inset-0 z-[500] bg-card md:static md:w-[390px] md:shrink-0 md:border-l xl:w-[430px]">
            <ListingInspector
              listing={activeListing}
              detail={detailsCache[activeListing.id]}
              assessMeta={assessSummary?._meta}
              currentUse={currentUse}
              benchmark={activeListing.district ? benchmarks[activeListing.district] : undefined}
              berlinBenchmark={benchmarks._berlin}
              nearbyMax={nearbyMax}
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

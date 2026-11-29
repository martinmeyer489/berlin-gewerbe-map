"use client";

import * as React from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster/dist/MarkerCluster.css";
import "leaflet.markercluster";
import "leaflet.heat";
import { ChevronDown, ChevronUp, Layers } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  buildHexBins,
  classColors,
  classOfValue,
  hexPolygonLatLngs,
  hexRadiusForZoom,
  quantileBreaks,
} from "@/lib/hexbin";
import {
  areaText,
  epsText,
  fmt0,
  fmt1,
  median,
  monthlyRentOf,
  priceText,
  scoreTierColor,
  STATUS_COLORS,
} from "@/lib/format";
import type { AssessSummary, BusinessUse, HeatMode, Listing } from "@/lib/types";

const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
const LAYER_DEFS: Record<string, { label: string; color: string; r: number; lines?: boolean }> = {
  transit: { label: "ÖPNV-Haltestellen", color: "#2563eb", r: 3 },
  gastro: { label: "Cafés & Gastro", color: "#b45309", r: 2.5 },
  retail: { label: "Einzelhandel", color: "#0d9488", r: 2.5 },
  fitness: { label: "Fitness & Sport", color: "#7c3aed", r: 4 },
  education: { label: "Schulen & Unis", color: "#16a34a", r: 4 },
  culture: { label: "Kultur & Freizeit", color: "#db2777", r: 4 },
  pedestrian: { label: "Fußgängerzonen", color: "#ea580c", r: 3, lines: true },
};

const HEAT_MODES: Record<HeatMode, { label: string; title: string; cap: string; min?: number }> = {
  off: { label: "Pins", title: "Einzel-Standorte", cap: "" },
  kieze: {
    label: "542 Kieze",
    title: "Kiez-Chancen-Score (0–100)",
    cap: "Offizielle Berliner Kieze bewertet nach Kaufkraft, Dichte, Stil & Lücke. Klick filtert Kiez.",
  },
  eps: {
    label: "€/m²",
    title: "Median Miete in €/m² pro Wabe",
    cap: "Nur Mietangebote mit Fläche · ≥ 2 Anzeigen.",
    min: 2,
  },
  count: {
    label: "Dichte",
    title: "Anzahl Anzeigen pro Wabe",
    cap: "Alle gefilterten Anzeigen.",
    min: 1,
  },
  score: {
    label: "Match",
    title: "Median Gründer-Match pro Wabe",
    cap: "4-Säulen-Standort-Score der gewählten Nutzung.",
    min: 1,
  },
  soft: {
    label: "Weich",
    title: "Angebotsdichte (weich)",
    cap: "Kernel-Dichte: hell = wenig, dunkel = viel.",
  },
};

interface MapViewProps {
  listings: Listing[];
  filtered: Listing[];
  assessSummary: AssessSummary | null;
  currentUse: BusinessUse;
  activeId: string | null;
  selectedKiezId: string;
  favs: Set<string>;
  hideUnfit: boolean;
  isDark: boolean;
  heatMode: HeatMode;
  onHeatModeChange: (m: HeatMode) => void;
  onSelectListing: (id: string) => void;
  onSelectKiez: (plrId: string, name: string) => void;
}

export function MapView({
  listings,
  filtered,
  assessSummary,
  currentUse,
  activeId,
  selectedKiezId,
  favs,
  hideUnfit,
  isDark,
  heatMode,
  onHeatModeChange,
  onSelectListing,
  onSelectKiez,
}: MapViewProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const mapRef = React.useRef<L.Map | null>(null);
  const clusterRef = React.useRef<L.MarkerClusterGroup | null>(null);
  const markersRef = React.useRef<Map<string, L.Marker>>(new Map());
  const hexLayerRef = React.useRef<L.FeatureGroup | null>(null);
  const kiezLayerRef = React.useRef<L.FeatureGroup | null>(null);
  const kiezGeoRef = React.useRef<GeoJSON.FeatureCollection | null>(null);
  const hexRendererRef = React.useRef<L.Canvas | null>(null);
  const heatSoftRef = React.useRef<L.Layer | null>(null);
  const basemapsRef = React.useRef<Record<string, L.Layer> | null>(null);
  const currentBaseRef = React.useRef<L.Layer | null>(null);
  const manualBasemapRef = React.useRef<string | null>(null);
  const overlaysRef = React.useRef<Record<string, L.LayerGroup>>({});

  const [showPins, setShowPins] = React.useState(false);
  const [heatOpen, setHeatOpen] = React.useState(true);
  const [legendOpen, setLegendOpen] = React.useState(false);
  const [hexLegend, setHexLegend] = React.useState<{ breaks: number[]; vals: number[] }>({
    breaks: [],
    vals: [],
  });

  const onSelectRef = React.useRef(onSelectListing);
  onSelectRef.current = onSelectListing;
  const onSelectKiezRef = React.useRef(onSelectKiez);
  onSelectKiezRef.current = onSelectKiez;

  const useId = currentUse.id === "generic" ? "cafe" : currentUse.id;

  // Initialize Leaflet map once
  React.useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, { zoomControl: false, preferCanvas: false }).setView(
      [52.52, 13.405],
      11
    );
    L.control.zoom({ position: "topright" }).addTo(map);

    const esri = (path: string, opts: L.TileLayerOptions = {}) =>
      L.tileLayer(`${ESRI}${path}/MapServer/tile/{z}/{y}/{x}`, {
        maxNativeZoom: 16,
        maxZoom: 20,
        attribution: "Tiles &copy; Esri — Esri, HERE, Garmin, &copy; OSM contributors",
        ...opts,
      });

    const basemaps: Record<string, L.Layer> = {
      "Karte (hell)": L.layerGroup([
        esri("Canvas/World_Light_Gray_Base"),
        esri("Canvas/World_Light_Gray_Reference"),
      ]),
      "Karte (dunkel)": L.layerGroup([
        esri("Canvas/World_Dark_Gray_Base"),
        esri("Canvas/World_Dark_Gray_Reference"),
      ]),
      OpenStreetMap: L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 19,
      }),
      Satellit: esri("World_Imagery", {
        maxNativeZoom: 18,
        attribution: "Tiles &copy; Esri — Esri, Maxar, Earthstar Geographics",
      }),
    };
    basemapsRef.current = basemaps;

    const initialBase = basemaps[isDark ? "Karte (dunkel)" : "Karte (hell)"];
    initialBase.addTo(map);
    currentBaseRef.current = initialBase;

    map.on("baselayerchange", (e: L.LayersControlEvent) => {
      manualBasemapRef.current = e.name;
      currentBaseRef.current = e.layer;
    });

    const poiPane = map.createPane("poi");
    poiPane.style.zIndex = "380";
    const hexPane = map.createPane("hex");
    hexPane.style.zIndex = "370";

    const gatePoi = () => {
      poiPane.style.display = map.getZoom() >= 14 ? "" : "none";
    };
    map.on("zoomend", gatePoi);
    gatePoi();

    const canvasRenderer = L.canvas({ padding: 0.3, pane: "poi" });
    const poiSvg = L.svg({ pane: "poi" });
    const loadedLayers: Record<string, Promise<L.GeoJSON | null>> = {};

    const loadLayer = async (key: string): Promise<L.GeoJSON | null> => {
      const def = LAYER_DEFS[key];
      const res = await fetch(`/data/layers/${key}.geojson`);
      if (!res.ok) return null;
      const gj = await res.json();
      return L.geoJSON(
        gj,
        def.lines
          ? {
              pane: "poi",
              style: { color: def.color, weight: 4, opacity: 0.75, renderer: poiSvg } as L.PathOptions,
            }
          : {
              pointToLayer: (f, ll) =>
                L.circleMarker(ll, {
                  radius: def.r,
                  color: def.color,
                  weight: 1,
                  fillColor: def.color,
                  fillOpacity: 0.55,
                  renderer: canvasRenderer,
                }).bindTooltip(String(f.properties?.name || f.properties?.cls || "")),
            }
      );
    };

    const overlayEntries: Record<string, L.LayerGroup> = {};
    for (const [key, def] of Object.entries(LAYER_DEFS)) {
      const g = L.layerGroup();
      overlaysRef.current[key] = g;
      overlayEntries[`${def.label} (ab Zoom 14)`] = g;
      const origOnAdd = g.onAdd.bind(g);
      g.onAdd = (m: L.Map) => {
        origOnAdd(m);
        if (g.getLayers().length) return g;
        loadedLayers[key] ??= loadLayer(key).catch(() => null);
        loadedLayers[key].then((real) => {
          if (real && !g.getLayers().length) real.eachLayer((l) => g.addLayer(l));
        });
        return g;
      };
    }

    L.control.layers(basemaps, overlayEntries, { collapsed: true, position: "topright" }).addTo(map);

    const cluster = L.markerClusterGroup({
      showCoverageOnHover: false,
      maxClusterRadius: 48,
      spiderfyOnMaxZoom: true,
      chunkedLoading: true,
      iconCreateFunction: (cl) => {
        const kids = cl.getAllChildMarkers();
        const med = median(kids.map((m) => (m.options as { score?: number }).score));
        const n = kids.length;
        const size = n < 10 ? 38 : n < 50 ? 46 : n < 200 ? 56 : 66;
        const c = scoreTierColor(med == null ? null : Math.round(med));
        return L.divIcon({
          className: "",
          html: `<div class="cluster-bubble" style="width:${size}px;height:${size}px;background:${c}"><div>${n}<small>Ø ${
            med == null ? "–" : Math.round(med)
          }</small></div></div>`,
          iconSize: [size, size],
        });
      },
    });
    cluster.addTo(map);
    clusterRef.current = cluster;

    hexLayerRef.current = L.featureGroup().addTo(map);
    kiezLayerRef.current = L.featureGroup().addTo(map);
    hexRendererRef.current = L.canvas({ pane: "hex", padding: 0.2 });

    const heatFn = (L as unknown as { heatLayer?: (pts: unknown[], opts: unknown) => L.Layer }).heatLayer;
    if (heatFn) {
      heatSoftRef.current = heatFn([], {
        radius: 26,
        blur: 20,
        maxZoom: 14,
        minOpacity: 0.3,
        gradient: { 0.2: "#b7d3f6", 0.45: "#5598e7", 0.7: "#2a78d6", 1: "#104281" },
      });
    }

    mapRef.current = map;
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setHeatOpen(false);
    }

    return () => {
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  React.useEffect(() => {
    const map = mapRef.current;
    const basemaps = basemapsRef.current;
    if (!map || !basemaps || manualBasemapRef.current) return;
    const target = basemaps[isDark ? "Karte (dunkel)" : "Karte (hell)"];
    if (currentBaseRef.current === target) return;
    if (currentBaseRef.current) map.removeLayer(currentBaseRef.current);
    target.addTo(map);
    currentBaseRef.current = target;
  }, [isDark]);

  React.useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    for (const [key, g] of Object.entries(overlaysRef.current)) {
      const want = currentUse.layers.includes(key);
      const has = map.hasLayer(g);
      if (want && !has) map.addLayer(g);
      if (!want && has) map.removeLayer(g);
    }
  }, [currentUse]);

  const initialFitDoneRef = React.useRef(false);
  const scoreOfListing = React.useCallback(
    (l: Listing) => {
      const fitTuple = assessSummary?.listings[l.id]?.fit?.[useId];
      if (fitTuple) return fitTuple[0];
      return l._score ?? l.foot_traffic;
    },
    [assessSummary, useId]
  );

  const buildIcon = React.useCallback(
    (l: Listing) => {
      const s = scoreOfListing(l);
      const st =
        currentUse.id !== "generic"
          ? assessSummary?.listings[l.id]?.status?.[currentUse.id]
          : undefined;
      const unfit = hideUnfit && st === "likely_unsuitable";
      const ringStyle = st ? `border-color:${STATUS_COLORS[st] || "#fff"}` : "";
      const cls = [
        "score-marker",
        unfit ? "unfit" : "",
        favs.has(l.id) ? "isfav" : "",
        st ? "ring-status" : "",
        activeId === l.id ? "selected" : "",
      ]
        .filter(Boolean)
        .join(" ");
      return L.divIcon({
        className: "",
        html: `<div class="${cls}" style="background:${scoreTierColor(s)};${ringStyle}"><span>${
          s ?? "?"
        }</span></div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 30],
        popupAnchor: [0, -28],
      });
    },
    [assessSummary, currentUse.id, favs, hideUnfit, activeId, scoreOfListing]
  );

  React.useEffect(() => {
    const map = mapRef.current;
    const cluster = clusterRef.current;
    if (!map || !cluster || !listings.length) return;

    if (markersRef.current.size === 0) {
      for (const l of listings) {
        if (l.lat == null || l.lon == null) continue;
        const m = L.marker([l.lat, l.lon], {
          icon: buildIcon(l),
          // @ts-expect-error custom marker option for cluster median
          score: scoreOfListing(l),
        });
        const popHtml = `<div style="padding:10px 12px;font-size:12px">
          <div style="font-weight:700;line-height:1.3;margin-bottom:4px">${l.title
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")}</div>
          <div style="color:#64748b;font-size:11px;margin-bottom:6px">${l.plz || ""} ${
            l.district || ""
          }</div>
          <div style="display:flex;gap:8px;font-weight:700">
            <span style="color:#059669">${priceText(l)}</span>
            <span>${areaText(l)}</span>
            <span>${epsText(l)}</span>
          </div>
        </div>`;
        m.bindPopup(popHtml, { keepInView: true, maxWidth: 290, autoPanPadding: [24, 24] });
        m.on("click", () => onSelectRef.current(l.id));
        markersRef.current.set(l.id, m);
      }

      if (!initialFitDoneRef.current && !activeId) {
        initialFitDoneRef.current = true;
        const pts = [...markersRef.current.values()].map((m) => m.getLatLng());
        if (pts.length) {
          const qs = (xs: number[], f: number) => {
            const a = xs.slice().sort((x, y) => x - y);
            return a[Math.floor(f * (a.length - 1))];
          };
          const lats = pts.map((p) => p.lat);
          const lons = pts.map((p) => p.lng);
          map.fitBounds(
            [
              [qs(lats, 0.02), qs(lons, 0.02)],
              [qs(lats, 0.98), qs(lons, 0.98)],
            ],
            { padding: [24, 24] }
          );
        }
      }
    } else {
      for (const l of listings) {
        const m = markersRef.current.get(l.id);
        if (!m) continue;
        (m.options as { score?: number }).score = scoreOfListing(l) ?? undefined;
        m.setIcon(buildIcon(l));
      }
      cluster.refreshClusters?.();
    }
  }, [listings, buildIcon, scoreOfListing, activeId]);

  React.useEffect(() => {
    const cluster = clusterRef.current;
    if (!cluster) return;
    cluster.clearLayers();
    const ms = filtered.map((l) => markersRef.current.get(l.id)).filter(Boolean) as L.Marker[];
    if (ms.length) cluster.addLayers(ms);
  }, [filtered]);

  React.useEffect(() => {
    const map = mapRef.current;
    const cluster = clusterRef.current;
    if (!map || !cluster) return;
    const want = heatMode === "off" || showPins;
    if (want && !map.hasLayer(cluster)) map.addLayer(cluster);
    if (!want && map.hasLayer(cluster)) map.removeLayer(cluster);
  }, [heatMode, showPins]);

  React.useEffect(() => {
    const map = mapRef.current;
    const cluster = clusterRef.current;
    if (!map || !cluster || !activeId) return;
    const m = markersRef.current.get(activeId);
    if (!m) return;
    if (heatMode !== "off" && !showPins) setShowPins(true);
    if (cluster.hasLayer(m)) {
      cluster.zoomToShowLayer(m, () => m.openPopup());
    } else {
      map.setView(m.getLatLng(), Math.max(map.getZoom(), 15));
      m.openPopup();
    }
  }, [activeId, heatMode, showPins]);

  // Render 542-Kiez Explorer polygons when heatMode === "kieze"
  React.useEffect(() => {
    const map = mapRef.current;
    const kiezLayer = kiezLayerRef.current;
    const hexRenderer = hexRendererRef.current;
    if (!map || !kiezLayer || !hexRenderer) return;

    kiezLayer.clearLayers();
    if (heatMode !== "kieze") return;

    const renderKieze = (gj: GeoJSON.FeatureCollection) => {
      const vals: number[] = [];
      for (const f of gj.features) {
        const opp = (f.properties as { opp?: Record<string, number> })?.opp;
        const sc = opp?.[useId] ?? opp?.cafe;
        if (sc != null) vals.push(sc);
      }
      const breaks = quantileBreaks(vals.length ? vals : [40, 55, 68, 80]);
      setHexLegend({ breaks, vals });
      const colors = classColors(breaks.length + 1, isDark);
      const border = isDark ? "#1f2937" : "#ffffff";

      const layer = L.geoJSON(gj, {
        pane: "hex",
        style: (feat) => {
          const props = (feat?.properties || {}) as {
            plr_id?: string;
            opp?: Record<string, number>;
          };
          const sc = props.opp?.[useId] ?? props.opp?.cafe ?? 50;
          const isSel = props.plr_id === selectedKiezId;
          return {
            renderer: hexRenderer,
            color: isSel ? "#f59e0b" : border,
            weight: isSel ? 3 : 1,
            opacity: 0.85,
            fillColor: colors[classOfValue(sc, breaks)],
            fillOpacity: isSel ? 0.78 : 0.56,
          } as L.PathOptions;
        },
        onEachFeature: (feat, lyr) => {
          const p = feat.properties as {
            plr_id: string;
            name: string;
            district: string;
            vibe_label: string;
            pp: string;
            dens: number;
            ads: number;
            opp?: Record<string, number>;
          };
          const sc = p.opp?.[useId] ?? p.opp?.cafe ?? 50;
          lyr.bindTooltip(
            `<div class="text-xs leading-relaxed">
              <b>${p.name}</b> <span style="opacity:0.7">(${p.district})</span><br/>
              <span>${p.vibe_label}</span><br/>
              Chancen-Score: <b>${sc}/100</b> · Kaufkraft: <b>${p.pp}</b><br/>
              ${fmt0(p.dens)} Einw./km² · ${p.ads} aktive Anzeigen<br/>
              <span style="opacity:0.7">Klick: Angebote in diesem Kiez filtern</span>
            </div>`,
            { sticky: true, className: "hex-tt", direction: "top", offset: [0, -8] }
          );
          lyr.on("click", () => {
            onSelectKiezRef.current(p.plr_id, p.name);
            if ("getBounds" in lyr && typeof lyr.getBounds === "function") {
              map.fitBounds((lyr as L.Polygon).getBounds(), { maxZoom: 14 });
            }
          });
        },
      });
      kiezLayer.addLayer(layer);
    };

    if (kiezGeoRef.current) {
      renderKieze(kiezGeoRef.current);
    } else {
      fetch("/data/layers/kieze.geojson")
        .then((r) => (r.ok ? r.json() : null))
        .then((gj) => {
          if (gj) {
            kiezGeoRef.current = gj;
            renderKieze(gj);
          }
        })
        .catch(() => {});
    }
  }, [heatMode, useId, isDark, selectedKiezId]);

  // Rebuild hexbins / soft heatmap
  const updateHeat = React.useCallback(() => {
    const map = mapRef.current;
    const hexLayer = hexLayerRef.current;
    const hexRenderer = hexRendererRef.current;
    if (!map || !hexLayer || !hexRenderer) return;

    hexLayer.clearLayers();
    const heatSoft = heatSoftRef.current as
      | (L.Layer & { setLatLngs: (pts: Array<[number, number, number]>) => void })
      | null;

    if (heatSoft) {
      if (heatMode === "soft") {
        heatSoft.setLatLngs(
          filtered
            .filter((l) => l.lat != null && l.lon != null)
            .map((l) => [l.lat as number, l.lon as number, 0.6])
        );
        if (!map.hasLayer(heatSoft)) heatSoft.addTo(map);
      } else if (map.hasLayer(heatSoft)) {
        map.removeLayer(heatSoft);
      }
    }

    if (heatMode === "kieze") return;

    const modeCfg = HEAT_MODES[heatMode];
    if (!modeCfg.min) {
      setHexLegend({ breaks: [], vals: [] });
      return;
    }

    const radius = hexRadiusForZoom(map.getZoom());
    const rawBins = buildHexBins(L, filtered, radius);

    const pickVal = (l: Listing): number | null => {
      if (heatMode === "eps") return l.eur_per_sqm;
      if (heatMode === "score") return scoreOfListing(l);
      return null;
    };

    const bins = rawBins
      .map((b) => {
        let value: number | null = null;
        let n = b.items.length;
        if (heatMode === "count") {
          value = b.items.length;
        } else {
          const picked = b.items.map(pickVal).filter((x): x is number => x != null);
          n = picked.length;
          value = median(picked);
        }
        return { ...b, value, n };
      })
      .filter((b) => b.value != null && b.n >= (modeCfg.min ?? 1));

    const vals = bins.map((b) => b.value as number);
    if (!vals.length) {
      setHexLegend({ breaks: [], vals: [] });
      return;
    }

    const breaks = quantileBreaks(vals);
    setHexLegend({ breaks, vals });
    const colors = classColors(breaks.length + 1, isDark);
    const gap = isDark ? "#111827" : "#ffffff";

    for (const b of bins) {
      const poly = L.polygon(hexPolygonLatLngs(L, b.q, b.r, radius), {
        renderer: hexRenderer,
        pane: "hex",
        color: gap,
        weight: 1.5,
        opacity: 0.9,
        fillColor: colors[classOfValue(b.value as number, breaks)],
        fillOpacity: 0.62,
      });

      const rent = median(b.items.map(monthlyRentOf));
      const eps = median(b.items.map((l) => l.eur_per_sqm));
      const sc = median(b.items.map(scoreOfListing));
      const formattedVal = heatMode === "eps" ? `${fmt1(b.value)} €` : fmt0(b.value);

      poly.bindTooltip(
        `<div class="text-xs leading-relaxed">
          <b>${formattedVal}</b> · ${modeCfg.title}<br/>
          ${b.items.length} Anzeige${b.items.length === 1 ? "" : "n"}${
            rent != null ? ` · Miete (Med.) ${fmt0(rent)} €` : ""
          }<br/>
          ${eps != null ? `€/m² (Med.) ${fmt1(eps)} € · ` : ""}Match (Med.) ${fmt0(sc)}<br/>
          <span style="opacity:0.7">Klick: hineinzoomen</span>
        </div>`,
        { sticky: true, className: "hex-tt", direction: "top", offset: [0, -8] }
      );
      poly.on("mouseover", () => poly.setStyle({ weight: 3, color: isDark ? "#e5e7eb" : "#0f172a" }));
      poly.on("mouseout", () => poly.setStyle({ weight: 1.5, color: gap }));
      poly.on("click", () => map.fitBounds(poly.getBounds(), { maxZoom: map.getZoom() + 2 }));
      hexLayer.addLayer(poly);
    }
  }, [filtered, heatMode, isDark, scoreOfListing]);

  React.useEffect(() => {
    updateHeat();
  }, [updateHeat]);

  React.useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const onZoom = () => {
      if (HEAT_MODES[heatMode].min) updateHeat();
    };
    map.on("zoomend", onZoom);
    return () => {
      map.off("zoomend", onZoom);
    };
  }, [heatMode, updateHeat]);

  const cols = classColors(hexLegend.breaks.length + 1, isDark);
  const ticks = React.useMemo(() => {
    const { breaks, vals } = hexLegend;
    if (!vals.length) return [];
    const hi = Math.max(...vals);
    const n = breaks.length + 1;
    if (n === 1) return [fmt0(hi)];
    return cols.map((_, i) =>
      i === 0
        ? `≤${fmt0(breaks[0])}`
        : i === n - 1
          ? `>${fmt0(breaks[n - 2])}`
          : `${fmt0(breaks[i - 1])}–${fmt0(breaks[i])}`
    );
  }, [hexLegend, cols]);

  return (
    <div className="relative h-full w-full">
      <div ref={containerRef} id="map" className="h-full w-full" />

      {/* Floating Map Mode Control (Top-Left) */}
      <div className="pointer-events-auto absolute left-3 top-3 z-[450] w-[286px] rounded-xl border bg-card/95 p-2.5 text-card-foreground shadow-lg backdrop-blur-md">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setHeatOpen((v) => !v)}
            className="flex items-center gap-1.5 text-xs font-bold"
          >
            <Layers className="h-3.5 w-3.5 text-primary" />
            <span>Karten-Ansicht</span>
            {heatOpen ? (
              <ChevronUp className="h-3.5 w-3.5 text-muted-foreground" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
            )}
          </button>
          <label className="flex cursor-pointer items-center gap-1.5 text-[11px] font-medium text-muted-foreground">
            <Checkbox
              id="heat-pins"
              checked={heatMode === "off" || showPins}
              disabled={heatMode === "off"}
              onCheckedChange={(v) => setShowPins(!!v)}
            />
            <span>Pins</span>
          </label>
        </div>

        {heatOpen && (
          <div className="mt-2 space-y-2">
            <div className="grid grid-cols-6 gap-0.5 rounded-lg bg-muted p-0.5">
              {(Object.keys(HEAT_MODES) as HeatMode[]).map((m) => {
                const on = heatMode === m;
                return (
                  <button
                    key={m}
                    type="button"
                    data-heat={m}
                    aria-pressed={on}
                    onClick={() => onHeatModeChange(m)}
                    className={`rounded-md py-1 text-[10px] font-semibold transition-all ${
                      on
                        ? "bg-card text-foreground shadow-sm"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {HEAT_MODES[m].label}
                  </button>
                );
              })}
            </div>

            {heatMode !== "off" && (
              <div id="hlegend" className="space-y-1">
                {heatMode === "soft" ? (
                  <>
                    <div
                      className="h-2.5 w-full rounded"
                      style={{
                        background: "linear-gradient(90deg,#b7d3f6,#5598e7,#2a78d6,#104281)",
                      }}
                    />
                    <div className="flex justify-between text-[10px] text-muted-foreground">
                      <span>wenige</span>
                      <span>viele</span>
                    </div>
                  </>
                ) : hexLegend.vals.length > 0 ? (
                  <>
                    <div
                      className="grid gap-0.5"
                      style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(0, 1fr))` }}
                    >
                      {cols.map((c, i) => (
                        <i key={i} className="block h-2.5 rounded-sm" style={{ background: c }} />
                      ))}
                    </div>
                    <div
                      className="grid gap-0.5 text-center text-[10px] text-muted-foreground"
                      style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(0, 1fr))` }}
                    >
                      {ticks.map((t, i) => (
                        <span key={i} className="truncate">
                          {t}
                        </span>
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="text-[10px] text-muted-foreground">
                    Lade Daten für diese Ansicht…
                  </div>
                )}
                <p className="text-[10px] leading-snug text-muted-foreground">
                  {HEAT_MODES[heatMode].title}. {HEAT_MODES[heatMode].cap}
                </p>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Floating Legend (Bottom-Right) */}
      <div className="pointer-events-auto absolute bottom-3 right-3 z-[450] max-w-[230px] rounded-xl border bg-card/95 p-2.5 text-[11px] text-card-foreground shadow-lg backdrop-blur-md">
        <button
          type="button"
          onClick={() => setLegendOpen((v) => !v)}
          className="flex w-full items-center justify-between gap-2 font-bold"
        >
          <span>Legende</span>
          <Badge variant="secondary" className="px-1.5 py-0 text-[9px]">
            {legendOpen ? "ausblenden" : "anzeigen"}
          </Badge>
        </button>
        {legendOpen && (
          <div className="mt-2 space-y-1.5 leading-relaxed">
            <div className="font-semibold">Gründer-Match (0–100)</div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" /> ≥70 Top-Match
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> 45–69 solide
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-600" /> &lt;45 Hürden
            </div>
            <div className="pt-1 font-semibold">Planungs-Ring</div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-[#16a34a]" /> kompatibel
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-[#d9a400]" /> Prüfung nötig
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-[#ea580c]" /> ggf. Umnutzung
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-[#dc2626]" /> ungeeignet
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

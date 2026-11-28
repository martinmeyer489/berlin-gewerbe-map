import type L from "leaflet";
import type { Listing } from "./types";

const SQ3 = Math.sqrt(3);

export interface HexBin {
  q: number;
  r: number;
  items: Listing[];
  value: number | null;
  n: number;
}

export const hexRadiusForZoom = (z: number): number =>
  1.64 * (z <= 10 ? 1500 : z <= 11 ? 1000 : z <= 12 ? 600 : z <= 13 ? 380 : z <= 14 ? 240 : 150);

export function buildHexBins(
  leaflet: typeof L,
  items: Listing[],
  radius: number
): Array<{ q: number; r: number; items: Listing[] }> {
  const bins = new Map<string, { q: number; r: number; items: Listing[] }>();
  for (const item of items) {
    if (item.lat == null || item.lon == null) continue;
    const p = leaflet.CRS.EPSG3857.project(leaflet.latLng(item.lat, item.lon));
    const qf = ((SQ3 / 3) * p.x - p.y / 3) / radius;
    const rf = ((2 / 3) * p.y) / radius;
    const sf = -qf - rf;

    let q = Math.round(qf);
    let r = Math.round(rf);
    const s = Math.round(sf);
    const dq = Math.abs(q - qf);
    const dr = Math.abs(r - rf);
    const ds = Math.abs(s - sf);
    if (dq > dr && dq > ds) q = -r - s;
    else if (dr > ds) r = -q - s;

    const k = `${q},${r}`;
    let bin = bins.get(k);
    if (!bin) {
      bin = { q, r, items: [] };
      bins.set(k, bin);
    }
    bin.items.push(item);
  }
  return [...bins.values()];
}

export function hexPolygonLatLngs(
  leaflet: typeof L,
  q: number,
  r: number,
  radius: number
): L.LatLng[] {
  const cx = radius * SQ3 * (q + r / 2);
  const cy = radius * 1.5 * r;
  const pts: L.LatLng[] = [];
  for (let i = 0; i < 6; i++) {
    const a = (Math.PI / 180) * (60 * i - 30);
    pts.push(
      leaflet.CRS.EPSG3857.unproject(
        leaflet.point(cx + radius * Math.cos(a), cy + radius * Math.sin(a))
      )
    );
  }
  return pts;
}

export function quantileBreaks(vals: number[]): number[] {
  const sorted = [...vals].sort((a, b) => a - b);
  const br: number[] = [];
  for (let i = 1; i < 5; i++) {
    br.push(sorted[Math.min(sorted.length - 1, Math.floor((sorted.length * i) / 5))]);
  }
  return [...new Set(br)].filter((v) => v < sorted[sorted.length - 1]);
}

export function classOfValue(v: number, breaks: number[]): number {
  let c = 0;
  while (c < breaks.length && v > breaks[c]) c++;
  return c;
}

export const RAMP_LIGHT = ["#b7d3f6", "#86b6ef", "#5598e7", "#2a78d6", "#1c5cab"];
export const RAMP_DARK = ["#104281", "#1c5cab", "#2a78d6", "#5598e7", "#86b6ef"];

export function classColors(n: number, dark: boolean): string[] {
  const r = dark ? RAMP_DARK : RAMP_LIGHT;
  if (n <= 1) return [r[2]];
  return Array.from({ length: n }, (_, i) => r[Math.round((i * 4) / (n - 1))]);
}

"use client";

import * as React from "react";
import { fmt1 } from "@/lib/format";
import { dateDe, type TrendWeek } from "@/lib/insights";

const shortDate = (iso: string) => dateDe(iso).slice(0, 6);

function Tip({ x, children }: { x: number; children: React.ReactNode }) {
  // stays inside the plot at both ends
  return (
    <div
      className="pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap rounded-md border bg-popover px-2 py-1 text-[11px] leading-snug text-popover-foreground shadow-md"
      style={{ left: `${x}%`, transform: `translateX(-${x}%)` }}
    >
      {children}
    </div>
  );
}

/** One dot per comparable offer, the usual range (middle half), the median and this offer. */
export function RangeDots({
  values,
  p25,
  p75,
  median,
  own,
}: {
  values: Array<[number, 0 | 1]>;
  p25: number;
  p75: number;
  median: number;
  own: number | null;
}) {
  const [hover, setHover] = React.useState<number | null>(null);
  const all = [...values.map((v) => v[0]), ...(own != null ? [own] : [])];
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const pad = (hi - lo || 1) * 0.06;
  const x = (v: number) => (100 * (v - lo + pad)) / (hi - lo + 2 * pad);
  const hasEarlier = values.some((v) => !v[1]);
  const hasCurrent = values.some((v) => v[1]);

  const onMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = (100 * (e.clientX - r.left)) / r.width;
    let best = 0;
    values.forEach((v, i) => {
      if (Math.abs(x(v[0]) - px) < Math.abs(x(values[best][0]) - px)) best = i;
    });
    setHover(best);
  };

  return (
    <div className="space-y-1">
      <div
        className="relative mt-4 h-12 touch-pan-y"
        role="img"
        aria-label={`Vergleichsangebote von ${fmt1(values[0][0])} bis ${fmt1(
          values[values.length - 1][0]
        )} €/m², Median ${fmt1(median)} €/m²${own != null ? `, diese Fläche ${fmt1(own)} €/m²` : ""}`}
        onPointerMove={onMove}
        onPointerDown={onMove}
        onPointerLeave={() => setHover(null)}
      >
        <div
          className="absolute inset-y-0 rounded"
          style={{ left: `${x(p25)}%`, width: `${x(p75) - x(p25)}%`, background: "var(--chart-1)", opacity: 0.14 }}
        />
        <div className="absolute inset-x-0 bottom-0 h-px" style={{ background: "var(--chart-axis)" }} />
        <div
          className="absolute inset-y-0 border-l-[1.5px] border-dashed border-muted-foreground"
          style={{ left: `${x(median)}%` }}
        />
        {values.map(([v, current], i) => (
          <span
            key={i}
            className="absolute h-2.5 w-2.5 -translate-x-1/2 rounded-full ring-2 ring-card"
            style={{
              left: `${x(v)}%`,
              top: 8 + (i % 3) * 11,
              background: current ? "var(--chart-1)" : "hsl(var(--card))",
              border: "2px solid var(--chart-1)",
              transform: `translateX(-50%) scale(${hover === i ? 1.35 : 1})`,
            }}
          />
        ))}
        {own != null && (
          <div className="absolute -top-4 bottom-0 w-0.5 bg-foreground" style={{ left: `${x(own)}%` }}>
            <span
              className="absolute top-0 whitespace-nowrap px-1 text-[10px] font-bold leading-none"
              style={x(own) > 60 ? { right: "100%" } : { left: "100%" }}
            >
              Diese Fläche
            </span>
          </div>
        )}
        {hover != null && (
          <Tip x={x(values[hover][0])}>
            <b>{fmt1(values[hover][0])} €/m²</b>{" "}
            <span className="text-muted-foreground">{values[hover][1] ? "aktuell online" : "früheres Angebot"}</span>
          </Tip>
        )}
      </div>
      <div className="flex justify-between text-[10px] tabular-nums text-muted-foreground">
        <span>{fmt1(lo)} €/m²</span>
        <span>{fmt1(hi)} €/m²</span>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-muted-foreground">
        {hasCurrent && (
          <span className="flex items-center gap-1">
            <span className="h-2 w-2 rounded-full" style={{ background: "var(--chart-1)" }} /> aktuell
          </span>
        )}
        {hasEarlier && (
          <span className="flex items-center gap-1">
            <span className="h-2 w-2 rounded-full" style={{ border: "2px solid var(--chart-1)" }} /> früher
          </span>
        )}
        <span className="flex items-center gap-1">
          <span className="h-2 w-3 rounded-sm" style={{ background: "var(--chart-1)", opacity: 0.25 }} /> mittlere
          Hälfte
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2.5 border-l-[1.5px] border-dashed border-muted-foreground" /> Median
        </span>
      </div>
    </div>
  );
}

/** Line over time. `step`: the value holds until the next point (prices). */
export function TimeLine({
  points,
  format,
  label,
  step = false,
  end,
}: {
  points: Array<{ on: string; v: number; note?: string }>;
  format: (v: number) => string;
  label: string;
  step?: boolean;
  end?: string;
}) {
  const [hover, setHover] = React.useState<number | null>(null);
  const t = (iso: string) => Date.parse(iso);
  const t0 = t(points[0].on);
  const t1 = Math.max(t(end || points[points.length - 1].on), t0 + 1);
  const vs = points.map((p) => p.v);
  const lo = Math.min(...vs);
  const hi = Math.max(...vs);
  const span = hi - lo || Math.max(hi * 0.1, 1);
  const x = (iso: string) => 2 + (96 * (t(iso) - t0)) / (t1 - t0);
  const y = (v: number) => 12 + (76 * (hi - v)) / span;
  let d = `M${x(points[0].on)},${y(points[0].v)}`;
  points.slice(1).forEach((p) => {
    d += step ? `H${x(p.on)}V${y(p.v)}` : `L${x(p.on)},${y(p.v)}`;
  });
  if (step && end) d += `H${x(end)}`;

  const onMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = (100 * (e.clientX - r.left)) / r.width;
    let best = 0;
    points.forEach((p, i) => {
      if (Math.abs(x(p.on) - px) < Math.abs(x(points[best].on) - px)) best = i;
    });
    setHover(best);
  };

  return (
    <div>
      <div className="flex justify-between text-[10px] tabular-nums text-muted-foreground">
        <span>{format(hi)}</span>
      </div>
      <div
        className="relative h-20 touch-pan-y border-b border-t"
        style={{ borderColor: "var(--chart-grid)" }}
        role="img"
        aria-label={`${label}: ${points.map((p) => `${dateDe(p.on)} ${format(p.v)}`).join(", ")}`}
        onPointerMove={onMove}
        onPointerDown={onMove}
        onPointerLeave={() => setHover(null)}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
          <path
            d={d}
            fill="none"
            stroke="var(--chart-1)"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        {hover != null && (
          <div
            className="absolute inset-y-0 w-px"
            style={{ left: `${x(points[hover].on)}%`, background: "var(--chart-axis)" }}
          />
        )}
        {points.map((p, i) => (
          <span
            key={p.on + i}
            className="absolute h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-card"
            style={{ left: `${x(p.on)}%`, top: `${y(p.v)}%`, background: "var(--chart-1)" }}
          />
        ))}
        {hover != null && (
          <Tip x={x(points[hover].on)}>
            <b>{format(points[hover].v)}</b>{" "}
            <span className="text-muted-foreground">
              {points[hover].note || dateDe(points[hover].on)}
            </span>
          </Tip>
        )}
      </div>
      <div className="flex justify-between text-[10px] tabular-nums text-muted-foreground">
        <span>{shortDate(points[0].on)}</span>
        <span>{format(lo)} (tiefster Wert)</span>
        <span>{shortDate(end || points[points.length - 1].on)}</span>
      </div>
    </div>
  );
}

/** New and vanished ads per finished week. */
export function WeekBars({ weeks }: { weeks: TrendWeek[] }) {
  const [hover, setHover] = React.useState<number | null>(null);
  const max = Math.max(1, ...weeks.map((w) => Math.max(w.new, w.gone)));
  const bar = (v: number, color: string) => (
    <span
      className="block w-full max-w-[18px] rounded-t"
      style={{ height: `${(100 * v) / max}%`, background: color }}
    />
  );
  return (
    <div className="space-y-1">
      <div className="flex gap-3 text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1">
          <span className="h-2 w-2 rounded-sm" style={{ background: "var(--chart-1)" }} /> neu
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2 w-2 rounded-sm" style={{ background: "var(--chart-2)" }} /> offline gegangen
        </span>
        <span className="ml-auto tabular-nums">max. {max}</span>
      </div>
      <div
        className="relative flex h-20 items-stretch border-b border-t"
        style={{ borderTopColor: "var(--chart-grid)", borderBottomColor: "var(--chart-axis)" }}
        onPointerLeave={() => setHover(null)}
      >
        {weeks.map((w, i) => (
          <button
            key={w.from}
            type="button"
            aria-label={`Woche ab ${dateDe(w.from)}: ${w.new} neu, ${w.gone} offline gegangen`}
            className={`flex min-w-0 flex-1 cursor-default items-end justify-center gap-0.5 px-0.5 outline-none focus-visible:bg-muted ${
              hover === i ? "bg-muted/60" : ""
            }`}
            onPointerEnter={() => setHover(i)}
            onFocus={() => setHover(i)}
            onBlur={() => setHover(null)}
          >
            {bar(w.new, "var(--chart-1)")}
            {bar(w.gone, "var(--chart-2)")}
          </button>
        ))}
        {hover != null && (
          <Tip x={(100 * (hover + 0.5)) / weeks.length}>
            <b>{weeks[hover].new} neu</b> · <b>{weeks[hover].gone} offline</b>
            <div className="text-muted-foreground">
              {shortDate(weeks[hover].from)}–{shortDate(weeks[hover].to)}
            </div>
          </Tip>
        )}
      </div>
      <div className="flex justify-between text-[10px] tabular-nums text-muted-foreground">
        <span>ab {shortDate(weeks[0].from)}</span>
        <span>bis {shortDate(weeks[weeks.length - 1].to)}</span>
      </div>
    </div>
  );
}

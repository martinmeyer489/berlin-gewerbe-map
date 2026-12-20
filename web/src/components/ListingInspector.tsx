"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Compass,
  ExternalLink,
  FileText,
  HelpCircle,
  LineChart,
  MapPin,
  Scale,
  Sparkles,
  Star,
  Train,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { ListingMarket, RegionSection, StaleNotice } from "@/components/MarketInsights";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  areaText,
  epsText,
  fmt0,
  fmt1,
  priceText,
  scoreTierColor,
  STATUS_COLORS,
  VERDICT_META,
} from "@/lib/format";
import type {
  AssessDetail,
  AssessSummary,
  BusinessUse,
  DistrictBenchmark,
  Listing,
} from "@/lib/types";

interface ListingInspectorProps {
  listing: Listing;
  detail: AssessDetail | null | undefined;
  assessMeta?: AssessSummary["_meta"] | null;
  currentUse: BusinessUse;
  benchmark?: DistrictBenchmark;
  berlinBenchmark?: DistrictBenchmark;
  nearbyMax: Record<string, number>;
  listingsById: Map<string, Listing>;
  onSelectListing: (id: string) => void;
  isFav: boolean;
  onToggleFav: (id: string) => void;
  onClose: () => void;
}

const NEARBY_ROWS: Array<{
  key: keyof NonNullable<Listing["nearby"]>;
  label: string;
  highlightComp?: boolean;
}> = [
  { key: "rail_stations", label: "S-/U-Bahn (500 m)" },
  { key: "tram_stops", label: "Tram-Stopps" },
  { key: "bus_stops", label: "Bus-Stopps" },
  { key: "supermarkets", label: "Supermärkte" },
  { key: "retail", label: "Shops gesamt" },
  { key: "cafes", label: "Cafés (400 m)", highlightComp: true },
  { key: "cafes_150m", label: "Cafés (150 m)", highlightComp: true },
  { key: "bakeries", label: "Bäckereien", highlightComp: true },
  { key: "fitness", label: "Fitnessstudios", highlightComp: true },
  { key: "restaurants_bars", label: "Gastro / Bars" },
  { key: "unis_colleges", label: "Unis / Hochschulen" },
  { key: "schools_kitas", label: "Schulen / Kitas" },
  { key: "culture", label: "Kultur & Freizeit" },
];

export function ListingInspector({
  listing,
  detail,
  assessMeta,
  currentUse,
  benchmark,
  berlinBenchmark,
  nearbyMax,
  listingsById,
  onSelectListing,
  isFav,
  onToggleFav,
  onClose,
}: ListingInspectorProps) {
  const [checkedQuestions, setCheckedQuestions] = React.useState<Record<number, boolean>>({});

  React.useEffect(() => {
    setCheckedQuestions({});
  }, [listing.id]);

  const useId = currentUse.id === "generic" ? "cafe" : currentUse.id;
  const useLabel = currentUse.id === "generic" ? "Café" : currentUse.label;
  const fDec = detail?.founder_decisions?.[useId];
  const cafeDec = detail?.cafe_decision;
  const useAssess = detail?.assessments?.[useId];
  const kiez = detail?.kiez;
  const bldg = detail?.building;
  const brw = detail?.brw_2026;
  const statusLabels = assessMeta?.status_labels || {};

  const verdictInfo = fDec ? VERDICT_META[fDec.verdict] : null;
  const activeBench = benchmark && benchmark.listing_count >= 5 ? benchmark : berlinBenchmark;

  const questions =
    useId === "cafe" && cafeDec?.landlord_questions?.length
      ? cafeDec.landlord_questions
      : [
          `Liegt bereits eine Genehmigung für „${useLabel}“ vor oder ist eine Nutzungsänderung beim Bezirksamt nötig?`,
          ...(currentUse.requirements || []).slice(0, 3).map((r) => `Vor Ort prüfen: ${r}?`),
          "Wie hoch sind Nebenkosten/Heizkosten, Mindestlaufzeit und eventuelle mietfreie Umbauzeit?",
        ];

  return (
    <div className="flex h-full flex-col bg-card text-card-foreground">
      {/* Header */}
      <div className="relative shrink-0 border-b">
        {listing.image ? (
          <div className="relative h-36 w-full overflow-hidden bg-muted">
            <img src={listing.image} alt={listing.title} className="h-full w-full object-cover" />
            <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/30 to-transparent" />
            <Button
              size="icon"
              variant="secondary"
              onClick={onClose}
              aria-label="Detailansicht schließen"
              className="absolute right-2.5 top-2.5 h-8 w-8 rounded-full bg-background/85 backdrop-blur-sm"
            >
              <X className="h-4 w-4" />
            </Button>
            <div className="absolute bottom-2.5 left-3 right-3 text-white">
              <div className="flex items-center gap-1.5 text-xs text-white/85">
                <MapPin className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">
                  {kiez ? `${kiez.name} (${listing.district})` : `${listing.plz || ""} ${listing.district || ""}`}
                </span>
              </div>
              <h2 className="line-clamp-2 text-sm font-bold leading-snug">{listing.title}</h2>
            </div>
          </div>
        ) : (
          <div className="flex items-start justify-between gap-2 p-4 pb-3">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <MapPin className="h-3.5 w-3.5 shrink-0" />
                <span>
                  {kiez ? `${kiez.name} (${listing.district})` : `${listing.plz || ""} ${listing.district || ""}`}
                </span>
              </div>
              <h2 className="mt-1 text-sm font-bold leading-snug">{listing.title}</h2>
            </div>
            <Button
              size="icon"
              variant="ghost"
              onClick={onClose}
              aria-label="Detailansicht schließen"
              className="h-8 w-8 shrink-0"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        )}

        {/* Quick KPIs */}
        <div className="grid grid-cols-3 gap-2 p-3">
          <div className="rounded-lg bg-muted/60 px-2.5 py-2">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              {listing.price_kind === "purchase" ? "Kauf / Ablöse" : "Kaltmiete"}
            </div>
            <div className="truncate text-sm font-bold text-emerald-600 dark:text-emerald-400">
              {priceText(listing).replace(" (Kauf/Ablöse)", "")}
            </div>
          </div>
          <div className="rounded-lg bg-muted/60 px-2.5 py-2">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              Fläche
            </div>
            <div className="truncate text-sm font-bold">{areaText(listing) || "–"}</div>
          </div>
          <div className="rounded-lg bg-muted/60 px-2.5 py-2">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              Preis / m²
            </div>
            <div className="truncate text-sm font-bold">{epsText(listing) || "–"}</div>
          </div>
        </div>

        {/* Clean Signal Pills */}
        <div className="flex flex-wrap gap-1.5 px-3 pb-3">
          {(listing.commission_free || listing.signals?.commission_free) && (
            <Badge variant="success">Provisionsfrei</Badge>
          )}
          {listing.source && listing.source !== "kleinanzeigen" && (
            <Badge variant="info">{listing.source_label || listing.source}</Badge>
          )}
          {listing.floor_hint === "ground" && <Badge variant="success">Erdgeschoss</Badge>}
          {listing.floor_hint === "upper_or_basement" && (
            <Badge variant="warning">OG / Souterrain</Badge>
          )}
          {listing.signals?.existing_gastro && <Badge variant="success">Gastro-Bezug</Badge>}
          {listing.signals?.has_terrace && <Badge variant="info">Terrasse / Außen</Badge>}
          {listing.signals?.high_ceiling && <Badge variant="info">Hohe Decken</Badge>}
          {listing.signals?.barrier_free && <Badge variant="secondary">Aufzug / Barrierefrei</Badge>}
          {listing.negotiable && <Badge variant="warning">VB verhandelbar</Badge>}
        </div>
        <StaleNotice listing={listing} />
      </div>

      {/* Tabs Body */}
      <Tabs defaultValue="founder" className="flex min-h-0 flex-1 flex-col">
        <div className="shrink-0 border-b px-3 py-2">
          <TabsList className="grid w-full grid-cols-4">
            {(
              [
                ["founder", "Check", Sparkles],
                ["market", "Markt", LineChart],
                ["location", "Umfeld", Train],
                ["planning", "Planung", Scale],
              ] as const
            ).map(([value, label, Icon]) => (
              <TabsTrigger key={value} value={value} className="gap-1 px-1.5 text-xs">
                <Icon className="h-3.5 w-3.5" />
                {label}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>

        {/* Radix lays the content out as a table, which long titles would widen */}
        <ScrollArea className="min-h-0 flex-1 [&>[data-radix-scroll-area-viewport]>div]:!block">
          <TabsContent value="founder" className="m-0 space-y-3.5 p-4">
            {detail === undefined ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Berechne Standort-Bewertung für {useLabel}…
              </div>
            ) : fDec ? (
              <>
                {/* Verdict Banner */}
                <div className="flex items-center justify-between gap-3 rounded-xl border bg-muted/30 p-3.5">
                  <div className="space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                      Eignung für: {useLabel}
                    </div>
                    {verdictInfo && (
                      <Badge variant={verdictInfo.badgeVariant} className="text-xs">
                        {verdictInfo.label}
                      </Badge>
                    )}
                    <p className="pt-0.5 text-xs text-muted-foreground leading-snug">
                      {fDec.headline}
                    </p>
                  </div>
                  <div
                    className="flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-full text-white shadow"
                    style={{ background: scoreTierColor(fDec.score) }}
                  >
                    <span className="text-lg font-extrabold leading-none">{fDec.score}</span>
                    <span className="text-[9px] opacity-85">/ 100</span>
                  </div>
                </div>

                {/* 2x2 Simple Founder Scorecard */}
                <div className="grid grid-cols-2 gap-2">
                  {(
                    [
                      ["neighborhood", "🏘️ Nachbarschaft", kiez ? `Kaufkraft: ${kiez.purchasing_power}` : "Laufkundschaft"],
                      ["style_fit", "✨ Kiez-Stil Match", kiez ? kiez.vibe_label : "Umfeld-Passung"],
                      ["competition", "⚔️ Wettbewerb", fDec.competition_label],
                      ["capability", "🏗️ Fläche & Miete", bldg?.function || "Größe, Haus & Preis"],
                    ] as const
                  ).map(([key, title, sub]) => {
                    const val = fDec.pillars[key];
                    return (
                      <div key={key} className="rounded-xl border bg-card p-2.5 space-y-1.5">
                        <div className="flex items-center justify-between text-xs font-semibold">
                          <span>{title}</span>
                          <span>{val}</span>
                        </div>
                        <Progress value={val} className="h-1.5" />
                        <div className="truncate text-[10px] text-muted-foreground" title={sub}>
                          {sub}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Neighborhood Vibe Profile */}
                {kiez && (
                  <div className="rounded-xl border bg-muted/20 p-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-bold flex items-center gap-1.5">
                        <Compass className="h-3.5 w-3.5 text-primary" />
                        Kiez: {kiez.name}
                      </span>
                      <Badge variant="outline" className="text-[10px]">
                        {kiez.trend}
                      </Badge>
                    </div>
                    <div className="text-xs font-medium text-primary">{kiez.vibe_label}</div>
                    <p className="text-[11px] leading-relaxed text-muted-foreground">
                      {kiez.vibe_summary}
                    </p>
                    <div className="flex flex-wrap gap-x-3 gap-y-1 pt-1 text-[11px] text-muted-foreground">
                      <span>👥 {fmt0(kiez.density_per_km2)} Einw./km²</span>
                      <span>💶 Kaufkraft: {kiez.purchasing_power}</span>
                      {brw?.eur_sqm != null && <span>📍 Bodenrichtwert: {fmt0(brw.eur_sqm)} €/m²</span>}
                    </div>
                  </div>
                )}

                {/* Simple Break-Even & Rent Fairness */}
                <div className="rounded-xl border p-3 space-y-2">
                  <div className="text-xs font-semibold">Miet- & Break-Even-Orientierung</div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-lg bg-muted/50 p-2">
                      <div className="text-[10px] text-muted-foreground">Break-Even (Kaltmiete)</div>
                      <div className="mt-0.5 font-bold">
                        {fDec.economics.breakeven_units != null
                          ? `~${fmt0(fDec.economics.breakeven_units)} ${fDec.economics.breakeven_unit_label}`
                          : "Preis auf Anfrage"}
                      </div>
                    </div>
                    <div className="rounded-lg bg-muted/50 p-2">
                      <div className="text-[10px] text-muted-foreground">vs. Kiez-/Bezirksmedian</div>
                      <div className="mt-0.5 flex items-center gap-1 font-bold">
                        {fDec.economics.eps_vs_ref_pct != null ? (
                          <>
                            {fDec.economics.eps_vs_ref_pct <= 0 ? (
                              <TrendingDown className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <TrendingUp className="h-3.5 w-3.5 text-amber-500" />
                            )}
                            <span
                              className={
                                fDec.economics.eps_vs_ref_pct <= 0
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-amber-600 dark:text-amber-400"
                              }
                            >
                              {fDec.economics.eps_vs_ref_pct > 0 ? "+" : ""}
                              {fmt1(fDec.economics.eps_vs_ref_pct)} %
                            </span>
                          </>
                        ) : activeBench?.median_eps ? (
                          <span className="font-normal text-muted-foreground">
                            Bezirk Ø {fmt1(activeBench.median_eps)} €/m²
                          </span>
                        ) : (
                          "–"
                        )}
                      </div>
                    </div>
                  </div>
                  <p className="text-[10px] text-muted-foreground">
                    Daumenregel ({fDec.economics.breakeven_hint} — ohne Personal, Wareneinsatz & Nebenkosten).
                  </p>
                </div>

                {/* Highlights & Cautions */}
                {fDec.highlights.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Das spricht für diesen Standort
                    </div>
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {fDec.highlights.map((p, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                          <span>{p}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {fDec.cautions.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-700 dark:text-amber-400">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Worauf du achten solltest
                    </div>
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {fDec.cautions.map((r, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
                          <span>{r}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Viewing Checklist */}
                <div className="space-y-2 rounded-xl border bg-muted/20 p-3">
                  <div className="flex items-center gap-1.5 text-xs font-semibold">
                    <HelpCircle className="h-3.5 w-3.5 text-primary" />
                    Fragen für die Besichtigung
                  </div>
                  <div className="space-y-1.5">
                    {questions.map((q, idx) => (
                      <label
                        key={idx}
                        className="flex cursor-pointer items-start gap-2 text-xs leading-snug text-muted-foreground hover:text-foreground"
                      >
                        <input
                          type="checkbox"
                          checked={!!checkedQuestions[idx]}
                          onChange={(e) =>
                            setCheckedQuestions((prev) => ({
                              ...prev,
                              [idx]: e.target.checked,
                            }))
                          }
                          className="mt-0.5 rounded border-input accent-primary"
                        />
                        <span className={checkedQuestions[idx] ? "line-through opacity-60" : ""}>
                          {q}
                        </span>
                      </label>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <div className="py-6 text-center text-xs text-muted-foreground">
                Keine Standort-Bewertung verfügbar.
              </div>
            )}
          </TabsContent>

          <TabsContent value="market" className="m-0 space-y-3.5 p-4">
            <ListingMarket listing={listing} byId={listingsById} onSelect={onSelectListing}>
              <RegionSection kiezId={kiez?.plr_id} district={listing.district} />
            </ListingMarket>
          </TabsContent>

          <TabsContent value="location" className="m-0 space-y-4 p-4">
            {listing.distances && (
              <div className="grid grid-cols-3 gap-2 text-center text-xs">
                <div className="rounded-lg border p-2">
                  <div className="text-[10px] text-muted-foreground">Nächste S/U-Bahn</div>
                  <div className="font-bold">
                    {listing.distances.nearest_rail_m != null
                      ? `${listing.distances.nearest_rail_m} m`
                      : ">2,5 km"}
                  </div>
                </div>
                <div className="rounded-lg border p-2">
                  <div className="text-[10px] text-muted-foreground">Nächstes Café</div>
                  <div className="font-bold">
                    {listing.distances.nearest_cafe_m != null
                      ? `${listing.distances.nearest_cafe_m} m`
                      : ">2 km"}
                  </div>
                </div>
                <div className="rounded-lg border p-2">
                  <div className="text-[10px] text-muted-foreground">Fußgängerzone</div>
                  <div className="font-bold">
                    {listing.distances.nearest_pedestrian_m != null
                      ? `${listing.distances.nearest_pedestrian_m} m`
                      : ">1,5 km"}
                  </div>
                </div>
              </div>
            )}

            {listing.nearby && (
              <div className="space-y-2">
                {NEARBY_ROWS.map(({ key, label, highlightComp }) => {
                  const v = listing.nearby?.[key] ?? 0;
                  const max = nearbyMax[key] || Math.max(10, v);
                  const pct = Math.min(100, Math.round((100 * v) / max));
                  return (
                    <div
                      key={key}
                      className="grid grid-cols-[125px_1fr_32px] items-center gap-2 text-xs"
                    >
                      <span
                        className={
                          highlightComp
                            ? "font-medium text-amber-700 dark:text-amber-400"
                            : "text-muted-foreground"
                        }
                      >
                        {label}
                      </span>
                      <div className="h-2 overflow-hidden rounded-full bg-muted">
                        <div
                          className={
                            highlightComp
                              ? "h-full rounded-full bg-amber-500"
                              : "h-full rounded-full bg-primary"
                          }
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span className="text-right font-semibold">{v}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </TabsContent>

          <TabsContent value="planning" className="m-0 space-y-3 p-4">
            {detail === undefined ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Lade Planungsdaten…
              </div>
            ) : useAssess ? (
              <>
                <div className="flex items-center justify-between gap-2 rounded-xl border bg-muted/30 p-3">
                  <div>
                    <div className="text-[11px] text-muted-foreground">
                      Bauplanungsrecht: {useLabel}
                    </div>
                    <div className="mt-1 flex items-center gap-2 text-xs font-bold">
                      <span
                        className="inline-block h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: STATUS_COLORS[useAssess.status] || "#9ca3af" }}
                      />
                      <span>{statusLabels[useAssess.status] || useAssess.status}</span>
                    </div>
                  </div>
                  <Badge variant="outline">
                    Konfidenz:{" "}
                    {{ high: "hoch", medium: "mittel", low: "niedrig" }[useAssess.confidence] ||
                      useAssess.confidence}
                  </Badge>
                </div>

                {bldg?.function && (
                  <div className="rounded-lg border p-2.5 text-xs">
                    <span className="font-semibold">ALKIS-Liegenschaftskataster: </span>
                    <span>
                      {bldg.function}
                      {bldg.floors ? ` · ${bldg.floors} oberirdische Geschosse` : ""}
                      {bldg.footprint_sqm ? ` · ${fmt0(bldg.footprint_sqm)} m² Grundfläche` : ""}
                    </span>
                  </div>
                )}

                <div className="space-y-1.5 text-xs">
                  <div className="font-semibold">Planungslage (FNP & B-Plan)</div>
                  {useAssess.zone_label ? (
                    <Badge variant="info">{useAssess.zone_label}</Badge>
                  ) : (
                    <span className="text-muted-foreground">Keine FNP-Fläche gefunden</span>
                  )}
                  {(detail?.planning?.bplan_fest || []).length > 0 && (
                    <ul className="mt-1.5 space-y-1 text-muted-foreground">
                      {detail!.planning.bplan_fest!.map((bp, idx) => (
                        <li key={idx} className="rounded-md bg-muted/40 p-2">
                          <div className="font-medium text-foreground">
                            B-Plan {bp.planname || "?"} ({bp.planartname}, {bp.bezirk})
                          </div>
                          <div className="mt-1 flex gap-3 text-[11px]">
                            {bp.scan_www && (
                              <a
                                href={bp.scan_www}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-primary hover:underline"
                              >
                                <FileText className="h-3 w-3" /> Planzeichnung
                              </a>
                            )}
                            {bp.grund_www && (
                              <a
                                href={bp.grund_www}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-primary hover:underline"
                              >
                                <FileText className="h-3 w-3" /> Begründung
                              </a>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="space-y-1 text-xs">
                  <div className="font-semibold">Begründung</div>
                  <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                    {useAssess.reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>

                <Accordion type="multiple" className="w-full">
                  <AccordionItem value="missing">
                    <AccordionTrigger className="py-2 text-xs">
                      Fehlende Angaben & Genehmigung ({useAssess.missing.length})
                    </AccordionTrigger>
                    <AccordionContent>
                      <ul className="list-disc space-y-1 pl-4 text-xs text-muted-foreground">
                        {useAssess.missing.map((m, i) => (
                          <li key={i}>{m}</li>
                        ))}
                      </ul>
                    </AccordionContent>
                  </AccordionItem>
                  <AccordionItem value="next">
                    <AccordionTrigger className="py-2 text-xs">
                      Empfohlene nächste Schritte
                    </AccordionTrigger>
                    <AccordionContent>
                      <ul className="list-disc space-y-1 pl-4 text-xs text-muted-foreground">
                        {useAssess.next_steps.map((s, i) => (
                          <li key={i}>{s}</li>
                        ))}
                      </ul>
                    </AccordionContent>
                  </AccordionItem>
                </Accordion>

                <Separator />
                <p className="text-[10px] leading-relaxed text-muted-foreground">
                  {assessMeta?.disclaimer}
                </p>
              </>
            ) : (
              <div className="py-6 text-center text-xs text-muted-foreground">
                Für diese Nutzung liegen keine Planungsdaten vor.
              </div>
            )}
          </TabsContent>
        </ScrollArea>
      </Tabs>

      {/* Footer Actions */}
      <div className="flex shrink-0 flex-col gap-1.5 border-t bg-card p-3">
        <div className="flex items-center gap-2">
          <Button asChild className="flex-1">
            <a href={listing.url} target="_blank" rel="noopener noreferrer">
              {listing.source && listing.source !== "kleinanzeigen"
                ? `Bei ${listing.source_label || listing.source} öffnen`
                : "Anzeige öffnen"}
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </Button>
          <Button
            variant={isFav ? "secondary" : "outline"}
            onClick={() => onToggleFav(listing.id)}
            className={
              isFav
                ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400"
                : ""
            }
          >
            <Star className={`h-4 w-4 ${isFav ? "fill-current" : ""}`} />
            {isFav ? "Gemerkt" : "Merken"}
          </Button>
        </div>
        {listing.sources && listing.sources.length > 1 && (
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <span>Auch inseriert auf:</span>
            {listing.sources.slice(1).map((s, idx) => (
              <a
                key={idx}
                href={s.url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary hover:underline"
              >
                {s.label} ↗
              </a>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

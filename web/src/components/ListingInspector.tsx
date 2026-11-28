"use client";

import * as React from "react";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Coffee,
  ExternalLink,
  FileText,
  HelpCircle,
  MapPin,
  Scale,
  Star,
  Train,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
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
  monthlyRentOf,
  priceText,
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
  isFav: boolean;
  onToggleFav: (id: string) => void;
  onClose: () => void;
}

const NEARBY_ROWS: Array<{ key: keyof NonNullable<Listing["nearby"]>; label: string; highlightComp?: boolean }> = [
  { key: "rail_stations", label: "S-/U-Bahn (500 m)" },
  { key: "tram_stops", label: "Tram-Stopps" },
  { key: "bus_stops", label: "Bus-Stopps" },
  { key: "supermarkets", label: "Supermärkte" },
  { key: "retail", label: "Shops gesamt" },
  { key: "cafes", label: "Cafés (400 m)", highlightComp: true },
  { key: "cafes_150m", label: "Cafés (150 m)", highlightComp: true },
  { key: "bakeries", label: "Bäckereien", highlightComp: true },
  { key: "restaurants_bars", label: "Gastro / Bars" },
  { key: "unis_colleges", label: "Unis / Hochschulen" },
  { key: "schools_kitas", label: "Schulen / Kitas" },
  { key: "culture", label: "Kultur & Freizeit" },
];

const PILLAR_LABELS: Array<{ key: keyof NonNullable<AssessDetail["cafe_decision"]>["pillars"]; label: string; weight: string }> = [
  { key: "demand", label: "Nachfrage & Laufkundschaft", weight: "30 %" },
  { key: "space", label: "Fläche & Gastro-Eignung", weight: "25 %" },
  { key: "competition", label: "Wettbewerbs-Balance", weight: "15 %" },
  { key: "economics", label: "Miete & Wirtschaftlichkeit", weight: "15 %" },
  { key: "zoning", label: "Planungsrecht (FNP/B-Plan)", weight: "15 %" },
];

export function ListingInspector({
  listing,
  detail,
  assessMeta,
  currentUse,
  benchmark,
  berlinBenchmark,
  nearbyMax,
  isFav,
  onToggleFav,
  onClose,
}: ListingInspectorProps) {
  const [checkedQuestions, setCheckedQuestions] = React.useState<Record<number, boolean>>({});

  React.useEffect(() => {
    setCheckedQuestions({});
  }, [listing.id]);

  const cafeDec = detail?.cafe_decision;
  const useId = currentUse.id === "generic" ? "cafe" : currentUse.id;
  const useAssess = detail?.assessments?.[useId];
  const score = listing._score ?? listing.foot_traffic;
  const monthly = monthlyRentOf(listing);
  const statusLabels = assessMeta?.status_labels || {};

  const verdictInfo = cafeDec ? VERDICT_META[cafeDec.verdict] : null;
  const activeBench = benchmark && benchmark.listing_count >= 5 ? benchmark : berlinBenchmark;

  return (
    <div className="flex h-full flex-col bg-card text-card-foreground">
      {/* Header */}
      <div className="relative shrink-0 border-b">
        {listing.image ? (
          <div className="relative h-36 w-full overflow-hidden bg-muted">
            <img
              src={listing.image}
              alt={listing.title}
              className="h-full w-full object-cover"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/25 to-transparent" />
            <Button
              size="icon"
              variant="secondary"
              onClick={onClose}
              aria-label="Detailansicht schließen"
              className="absolute right-2.5 top-2.5 h-8 w-8 rounded-full bg-background/85 backdrop-blur-sm"
            >
              <X className="h-4 w-4" />
            </Button>
            <div className="absolute bottom-2.5 left-3 right-3 flex items-end justify-between gap-2 text-white">
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs text-white/85">
                  <MapPin className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">
                    {listing.plz} {listing.district}
                    {listing.first_seen ? ` · seit ${listing.first_seen}` : ""}
                  </span>
                </div>
                <h2 className="line-clamp-2 text-sm font-bold leading-snug">{listing.title}</h2>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex items-start justify-between gap-2 p-4 pb-3">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <MapPin className="h-3.5 w-3.5 shrink-0" />
                <span>
                  {listing.plz} {listing.district}
                  {listing.first_seen ? ` · seit ${listing.first_seen}` : ""}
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
              {listing.price_kind === "purchase" ? "Kauf / Ablöse" : "Miete"}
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

        {/* Signal Badges */}
        <div className="flex flex-wrap gap-1.5 px-3 pb-3">
          {listing.space_category === "retail_gastro" && (
            <Badge variant="secondary">Laden / Gastro</Badge>
          )}
          {listing.space_category === "office" && (
            <Badge variant="outline">Büro / Praxis</Badge>
          )}
          {listing.space_category === "industrial" && (
            <Badge variant="outline">Lager / Halle</Badge>
          )}
          {listing.floor_hint === "ground" && <Badge variant="success">Erdgeschoss</Badge>}
          {listing.floor_hint === "upper_or_basement" && (
            <Badge variant="warning">OG / Souterrain</Badge>
          )}
          {listing.signals?.existing_gastro && <Badge variant="success">Gastro-Bezug</Badge>}
          {listing.signals?.has_exhaust && <Badge variant="success">Abluft erwähnt</Badge>}
          {listing.signals?.has_terrace && <Badge variant="info">Terrasse / Außen</Badge>}
          {listing.signals?.no_gastro && <Badge variant="danger">Keine Gastro</Badge>}
          {listing.negotiable && <Badge variant="warning">VB verhandelbar</Badge>}
          {(listing.days_on_market ?? 0) >= 14 && (
            <Badge variant="outline">{listing.days_on_market} Tage online</Badge>
          )}
        </div>
      </div>

      {/* Tabs Body */}
      <Tabs defaultValue="cafe" className="flex min-h-0 flex-1 flex-col">
        <div className="shrink-0 border-b px-3 py-2">
          <TabsList className="grid w-full grid-cols-3">
            <TabsTrigger value="cafe" className="gap-1.5 text-xs">
              <Coffee className="h-3.5 w-3.5" />
              Café-Check
            </TabsTrigger>
            <TabsTrigger value="location" className="gap-1.5 text-xs">
              <Train className="h-3.5 w-3.5" />
              Lage (400 m)
            </TabsTrigger>
            <TabsTrigger value="planning" className="gap-1.5 text-xs">
              <Scale className="h-3.5 w-3.5" />
              Planung
            </TabsTrigger>
          </TabsList>
        </div>

        <ScrollArea className="min-h-0 flex-1">
          <TabsContent value="cafe" className="m-0 space-y-4 p-4">
            {detail === undefined ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Lade Café-Bewertung…
              </div>
            ) : cafeDec ? (
              <>
                {/* Verdict Card */}
                <div className="flex items-center justify-between gap-3 rounded-xl border bg-muted/30 p-3.5">
                  <div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                      Café-Mietentscheidung
                    </div>
                    <div className="mt-1 flex items-center gap-2">
                      {verdictInfo && (
                        <Badge variant={verdictInfo.badgeVariant} className="text-xs">
                          {verdictInfo.label}
                        </Badge>
                      )}
                    </div>
                  </div>
                  <div className="flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-full border-2 border-primary/30 bg-primary/10">
                    <span className="text-lg font-extrabold leading-none">{cafeDec.score}</span>
                    <span className="text-[9px] text-muted-foreground">/ 100</span>
                  </div>
                </div>

                {/* Economics Orientation */}
                <div className="space-y-2 rounded-xl border p-3.5">
                  <div className="flex items-center justify-between text-xs font-semibold">
                    <span>Wirtschaftlichkeits-Check</span>
                    <span className="text-[11px] font-normal text-muted-foreground">
                      Verhandlung: <b>{cafeDec.metrics.negotiation_leverage}</b>
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-lg bg-muted/50 p-2">
                      <div className="text-[10px] text-muted-foreground">vs. Ortsteil-Median</div>
                      <div className="mt-0.5 flex items-center gap-1 font-bold">
                        {cafeDec.metrics.eps_vs_district_pct != null ? (
                          <>
                            {cafeDec.metrics.eps_vs_district_pct <= 0 ? (
                              <TrendingDown className="h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <TrendingUp className="h-3.5 w-3.5 text-amber-500" />
                            )}
                            <span
                              className={
                                cafeDec.metrics.eps_vs_district_pct <= 0
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-amber-600 dark:text-amber-400"
                              }
                            >
                              {cafeDec.metrics.eps_vs_district_pct > 0 ? "+" : ""}
                              {fmt1(cafeDec.metrics.eps_vs_district_pct)} %
                            </span>
                            {activeBench?.median_eps && (
                              <span className="font-normal text-muted-foreground">
                                ({fmt1(activeBench.median_eps)} €)
                              </span>
                            )}
                          </>
                        ) : (
                          "keine €/m²-Angabe"
                        )}
                      </div>
                    </div>
                    <div className="rounded-lg bg-muted/50 p-2">
                      <div className="text-[10px] text-muted-foreground">Kaltmiete / Tag</div>
                      <div className="mt-0.5 font-bold">
                        {cafeDec.metrics.daily_rent_eur != null ? (
                          <>
                            {fmt1(cafeDec.metrics.daily_rent_eur)} €/Tag
                            {cafeDec.metrics.coffees_per_day_breakeven != null && (
                              <span className="ml-1 font-normal text-muted-foreground">
                                (~{cafeDec.metrics.coffees_per_day_breakeven} Kaffees)
                              </span>
                            )}
                          </>
                        ) : (
                          monthly != null ? `${fmt0(monthly / 30)} €/Tag` : "offen"
                        )}
                      </div>
                    </div>
                  </div>
                  <p className="text-[10px] leading-relaxed text-muted-foreground">
                    Orientierungswert (Ø 4,20 € Bon pro Kaffee nur für Kaltmiete — zzgl. Nebenkosten,
                    Wareneinsatz und Personal).
                  </p>
                </div>

                {/* 5-Pillar Breakdown */}
                <div className="space-y-2.5">
                  <div className="text-xs font-semibold">Teil-Scores</div>
                  {PILLAR_LABELS.map((p) => {
                    const val = cafeDec.pillars[p.key];
                    return (
                      <div key={p.key} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-muted-foreground">
                            {p.label}{" "}
                            <span className="text-[10px] opacity-70">({p.weight})</span>
                          </span>
                          <span className="font-semibold">{val}</span>
                        </div>
                        <Progress value={val} className="h-1.5" />
                      </div>
                    );
                  })}
                </div>

                {/* Pros & Risks */}
                {cafeDec.pros.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Pluspunkte
                    </div>
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {cafeDec.pros.map((p, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-emerald-500" />
                          <span>{p}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {cafeDec.risks.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-700 dark:text-amber-400">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Risiken & Hürden
                    </div>
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {cafeDec.risks.map((r, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-amber-500" />
                          <span>{r}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Landlord Questions Checklist */}
                {cafeDec.landlord_questions.length > 0 && (
                  <div className="space-y-2 rounded-xl border bg-muted/20 p-3">
                    <div className="flex items-center gap-1.5 text-xs font-semibold">
                      <HelpCircle className="h-3.5 w-3.5 text-primary" />
                      Checkliste für die Besichtigung
                    </div>
                    <div className="space-y-1.5">
                      {cafeDec.landlord_questions.map((q, idx) => (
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
                )}
              </>
            ) : (
              <div className="py-6 text-center text-xs text-muted-foreground">
                Keine Café-Auswertung verfügbar.
              </div>
            )}
          </TabsContent>

          <TabsContent value="location" className="m-0 space-y-4 p-4">
            <div className="flex items-center justify-between rounded-xl border bg-muted/30 p-3">
              <div>
                <div className="text-[11px] text-muted-foreground">
                  Lage-Score ({currentUse.label})
                </div>
                <div className="text-sm font-bold">
                  {score ?? "?"} / 100
                  {listing.pedestrian_zone && " · Fußgängerzone nah"}
                </div>
              </div>
              <Badge variant="outline">Radius 400 m</Badge>
            </div>

            {/* Key Distances */}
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

            {/* Nearby Bars */}
            {listing.nearby && (
              <div className="space-y-2">
                {NEARBY_ROWS.map(({ key, label, highlightComp }) => {
                  const v = listing.nearby?.[key] ?? 0;
                  const max = nearbyMax[key] || Math.max(10, v);
                  const pct = Math.min(100, Math.round((100 * v) / max));
                  return (
                    <div key={key} className="grid grid-cols-[120px_1fr_32px] items-center gap-2 text-xs">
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
                      Nutzungseignung: {assessMeta?.uses.find((u) => u.id === useId)?.label || useId}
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
                  <AccordionItem value="sources">
                    <AccordionTrigger className="py-2 text-xs">Quellen</AccordionTrigger>
                    <AccordionContent>
                      <ul className="space-y-1 text-xs text-muted-foreground">
                        {useAssess.sources.map((s, i) => (
                          <li key={i}>
                            {s.name}
                            {s.retrieved_at ? ` · ${s.retrieved_at.slice(0, 10)}` : ""}
                            {s.dataset && (
                              <>
                                {" — "}
                                <a
                                  href={s.dataset}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-primary hover:underline"
                                >
                                  Geoportal
                                </a>
                              </>
                            )}
                          </li>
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
      <div className="flex shrink-0 items-center gap-2 border-t bg-card p-3">
        <Button asChild className="flex-1">
          <a href={listing.url} target="_blank" rel="noopener noreferrer">
            Anzeige öffnen
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </Button>
        <Button
          variant={isFav ? "secondary" : "outline"}
          onClick={() => onToggleFav(listing.id)}
          className={isFav ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400" : ""}
        >
          <Star className={`h-4 w-4 ${isFav ? "fill-current" : ""}`} />
          {isFav ? "Gemerkt" : "Merken"}
        </Button>
      </div>
    </div>
  );
}

"use client";

import * as React from "react";
import { BarChart3, Coffee } from "lucide-react";
import { NotableList, RegionTrend } from "@/components/MarketInsights";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { fmt0, fmt1 } from "@/lib/format";
import type { DistrictBenchmark } from "@/lib/types";

interface DistrictBenchmarksDialogProps {
  benchmarks: Record<string, DistrictBenchmark>;
  selectedDistrict: string;
  onSelectDistrict: (district: string) => void;
}

export function DistrictBenchmarksDialog({
  benchmarks,
  selectedDistrict,
  onSelectDistrict,
}: DistrictBenchmarksDialogProps) {
  const [open, setOpen] = React.useState(false);
  const [sortBy, setSortBy] = React.useState<"count" | "eps" | "score" | "cafes">("count");

  const berlin = benchmarks._berlin;
  const rows = React.useMemo(() => {
    const entries = Object.entries(benchmarks)
      .filter(([k]) => k !== "_berlin")
      .map(([district, b]) => ({ district, ...b }));
    entries.sort((a, b) => {
      if (sortBy === "eps") return (a.median_eps ?? 999) - (b.median_eps ?? 999);
      if (sortBy === "score") return (b.median_foot_traffic ?? 0) - (a.median_foot_traffic ?? 0);
      if (sortBy === "cafes") return (a.median_cafes_400m ?? 999) - (b.median_cafes_400m ?? 999);
      return b.listing_count - a.listing_count;
    });
    return entries;
  }, [benchmarks, sortBy]);

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="h-8 gap-1.5 text-xs">
          <BarChart3 className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Bezirks-Benchmarks</span>
          <span className="sm:hidden">Benchmarks</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="max-w-4xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Coffee className="h-5 w-5 text-primary" />
            Berliner Ortsteil-Benchmarks für Café-Mieten
          </DialogTitle>
          <DialogDescription>
            Vergleich aktiver Mietangebote (ohne Coworking/Kauf): Median-Kaltmiete, €/m²-Spanne
            (25.–75. Perzentil), Lage-Score und Café-Konkurrenz im 400-m-Umfeld. Klick auf einen
            Ortsteil filtert direkt die Karte.
          </DialogDescription>
        </DialogHeader>

        <Tabs defaultValue="districts">
          <TabsList>
            <TabsTrigger value="districts" className="text-xs">
              Ortsteile
            </TabsTrigger>
            <TabsTrigger value="market" className="text-xs">
              Markttrend & frühere Angebote
            </TabsTrigger>
          </TabsList>
          <TabsContent value="market" className="max-h-[60dvh] space-y-5 overflow-y-auto pr-1">
            <RegionTrend berlin />
            <div className="space-y-2">
              <div className="text-xs font-bold">Günstige Angebote, die schnell weg waren</div>
              <NotableList />
            </div>
          </TabsContent>
          <TabsContent value="districts" className="space-y-4">
            {berlin && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div className="rounded-lg border bg-muted/40 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                    Berlin Mietangebote
                  </div>
                  <div className="text-base font-bold">{fmt0(berlin.listing_count)}</div>
                  <div className="text-[11px] text-muted-foreground">
                    davon {fmt0(berlin.retail_count)} Laden/Gastro
                  </div>
                </div>
                <div className="rounded-lg border bg-muted/40 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                    Median €/m²
                  </div>
                  <div className="text-base font-bold">{fmt1(berlin.median_eps)} €</div>
                  <div className="text-[11px] text-muted-foreground">
                    IQR: {fmt1(berlin.p25_eps)}–{fmt1(berlin.p75_eps)} €
                  </div>
                </div>
                <div className="rounded-lg border bg-muted/40 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                    Median Monatsmiete
                  </div>
                  <div className="text-base font-bold">{fmt0(berlin.median_rent_eur)} €</div>
                  <div className="text-[11px] text-muted-foreground">
                    Median Fläche: {fmt0(berlin.median_area_sqm)} m²
                  </div>
                </div>
                <div className="rounded-lg border bg-muted/40 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                    Median Cafés (400 m)
                  </div>
                  <div className="text-base font-bold">{fmt1(berlin.median_cafes_400m)}</div>
                  <div className="text-[11px] text-muted-foreground">
                    Median Lage-Score: {fmt0(berlin.median_foot_traffic)}
                  </div>
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-muted-foreground">Sortieren:</span>
              {(
                [
                  ["count", "Angebote ↓"],
                  ["eps", "€/m² ↑"],
                  ["score", "Lage-Score ↓"],
                  ["cafes", "Café-Dichte ↑"],
                ] as const
              ).map(([k, lbl]) => (
                <Button
                  key={k}
                  variant={sortBy === k ? "default" : "outline"}
                  size="sm"
                  className="h-7 px-2.5 text-xs"
                  onClick={() => setSortBy(k)}
                >
                  {lbl}
                </Button>
              ))}
            </div>

            <ScrollArea className="h-[360px] rounded-lg border">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-muted/95 backdrop-blur">
                  <tr className="border-b text-[11px] text-muted-foreground">
                    <th className="px-3 py-2 font-semibold">Ortsteil</th>
                    <th className="px-2 py-2 text-right font-semibold">Mieten (Laden)</th>
                    <th className="px-2 py-2 text-right font-semibold">Median €/m²</th>
                    <th className="px-2 py-2 text-right font-semibold">P25–P75 €/m²</th>
                    <th className="px-2 py-2 text-right font-semibold">Median Miete</th>
                    <th className="px-2 py-2 text-right font-semibold">Lage-Score</th>
                    <th className="px-3 py-2 text-right font-semibold">Cafés 400 m</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const active = selectedDistrict === r.district;
                    return (
                      <tr
                        key={r.district}
                        onClick={() => {
                          onSelectDistrict(active ? "" : r.district);
                          setOpen(false);
                        }}
                        className={`cursor-pointer border-b transition-colors hover:bg-muted/50 ${
                          active ? "bg-primary/10" : ""
                        }`}
                      >
                        <td className="px-3 py-2 font-medium">
                          {r.district}
                          {active && (
                            <Badge variant="info" className="ml-2">
                              aktiv
                            </Badge>
                          )}
                        </td>
                        <td className="px-2 py-2 text-right">
                          {r.listing_count}{" "}
                          <span className="text-muted-foreground">({r.retail_count})</span>
                        </td>
                        <td className="px-2 py-2 text-right font-semibold">
                          {r.median_eps != null ? `${fmt1(r.median_eps)} €` : "–"}
                        </td>
                        <td className="px-2 py-2 text-right text-muted-foreground">
                          {r.p25_eps != null && r.p75_eps != null
                            ? `${fmt1(r.p25_eps)}–${fmt1(r.p75_eps)}`
                            : "–"}
                        </td>
                        <td className="px-2 py-2 text-right">
                          {r.median_rent_eur != null ? `${fmt0(r.median_rent_eur)} €` : "–"}
                        </td>
                        <td className="px-2 py-2 text-right">{fmt0(r.median_foot_traffic)}</td>
                        <td className="px-3 py-2 text-right">{fmt1(r.median_cafes_400m)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </ScrollArea>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}

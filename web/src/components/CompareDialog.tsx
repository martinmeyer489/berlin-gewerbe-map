"use client";

import * as React from "react";
import { ExternalLink, Scale, Star } from "lucide-react";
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
import {
  areaText,
  BREAKEVEN_UNIT_BY_USE,
  epsText,
  fmt0,
  priceText,
  VERDICT_FROM_CODE,
  VERDICT_META,
} from "@/lib/format";
import type { AssessSummary, BusinessUse, Listing } from "@/lib/types";

interface CompareDialogProps {
  starredListings: Listing[];
  assessSummary: AssessSummary | null;
  currentUse: BusinessUse;
  onSelectListing: (id: string) => void;
}

export function CompareDialog({
  starredListings,
  assessSummary,
  currentUse,
  onSelectListing,
}: CompareDialogProps) {
  const [open, setOpen] = React.useState(false);
  if (starredListings.length === 0) return null;

  const useId = currentUse.id === "generic" ? "cafe" : currentUse.id;
  const items = starredListings.slice(0, 4);
  const beUnit = BREAKEVEN_UNIT_BY_USE[useId] || "Einheiten";

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm" className="h-8 gap-1.5 text-xs font-semibold">
          <Star className="h-3.5 w-3.5 fill-amber-500 text-amber-500" />
          <span>Vergleichen ({starredListings.length})</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="max-w-5xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Scale className="h-5 w-5 text-primary" />
            Standort-Vergleich für: {currentUse.label}
          </DialogTitle>
          <DialogDescription>
            Direkter Vergleich deiner gemerkten Favoriten (bis zu 4 Flächen nebeneinander) nach
            Nachbarschaft, Kiez-Stil, Wettbewerb, Gebäude & Break-Even.
          </DialogDescription>
        </DialogHeader>

        <ScrollArea className="max-h-[70vh]">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-xs">
              <thead>
                <tr className="border-b">
                  <th className="w-36 py-2.5 pr-3 text-left text-[11px] font-semibold uppercase text-muted-foreground">
                    Kriterium
                  </th>
                  {items.map((l) => (
                    <th key={l.id} className="p-2.5 text-left align-top">
                      <button
                        type="button"
                        onClick={() => {
                          onSelectListing(l.id);
                          setOpen(false);
                        }}
                        className="line-clamp-2 text-left font-bold hover:text-primary hover:underline"
                      >
                        {l.title}
                      </button>
                      <div className="mt-0.5 text-[11px] font-normal text-muted-foreground">
                        {l.plz} {l.district}
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">Gesamt-Match</td>
                  {items.map((l) => {
                    const fit = assessSummary?.listings[l.id]?.fit?.[useId];
                    const vInfo = fit ? VERDICT_META[VERDICT_FROM_CODE[fit[5]]] : null;
                    return (
                      <td key={l.id} className="p-2.5">
                        <div className="flex items-center gap-2">
                          <span className="text-base font-extrabold">{fit ? fit[0] : "–"}</span>
                          {vInfo && <Badge variant={vInfo.badgeVariant}>{vInfo.shortLabel}</Badge>}
                        </div>
                      </td>
                    );
                  })}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">Kiez & Stil</td>
                  {items.map((l) => {
                    const k = assessSummary?.listings[l.id]?.kiez;
                    return (
                      <td key={l.id} className="p-2.5">
                        <div className="font-semibold">{k?.name || l.district || "–"}</div>
                        <div className="text-[11px] text-muted-foreground">{k?.vibe || "–"}</div>
                      </td>
                    );
                  })}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">Kaufkraft & Trend</td>
                  {items.map((l) => {
                    const k = assessSummary?.listings[l.id]?.kiez;
                    return (
                      <td key={l.id} className="p-2.5">
                        {k ? `${k.pp} · ${k.trend}` : "–"}
                      </td>
                    );
                  })}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">
                    4 Teil-Bewertungen
                  </td>
                  {items.map((l) => {
                    const fit = assessSummary?.listings[l.id]?.fit?.[useId];
                    return (
                      <td key={l.id} className="p-2.5 space-y-1 text-[11px]">
                        {fit ? (
                          <>
                            <div>🏘️ Nachbarschaft: <b>{fit[1]}</b></div>
                            <div>✨ Stil-Match: <b>{fit[2]}</b></div>
                            <div>⚔️ Wettbewerb: <b>{fit[3]}</b></div>
                            <div>🏗️ Fläche & Haus: <b>{fit[4]}</b></div>
                          </>
                        ) : (
                          "–"
                        )}
                      </td>
                    );
                  })}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">Miete & Fläche</td>
                  {items.map((l) => (
                    <td key={l.id} className="p-2.5">
                      <div className="font-bold text-emerald-600 dark:text-emerald-400">
                        {priceText(l)}
                      </div>
                      <div className="text-muted-foreground">
                        {[areaText(l), epsText(l)].filter(Boolean).join(" · ") || "–"}
                      </div>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">
                    Break-Even (Kaltmiete)
                  </td>
                  {items.map((l) => {
                    const be = assessSummary?.listings[l.id]?.fit?.[useId]?.[6];
                    return (
                      <td key={l.id} className="p-2.5 font-semibold">
                        {be != null ? `~${fmt0(be)} ${beUnit}` : "Preis offen"}
                      </td>
                    );
                  })}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">
                    Gebäude (ALKIS) & Provision
                  </td>
                  {items.map((l) => {
                    const bldg = assessSummary?.listings[l.id]?.bldg;
                    const brw = assessSummary?.listings[l.id]?.brw;
                    return (
                      <td key={l.id} className="p-2.5 space-y-1">
                        <div>{bldg || "Unbekannt"}</div>
                        {brw != null && (
                          <div className="text-[11px] text-muted-foreground">
                            Bodenrichtwert: {fmt0(brw)} €/m²
                          </div>
                        )}
                        {(l.commission_free || l.signals?.commission_free) && (
                          <Badge variant="success">Provisionsfrei</Badge>
                        )}
                      </td>
                    );
                  })}
                </tr>
                <tr>
                  <td className="py-2.5 pr-3 font-medium text-muted-foreground">Link</td>
                  {items.map((l) => (
                    <td key={l.id} className="p-2.5">
                      <Button asChild size="sm" variant="outline" className="h-7 text-xs">
                        <a href={l.url} target="_blank" rel="noopener noreferrer">
                          Exposé <ExternalLink className="ml-1 h-3 w-3" />
                        </a>
                      </Button>
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        </ScrollArea>
      </DialogContent>
    </Dialog>
  );
}

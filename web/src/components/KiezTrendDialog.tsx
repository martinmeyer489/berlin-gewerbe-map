"use client";

import * as React from "react";
import { LineChart } from "lucide-react";
import { RegionTrend } from "@/components/MarketInsights";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

/** Market figures of the selected Kiez or Ortsteil. Files are only loaded once it is open. */
export function KiezTrendDialog({
  kiez,
  district,
}: {
  kiez: { id: string; name: string } | null;
  district: string;
}) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-semibold text-primary hover:bg-primary/20"
        >
          <LineChart className="h-3.5 w-3.5" /> Markt
        </button>
      </DialogTrigger>
      <DialogContent className="max-h-[88dvh] max-w-lg overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Markt in {kiez?.name || district}</DialogTitle>
          <DialogDescription>Angebot, Angebotsmieten und Dynamik aus den beobachteten Anzeigen.</DialogDescription>
        </DialogHeader>
        <RegionTrend kiezId={kiez?.id} district={district} />
      </DialogContent>
    </Dialog>
  );
}

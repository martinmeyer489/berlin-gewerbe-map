"use client";

import * as React from "react";
import { BellRing, TrendingDown, X } from "lucide-react";
import { MAX_SEARCHES, type Fresh, type SavedSearch } from "@/lib/savedSearches";

interface SavedSearchesProps {
  searches: SavedSearch[];
  fresh: Map<string, Fresh>;
  activeId: string | null;
  /** the current filters are already saved */
  isSaved: boolean;
  onSave: () => void;
  onOpen: (s: SavedSearch) => void;
  onDelete: (id: string) => void;
}

export function SavedSearches({
  searches,
  fresh,
  activeId,
  isSaved,
  onSave,
  onOpen,
  onDelete,
}: SavedSearchesProps) {
  const full = searches.length >= MAX_SEARCHES;
  return (
    <div id="saved-searches" className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
      {!isSaved && (
        <button
          type="button"
          onClick={onSave}
          disabled={full}
          title={
            full
              ? `Höchstens ${MAX_SEARCHES} Suchen`
              : "Die Suche bleibt nur in diesem Browser gespeichert. Beim nächsten Besuch siehst du, was neu ist."
          }
          className="inline-flex shrink-0 items-center gap-1 rounded-full border border-dashed px-2.5 py-0.5 text-[11px] font-medium hover:bg-muted disabled:opacity-50"
        >
          <BellRing className="h-3 w-3" /> Suche speichern
        </button>
      )}
      {searches.map((s) => {
        const marks = [...(fresh.get(s.id)?.values() || [])];
        const nNew = marks.filter((m) => m === "new").length;
        const nDrop = marks.length - nNew;
        const since = "seit deinem letzten Besuch";
        return (
          <span
            key={s.id}
            className={`inline-flex shrink-0 items-center rounded-full border text-[11px] font-medium ${
              activeId === s.id ? "border-primary bg-primary/15 text-primary" : ""
            }`}
          >
            <button
              type="button"
              onClick={() => onOpen(s)}
              className="flex items-center gap-1.5 rounded-l-full py-0.5 pl-2.5 pr-1 hover:underline"
            >
              <span className="max-w-[200px] truncate">{s.name}</span>
              {nNew > 0 && (
                <span
                  title={`${nNew} neu ${since}`}
                  className="rounded-full bg-emerald-600 px-1.5 text-[10px] font-bold text-white"
                >
                  {nNew} neu<span className="sr-only"> {since}</span>
                </span>
              )}
              {nDrop > 0 && (
                <span
                  title={`${nDrop} mit gesenktem Preis ${since}`}
                  className="inline-flex items-center gap-0.5 rounded-full bg-indigo-600 px-1.5 text-[10px] font-bold text-white"
                >
                  <TrendingDown className="h-2.5 w-2.5" />
                  {nDrop}
                  <span className="sr-only"> mit gesenktem Preis {since}</span>
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => onDelete(s.id)}
              aria-label={`Suche „${s.name}“ löschen`}
              className="rounded-r-full py-1 pl-1 pr-2 text-muted-foreground hover:text-foreground"
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        );
      })}
    </div>
  );
}

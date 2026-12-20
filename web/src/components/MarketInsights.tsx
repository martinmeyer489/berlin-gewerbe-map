"use client";

import * as React from "react";
import { AlertTriangle, CalendarClock, History, LineChart, Scale, TrendingDown, TrendingUp } from "lucide-react";
import { RangeDots, TimeLine, WeekBars } from "@/components/MarketCharts";
import { Badge } from "@/components/ui/badge";
import { fmt0, fmt1 } from "@/lib/format";
import {
  CATEGORY_LABELS,
  dateDe,
  daysDe,
  districtPath,
  useInsight,
  type Comparables,
  type ListingInsight,
  type NotableOffers,
  type OfferFact,
  type RegionInsight,
  type TimeOnline,
} from "@/lib/insights";
import type { Listing } from "@/lib/types";

const ASKING = "Angebotsmieten aus Anzeigen, keine Vertragsmieten.";

function Section({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2 rounded-xl border p-3">
      <h3 className="flex items-center gap-1.5 text-xs font-semibold">
        {icon}
        {title}
      </h3>
      {children}
    </section>
  );
}

const Muted = ({ children }: { children: React.ReactNode }) => (
  <p className="text-[11px] leading-relaxed text-muted-foreground">{children}</p>
);

const TooFew = ({ children }: { children?: React.ReactNode }) => (
  <p className="text-[11px] leading-relaxed text-muted-foreground">
    <span className="font-medium text-foreground/80">Noch zu wenig Daten.</span> {children}
  </p>
);

const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${fmt0(Math.abs(v))}`;

const categoryLabel = (c: string | null | undefined) => CATEGORY_LABELS[c || "other"] || CATEGORY_LABELS.other;

function observed(since: string | null, days: number): string {
  return since
    ? `Durchgehend beobachtet seit ${dateDe(since)} (${daysDe(days)}).`
    : "Eine lückenlose Beobachtung des Markts gibt es noch nicht.";
}

/** Plain facts only: gone ads keep their text, pictures and contacts to themselves. */
function FactList({ facts }: { facts: OfferFact[] }) {
  return (
    <ul className="divide-y text-[11px]">
      {facts.map((f, i) => (
        <li key={i} className="flex flex-wrap items-baseline justify-between gap-x-3 py-1.5">
          <span>
            {categoryLabel(f.category)}
            {f.area != null && ` · ${fmt0(f.area)} m²`}
            {f.eps != null && <b> · {fmt1(f.eps)} €/m²</b>}
          </span>
          <span className="text-muted-foreground">
            {f.kiez || f.district}
            {" · "}
            {f.gone_on && f.days != null
              ? `offline seit ${dateDe(f.gone_on)}, war ${daysDe(f.days)} online`
              : `zuletzt gesehen am ${dateDe(f.last_seen)}`}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function StaleNotice({ listing }: { listing: Listing }) {
  if (!listing.stale) return null;
  return (
    <div
      role="note"
      className="mx-3 mb-3 flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-2 text-xs text-amber-800 dark:text-amber-200"
    >
      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span>
        <b>Zuletzt gesehen am {dateDe(listing.last_seen)}.</b> Seitdem bei unseren Abrufen nicht mehr
        gefunden, die Anzeige kann inzwischen offline sein.
      </span>
    </div>
  );
}

// ---------------------------------------------------------------- one listing

const DEAL = {
  low: {
    label: "Günstiger als üblich",
    badge: "success",
    text: "Der Preis liegt unter der mittleren Hälfte der Vergleichsangebote.",
  },
  usual: {
    label: "Im üblichen Rahmen",
    badge: "info",
    text: "Der Preis liegt in der mittleren Hälfte der Vergleichsangebote.",
  },
  high: {
    label: "Teurer als üblich",
    badge: "warning",
    text: "Der Preis liegt über der mittleren Hälfte der Vergleichsangebote.",
  },
  check: {
    label: "Auffällig niedrig",
    badge: "warning",
    text: "Weniger als die Hälfte des Medians. Oft stimmt dann Preis oder Fläche in der Anzeige nicht: bitte nachfragen.",
  },
} as const;

function TimeOnlineText({ t, what }: { t: TimeOnline | undefined; what: string }) {
  if (t?.median_days == null) return null;
  return (
    <Muted>
      {what} waren im Median <b className="text-foreground">{daysDe(t.median_days)}</b> online (geschätzt aus {t.n}{" "}
      durchgehend beobachteten Anzeigen, davon {t.n_ended} inzwischen offline).
    </Muted>
  );
}

function ComparablesSection({
  data,
  listing,
  byId,
  onSelect,
}: {
  data: ListingInsight;
  listing: Listing;
  byId: Map<string, Listing>;
  onSelect: (id: string) => void;
}) {
  const c: Comparables = data.comps;
  const icon = <Scale className="h-3.5 w-3.5 text-primary" />;
  const title = "Was kosten ähnliche Flächen?";
  if (c.status === "not_rent") {
    return (
      <Section icon={icon} title={title}>
        <Muted>Der Vergleich ist nur für Mietangebote möglich, nicht für Kauf, Ablöse oder Coworking.</Muted>
      </Section>
    );
  }
  if (c.status === "no_area") {
    return (
      <Section icon={icon} title={title}>
        <Muted>Ohne Flächenangabe in der Anzeige ist kein Vergleich möglich.</Muted>
      </Section>
    );
  }
  const scope = `${categoryLabel(c.category)}, ${c.area_min}–${c.area_max} m², gleicher Kiez oder Umkreis ca. ${fmt1(
    (c.radius || 0) / 1000
  )} km`;
  if (c.status === "few" || c.median == null || !c.values) {
    return (
      <Section icon={icon} title={title}>
        <TooFew>
          {c.n === 1 ? "Nur 1 Vergleichsangebot" : `${c.n || "Keine"} Vergleichsangebote`} mit €/m² ({scope}). Ab 5
          zeigen wir Median und Spanne.
        </TooFew>
      </Section>
    );
  }
  const current = (c.current || []).map((id) => byId.get(id)).filter((l): l is Listing => !!l);
  const deal = data.deal;
  return (
    <Section icon={icon} title={title}>
      {deal && (
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={DEAL[deal.verdict].badge}>{DEAL[deal.verdict].label}</Badge>
            <span className="text-xs font-bold">
              {signed(deal.pct)} % zum Median
            </span>
          </div>
          <Muted>{DEAL[deal.verdict].text}</Muted>
        </div>
      )}
      <div className="grid grid-cols-3 gap-2 text-xs">
        <div className="rounded-lg bg-muted/50 p-2">
          <div className="text-[10px] text-muted-foreground">Median</div>
          <div className="font-bold">{fmt1(c.median)} €/m²</div>
        </div>
        <div className="rounded-lg bg-muted/50 p-2">
          <div className="text-[10px] text-muted-foreground">Mittlere Hälfte</div>
          <div className="font-bold">
            {fmt1(c.p25)}–{fmt1(c.p75)} €
          </div>
        </div>
        <div className="rounded-lg bg-muted/50 p-2">
          <div className="text-[10px] text-muted-foreground">Angebote</div>
          <div className="font-bold">{c.n}</div>
        </div>
      </div>
      <RangeDots values={c.values} p25={c.p25!} p75={c.p75!} median={c.median} own={listing.eur_per_sqm} />
      <Muted>
        {scope}. {c.n_current} davon aktuell online, {c.n_earlier} früher oder nicht mehr bestätigt.
        {!deal &&
          listing.eur_per_sqm != null &&
          ((c.n || 0) < 8
            ? " Eine Einordnung des Preises gibt es ab 8 Angeboten."
            : " Die Preise liegen zu weit auseinander, um diesen Preis einzuordnen.")}
        {listing.eur_per_sqm == null && " Diese Anzeige nennt keinen Preis pro m²."}
      </Muted>
      <TimeOnlineText t={c.time_online} what="Diese Angebote" />
      {current.length > 0 && (
        <div>
          <div className="text-[11px] font-semibold">Aktuell online</div>
          <ul className="divide-y text-[11px]">
            {current.map((l) => (
              <li key={l.id}>
                <button
                  type="button"
                  onClick={() => onSelect(l.id)}
                  className="flex w-full items-baseline justify-between gap-3 py-1.5 text-left hover:text-primary"
                >
                  <span className="truncate">{l.title}</span>
                  <span className="shrink-0 tabular-nums">
                    {fmt0(l.area_sqm)} m² · <b>{fmt1(l.eur_per_sqm)} €/m²</b>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(c.earlier || []).length > 0 && (
        <div>
          <div className="text-[11px] font-semibold">Frühere Angebote</div>
          <FactList facts={c.earlier!} />
        </div>
      )}
    </Section>
  );
}

const priceUnit = (kind: ListingInsight["price_kind"]) =>
  kind === "monthly" ? " €/Monat" : kind === "per_sqm" ? " €/m²" : " €";

export function ListingMarket({
  listing,
  byId,
  onSelect,
  children,
}: {
  listing: Listing;
  byId: Map<string, Listing>;
  onSelect: (id: string) => void;
  children?: React.ReactNode;
}) {
  const data = useInsight<ListingInsight>(`listing/${listing.id}`);
  if (data === undefined) {
    return <div className="py-8 text-center text-xs text-muted-foreground">Lade Marktdaten…</div>;
  }
  if (data === null) {
    return (
      <>
        <Section icon={<CalendarClock className="h-3.5 w-3.5 text-primary" />} title="Laufzeit der Anzeige">
          <Muted>
            Erstmals gesehen am {dateDe(listing.first_seen)}. Weitere Marktdaten sind für diese Anzeige noch nicht
            verfügbar.
          </Muted>
        </Section>
        {children}
      </>
    );
  }
  const unit = priceUnit(data.price_kind);
  const price = (v: number) => fmt1(v) + unit;
  const changes = data.prices.slice(1).map((p, i) => ({ ...p, before: data.prices[i].price }));
  return (
    <>
      <Section icon={<CalendarClock className="h-3.5 w-3.5 text-primary" />} title="Laufzeit & Preisverlauf">
        {data.days_online != null ? (
          <p className="text-xs">
            <b>{data.confirmed ? `Seit ${data.days_online === 1 ? "1 Tag" : `${data.days_online} Tagen`} online` : `War mindestens ${daysDe(data.days_online)} online`}</b>{" "}
            <span className="text-muted-foreground">
              ({data.relisted_on ? "wieder eingestellt" : "erstmals gesehen"} am{" "}
              {dateDe(data.relisted_on || data.first_seen)})
            </span>
          </p>
        ) : (
          <p className="text-xs">
            <b>Erstmals gesehen am {dateDe(data.first_seen)}</b>
            <span className="block text-[11px] leading-relaxed text-muted-foreground">
              Die Anzeige kann schon länger online sein: Davor lief keine vollständige Beobachtung.
            </span>
          </p>
        )}
        {data.relisted_on && data.days_online == null && <Muted>Wieder aufgetaucht am {dateDe(data.relisted_on)}.</Muted>}
        {changes.length === 0 ? (
          <Muted>Bisher keine Preisänderung beobachtet.</Muted>
        ) : (
          <>
            {changes.length > 1 && (
              <TimeLine
                step
                label="Preisverlauf"
                format={price}
                end={data.last_seen || data.day}
                points={data.prices.map((p) => ({ on: p.on, v: p.price }))}
              />
            )}
            <ul className="divide-y text-[11px]">
              {[...changes].reverse().map((p, i) => {
                const pct = 100 * (p.price / p.before - 1);
                const Icon = pct < 0 ? TrendingDown : TrendingUp;
                return (
                  <li key={i} className="flex items-baseline justify-between gap-2 py-1.5">
                    <span className="flex items-center gap-1.5">
                      <Icon className={`h-3.5 w-3.5 self-center ${pct < 0 ? "text-emerald-500" : "text-amber-500"}`} />
                      <span>
                        <b>{price(p.price)}</b> <span className="text-muted-foreground">statt {price(p.before)}</span>
                      </span>
                    </span>
                    <span className="shrink-0 text-muted-foreground">
                      {pct > 0 ? "+" : "−"}
                      {fmt1(Math.abs(pct))} % · bemerkt am {dateDe(p.on)}
                    </span>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </Section>

      <ComparablesSection data={data} listing={listing} byId={byId} onSelect={onSelect} />

      {data.n_earlier > 0 && (
        <Section icon={<History className="h-3.5 w-3.5 text-primary" />} title="Frühere Anzeigen dieser Fläche">
          <FactList facts={data.earlier} />
          <Muted>
            Vermutlich dieselbe Fläche, erkannt an Lage, Größe und Preis oder Titel. Häufiges Inserieren kann ein
            Warnzeichen sein oder Spielraum beim Verhandeln bedeuten.
          </Muted>
        </Section>
      )}

      {children}

      <Muted>
        {ASKING} Nebenkosten können teils enthalten sein. Offline heißt nicht vermietet: Anzeigen werden auch
        zurückgezogen oder neu eingestellt. {observed(data.since, data.tracked_days)} Stand {dateDe(data.day)}.
      </Muted>
    </>
  );
}

// ---------------------------------------------------------------- Kiez, Ortsteil, Berlin

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg bg-muted/50 p-2">
      <div className="text-[10px] text-muted-foreground">{label}</div>
      <div className="text-xs font-bold">{value}</div>
      {sub && <div className="text-[10px] text-muted-foreground">{sub}</div>}
    </div>
  );
}

function RegionFigures({ r }: { r: RegionInsight }) {
  const cats = Object.entries(r.eps_by_category).filter(([, s]) => s?.median != null);
  const eps = r.weeks.filter((w) => w.median_eps != null);
  const t = r.time_online;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        <Stat
          label="Aktuell online"
          value={`${fmt0(r.online)} ${r.online === 1 ? "Anzeige" : "Anzeigen"}`}
          sub={`davon ${fmt0(r.online_rent)} zur Miete`}
        />
        <Stat
          label="Median €/m²"
          value={r.eps.median != null ? `${fmt1(r.eps.median)} €` : "–"}
          sub={r.eps.median != null ? `aus ${r.eps.n} Angeboten` : `${r.eps.n || "keine"} mit €/m²`}
        />
        <Stat
          label="Zeit online (Median)"
          value={t.median_days != null ? daysDe(t.median_days) : "–"}
          sub={t.median_days != null ? `aus ${t.n} Anzeigen` : "zu wenig Daten"}
        />
      </div>
      {r.unconfirmed > 0 && (
        <Muted>
          {r.unconfirmed === 1 ? "1 weitere Anzeige wurde" : `${fmt0(r.unconfirmed)} weitere Anzeigen wurden`} seit Tagen
          nicht mehr gefunden und {r.unconfirmed === 1 ? "ist" : "sind"} hier nicht mitgezählt.
        </Muted>
      )}
      {cats.length > 1 && (
        <ul className="space-y-0.5 text-[11px]">
          {cats.map(([c, s]) => (
            <li key={c} className="flex justify-between gap-2">
              <span>{categoryLabel(c)}</span>
              <span className="tabular-nums">
                <b>{fmt1(s!.median)} €/m²</b>{" "}
                <span className="text-muted-foreground">
                  ({fmt1(s!.p25)}–{fmt1(s!.p75)}, {s!.n} Angebote)
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {r.weeks.length > 0 ? (
        <>
          <div className="space-y-1">
            <div className="text-[11px] font-semibold">Anzeigen pro Woche</div>
            <WeekBars weeks={r.weeks} />
          </div>
          {eps.length > 1 && (
            <div className="space-y-1">
              <div className="text-[11px] font-semibold">Median €/m² je Woche</div>
              <TimeLine
                label="Median €/m² je Woche"
                format={(v) => `${fmt1(v)} €/m²`}
                points={eps.map((w) => ({
                  on: w.to,
                  v: w.median_eps!,
                  note: `${w.n_eps} Angebote, ${dateDe(w.to)}`,
                }))}
              />
            </div>
          )}
          <details className="text-[11px]">
            <summary className="cursor-pointer text-muted-foreground hover:text-foreground">Als Tabelle</summary>
            <div className="overflow-x-auto">
              <table className="mt-1 w-full text-right tabular-nums">
                <thead className="text-muted-foreground">
                  <tr>
                    <th className="py-1 text-left font-medium">Woche ab</th>
                    <th className="font-medium">neu</th>
                    <th className="font-medium">offline</th>
                    <th className="font-medium">gesenkt</th>
                    <th className="font-medium">€/m² (n)</th>
                  </tr>
                </thead>
                <tbody>
                  {[...r.weeks].reverse().map((w) => (
                    <tr key={w.from} className="border-t">
                      <td className="py-1 text-left">{dateDe(w.from)}</td>
                      <td>{w.new}</td>
                      <td>{w.gone}</td>
                      <td>{w.cuts}</td>
                      <td>
                        {w.median_eps != null ? fmt1(w.median_eps) : "–"} ({w.n_eps})
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
          <Muted>
            {(() => {
              const cuts = r.weeks.reduce((s, w) => s + w.cuts, 0);
              return `${cuts === 1 ? "1 Preissenkung" : `${cuts} Preissenkungen`} in ${r.weeks.length} Wochen.`;
            })()}
          </Muted>
        </>
      ) : (
        <TooFew>
          Neue, verschwundene und gesenkte Angebote pro Woche zeigen wir ab 2 vollständig beobachteten Wochen.
        </TooFew>
      )}
    </div>
  );
}

/** Trend figures of a Kiez together with its Ortsteil; either may be missing. */
export function RegionTrend({
  kiezId,
  district,
  berlin = false,
  inset = false,
}: {
  kiezId?: string | null;
  district?: string | null;
  berlin?: boolean;
  /** the surrounding view already carries the general notes */
  inset?: boolean;
}) {
  const kiez = useInsight<RegionInsight>(kiezId ? `kiez/${kiezId}` : null);
  const area = useInsight<RegionInsight>(berlin ? "ortsteil/_berlin" : district ? districtPath(district) : null);
  if (kiez === undefined || area === undefined) return <Muted>Lade Marktdaten…</Muted>;
  const any = kiez || area;
  if (!any) return <Muted>Marktdaten sind hier noch nicht verfügbar.</Muted>;
  return (
    <div className="space-y-4">
      {kiez && (
        <div className="space-y-2">
          <div className="text-xs font-bold">Kiez {kiez.name}</div>
          <RegionFigures r={kiez} />
        </div>
      )}
      {area && (
        <div className="space-y-2">
          <div className="text-xs font-bold">{berlin ? "Ganz Berlin" : `Ortsteil ${area.name}`}</div>
          <RegionFigures r={area} />
        </div>
      )}
      <Muted>
        {!inset && `${ASKING} ${observed(any.since, any.tracked_days)} `}Zeit online gibt es ab 28 Tagen Beobachtung und 10 beendeten
        Anzeigen. Viele Anzeigen nennen nur die Gegend, die Zuordnung zum Kiez ist dann ungefähr.
        {!inset && ` Stand ${dateDe(any.day)}.`}
      </Muted>
    </div>
  );
}

export function RegionSection(props: { kiezId?: string | null; district?: string | null }) {
  return (
    <Section icon={<LineChart className="h-3.5 w-3.5 text-primary" />} title="Markt in der Umgebung">
      <RegionTrend {...props} inset />
    </Section>
  );
}

export function NotableList() {
  const d = useInsight<NotableOffers>("notable");
  if (d === undefined) return <Muted>Lade Marktdaten…</Muted>;
  if (d === null) return <Muted>Marktdaten sind noch nicht verfügbar.</Muted>;
  if (!d.offers.length) {
    return (
      <TooFew>
        Hier erscheinen frühere Angebote, die deutlich unter vergleichbaren Flächen lagen und innerhalb von{" "}
        {d.max_days} Tagen offline waren, sobald mindestens 5 davon durchgehend beobachtet wurden (bisher {d.n}).
      </TooFew>
    );
  }
  return (
    <div className="space-y-1">
      <ul className="divide-y text-[11px]">
        {d.offers.map((f, i) => (
          <li key={i} className="flex flex-wrap items-baseline justify-between gap-x-3 py-1.5">
            <span>
              {categoryLabel(f.category)} · {fmt0(f.area)} m² · <b>{fmt1(f.eps)} €/m²</b>{" "}
              <span className="text-emerald-600 dark:text-emerald-400">
                {signed(f.pct)} % zum Median aus {f.n}
              </span>
            </span>
            <span className="text-muted-foreground">
              {f.kiez || f.district} · offline seit {dateDe(f.gone_on)}, war {daysDe(f.days ?? 0)} online
            </span>
          </li>
        ))}
      </ul>
      <Muted>Offline heißt nicht vermietet. {ASKING}</Muted>
    </div>
  );
}

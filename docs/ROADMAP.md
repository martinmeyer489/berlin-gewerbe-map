# Roadmap: more offers, durable history, regular runs, market insights

Written 2026-12-10. This plan is based on the code and data as they stood on that day.

## Where we are (facts, not guesses)

| Area | State today | Problem |
|---|---|---|
| Supply | 1 499 ads: 1 472 Kleinanzeigen, 20 Gewobag, 7 WBM, 0 GESOBAU. Of the 925 `rent` ads, only 611 have a usable €/m² | 98 % comes from one portal. degewo was rated "do first" in `LISTING_SOURCES.md` but is still not built. HOWOGE, Stadt und Land and berlinovo are missing too |
| Crawl depth | Kleinanzeigen serves about 50 pages per query. The subcategory crawl stops at 15 pages | Every search that hits the cap loses its long tail |
| Storage | `scrape.py` rewrites `data/listings.json`. Ads that are gone get **deleted** (every row has `last_seen = 2026-11-29`) | No history at all: we can't see a price change, time on market or a past offer |
| D1 | `berlin-gewerbe` was synced once (2026-11-29: 1 499 listings, 1 `scrape_runs` row). The token is in the shared secret store | One snapshot only, so no usable history yet |
| Git | 1 499 `data/assess/*.json` files plus `listings.json` are committed on every refresh | Git is being used as a database by accident (but this gives a small history we can backfill from) |
| Schedule | No cron job or systemd timer. Only two scrapes ever ran (2026-11-20, 2026-11-29) | The data goes stale, and history can only build up if the scraper runs often |

## Principle

**Store every observation, then compute everything else from it.** A scrape
records what was online at that moment. The map, benchmarks and insights are
all views built from those observations.

---

## Phase 1: Store history (do this first, everything else depends on it)

> Built 2026-12-20 in `store.py` (see "History store" in `OPERATIONS.md`). Differences from the sketch
> below: ads keep their existing ids, and `observations` only gets a row when something changed.

**Cloudflare D1 (`berlin-gewerbe`) is the system of record** (owner decision 2026-12-10: no
local data store). Access is through the REST API with stdlib `urllib`; in-memory `sqlite3` is for
unit tests only. `data/*.json` files are exports for the static site.

```
runs          (run_id, started_at, finished_at, source, pages, n_seen, n_new, n_gone, status, error)
listings      (listing_id PK "<source>:<id>", source, url, first_seen, last_seen,
               gone_on NULL, address, lat, lon, plz, district, kiez_plr_id,
               listing_type, space_category, objektart, etage, title, description, image)
observations  (listing_id, run_id, price_eur, price_raw, area_sqm, eur_per_sqm,
               negotiable, nebenkosten_raw, provision_raw, content_hash)   -- one row per sighting
events        (listing_id, on_date, kind, old, new)   -- new | price_drop | price_rise | gone | relisted | edited
properties    (property_id, lat, lon, address, area_bucket)   -- a physical unit across ads and years
listing_property (listing_id, property_id)
```

- When a scrape no longer sees an ad, set `gone_on`. **Never delete a row.**
- Only write an `observations` row when `content_hash` changes, plus a daily
  "still online" heartbeat in `listings.last_seen`. This keeps the database small.
- **Raw archive**: save every list or detail page as gzip in the R2 bucket
  `berlin-gewerbe-raw` under `<source>/<date>/…` (kept 90 days). If a parser
  breaks or we want a new field later, we can re-parse the old pages instead of
  losing them.
- `properties` links listings to the same physical space. We already have the
  matching logic in `dedupe.py` (≤ 38 m, ±7 % area). Run it over **time** as well as
  across sources. That gives us relisting and turnover detection.
- `listings.json`, `assess_summary.json` and the rest become **exports** built from
  the database. The frontend doesn't change.
- **Backfill**: replay the 6 git revisions of `data/listings.json` into the database,
  so history starts in November and not today.
- **Stop committing generated data to git.** Export all D1 tables weekly to R2
  (`backups/<date>/`); D1 Time Travel covers short-term restores. Keep git for code only.

Tests: a `test_store.py` covering upsert, gone/relisted, price events and idempotent re-runs.

## Phase 2: Regular runs

A systemd user timer, or cron, with `flock` so two runs never overlap:

| Job | How often | Cost |
|---|---|---|
| Kleinanzeigen list pages + detail pages for **new** ads only | daily 04:xx | ~150 list pages + about 50–100 details ≈ 10 min |
| State landlord adapters | daily | seconds |
| `normalize → enrich → assess → export` | after each scrape (incremental: new or changed ads only) | minutes |
| Kieze / MSS / BRW / StEP WFS | monthly | cached |
| OSM extract (`osm/berlin.gpkg`) | quarterly | 310 MB, check disk first |

Operational guards:
- A `runs` row for each source, with status and error.
- **Sanity alarm**: if a source returns less than 60 % of its 7-day median count,
  treat that as a parser break, not a market crash. Don't mark ads as gone in that
  case, and send an alert. Without this check, one broken run would make every ad
  look "gone".
- A push notification or email with a short daily summary: new / gone / price drops.
- `assess.py` only for new or changed ads, so daily runs stay cheap on the 3.8 GB host.

## Phase 3: More offers

Sorted by value ÷ effort ÷ legal risk. For each source, check robots.txt and the ToS first, then build one adapter in `sources/`.

1. **Get past the Kleinanzeigen depth cap.** Split queries until each one is below
   the ~50-page limit. Use subcategory × **price bands** (e.g. 0–800, 800–1 500,
   1 500–3 000, 3 000+ €), or subcategory × district location ID. We keep the
   1.5 s delay. This is likely the biggest gain for the least work.
2. **Finish the state landlords**: degewo (OpenImmo exposés), HOWOGE, Stadt und Land,
   berlinovo, plus a GESOBAU parser fix (it returns 0 today). Ads are commission-free
   and have exact addresses, so the quality is high. Ask each company's `gewerbe@` for
   an OpenImmo feed. One OpenImmo parser can cover all of them.
3. **Public and nonprofit commercial space**: BIM (Berliner Immobilienmanagement),
   GSG/Gewerbehöfe, the district Wirtschaftsförderungen, the Steglitz-Zehlendorf
   vacancy platform, and Zwischennutzung (interim-use) programmes. These are
   often not on any portal, and they suit cafés, pop-ups and workshops.
4. **Brokers with open listing pages** (Engel & Völkers Commercial, von Poll Commercial,
   local Gewerbemakler): useful for halls and offices. Only scrape where the ToS allows it.
5. **ImmoScout24 / Immowelt only through official API or partner access.** Apply.
   Scraping stays forbidden (see AGENTS.md).
6. **User submissions**: a small "report a space" form, for landlords and for empty
   shop windows people see. Moderated, stored in the same `listings` table with
   `source='community'`.

Target: from ~1 500 to 2 500+ unique ads, with the non-Kleinanzeigen share at 10 % or more.
Track it per source in `runs`.

## Phase 4: Insights from the past ("what was a good offer?")

> Built 2026-12-20 in `insights.py` and the "Markt" tab, Kiez/Ortsteil "Markt" dialog and saved searches
> (thresholds: "Market insights" in `OPERATIONS.md`). Figures over time stay hidden until enough complete
> daily runs exist. Open: deal score adjusted for foot traffic and zoning, and its check against history;
> heatmap layers for absorption and vacancy; filter for the past-offers view; alerts by email or push
> (saved searches only count what is new when the visitor comes back).

Once the data comes in daily, these become possible (most need about 4–8 weeks of history):

**Per listing (inspector)**
- *Days online* and *price history* (sparkline). Badge for "price reduced by 12 %".
- **Comparable past offers**: similar spaces (same Kiez or 1 km, same category, ±30 % area)
  in the last 6–12 months, with their €/m² range and how long they stayed online.
  Example: "Like this ad: 8 past offers, 14–19 €/m², gone after a median of 11 days."
- **Deal score**: €/m² against the Kiez/category median, adjusted for foot traffic and
  zoning. We can check it against history afterwards: did ads we rated as deals
  disappear faster?
- **Address history**: "This unit has been advertised 3 times in 18 months." High
  turnover is a warning sign for a location. A unit that stays empty a long time
  can be a negotiating chip.

**Per Kiez / district (heatmap layers + Kiez profile)**
- Supply over time: new ads per month, active stock.
- Median asking €/m² per quarter, and its trend.
- **Absorption speed**: median days online. Fast means demand is high.
- Price-cut rate: the share of ads reduced before they disappear.
- Long-term vacancy hotspots: properties advertised again and again.

**"Best past offers" archive**
- A view of gone ads ranked by deal score × how quickly they went. This shows
  founders what a good offer in their Kiez looks like and which price is realistic.

**Alerts (makes the site useful week after week)**
- Saved searches (Kiez, category, max €/m², min café score, …) → email or push for
  new matching ads and for price drops. This is the main reason a founder would
  come back.

**Be honest in the UI**: when an ad disappears, we don't know it was *rented*. It
might have been withdrawn or reposted. Label it "offline after N days", not "rented".
Asking rents are not contract rents. Keep the disclaimers, the same as for the zoning check.

## Order and effort

| Step | Effort | Unlocks |
|---|---|---|
| 1. D1 history store + gone/events + git backfill + JSON export | 1–2 days | all history |
| 2. Timer + sanity alarm + daily summary | ½ day | data builds up from now on |
| 3a. Kleinanzeigen query splitting | ½ day | biggest jump in supply |
| 3b. degewo + HOWOGE + Stadt und Land + GESOBAU fix | 1–2 days | quality, commission-free |
| 4a. Days online, price history, address history in inspector | 1 day | first visible history features |
| 4b. Kiez time series + absorption heatmap | 1–2 days | (needs ≥ 4 weeks of data) |
| 4c. Comparable past offers + deal score | 1–2 days | (needs ≥ 6–8 weeks) |
| 4d. Saved-search alerts | 2 days | users come back |

Start steps 1 and 2 **now**. Every day without them is history we can't recover.

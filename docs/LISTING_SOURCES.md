# Listing sources: status, terms and contacts

Checked 2026-12-20 by reading each site's robots.txt and Impressum / terms of use.
**Before building any scraper, read both**, keep request rates low (1.5 s or more between
requests), and prefer a feed. This is a reading of the published terms, not legal advice.

## Two running sources forbid scraping

Owner decision 2026-12-20: both keep running at a slow pace, as a personal project. Asking for
consent remains the clean solution, above all before the site is promoted publicly.

- **Kleinanzeigen** (about 98 % of the ads). The terms of use forbid "Crawler, Spider, Scraper oder
  andere automatisierte Mechanismen" without express written consent
  (https://themen.kleinanzeigen.de/nutzungsbedingungen/). robots.txt also disallows the
  path `scrape.py` uses (`/*/anzeige:angebote`), every price filter (`/*/preis:*`) and
  result pages 6 to 59. The planned price-band query planner was therefore **not** built.
  `KLEINANZEIGEN_PAUSED=1` switches the crawl off. Cleaner: ask for consent or a partner/API arrangement.
- **WBM** (7 ads). The Impressum forbids automated queries (Skripte, Bots, Crawler) and reuse in other
  databases. To switch it off, remove it from `ADAPTERS`
  in `sources/state_landlords.py`.

## In use

| Source | Offers 2026-12-20 | Access | Terms |
|---|---|---|---|
| **GSG Berlin** (Gewerbehöfe), `sources/gsg.py` | 140, all with address, m², €/m² | One static page, gsg.de/immobiliensuche/ | robots.txt allows it; Impressum has no clause on it |
| **Gewobag**, `sources/state_landlords.py` | 36 (two pages; the adapter used to read only the first) | HTML search `objekttyp[]=buero_praxen` | robots.txt allows it; Impressum has no clause on it |
| **BIM** (State of Berlin), `sources/bim.py` | 15, no rents published | One static page | No robots.txt; Impressum has no clause on it |
| **Kleinanzeigen**, **WBM** | not measured | | Forbidden, see above |

A missing clause is not permission. A short email to GSG, Gewobag and BIM would settle it.

## Not used: the terms forbid it

Ask these for written consent or an OpenImmo feed. One OpenImmo parser could serve several of them.

| Source | What is there | Why not | Contact |
|---|---|---|---|
| **HOWOGE** | Static table, 41 units (3 of them in Panketal, outside Berlin) | robots.txt allows the page, but the Impressum permits only private, non-commercial copying and forbids republication. Parser ready in `sources/howoge.py`, not registered | howoge.de/impressum.html |
| **degewo** | Commercial search, 41 results | Legal notice forbids bots and reuse in other databases | degewo.de/rechtliche-hinweise |
| **GESOBAU** | About 17 units on 3 pages. The old parser returned 0 because the **markup changed**, not for lack of offers | Impressum forbids bots and reuse. Parser not fixed, adapter removed | gesobau.de/impressum/ |
| **Stadt und Land** | No list on the commercial page, only contacts per district | Impressum forbids bots and reuse | stadtundland.de/mieten/gewerbeimmobilien |
| **berlinovo** | Search showed 0 results | Impressum forbids electronic processing and use on other websites | berlinovo.de/de/gewerbe/suche-gewerbe |
| **Engel & Völkers Commercial** | Large broker inventory | Terms of use 7.2 forbid any automated extraction | engelvoelkers.com/de/de/nutzungsbedingungen |
| **Becker & Kries** | Own commercial offers page | Impressum forbids use or reproduction of content | beckerundkries.de/impressum/ |
| **BLC Immoportal** (Berlin Partner) | Commercial property portal | Use of texts needs prior consent. Listing pages not examined | businesslocationcenter.de/immoportal/ |
| **Kultur Räume Berlin** | Subsidised studios and rehearsal rooms for artists | Copies for private use only | kulturraeume.berlin/impressum/ |
| **ImmoScout24, Immowelt** | Largest inventory | Scraping forbidden. Official API or partnership only | |

## Not used: other reasons

| Source | Reason |
|---|---|
| **von Poll Commercial Berlin** (von-poll.com/de/immobilienmakler/berlin-commercial) | No prohibition found, but the cards give only a postcode, no area, and mix rent, sale and Brandenburg. About 35 exposé pages would be needed for offers without an exact position. Possible later |
| **WISTA** (Adlershof and other sites) | No unit list, only contacts (immobilien@wista.de). Reuse beyond copyright limits needs consent |
| **Sirius Business Parks** | Berlin page describes products, no unit list |
| **officefirst** | Only the home page was looked at; no unit list there |
| **leerstandsmelder.de** | JavaScript app with citizen reports of vacant buildings, not offers to let. Data and terms not examined |
| **District vacancy platforms** | No public list found. Steglitz-Zehlendorf: ask the Wirtschaftsförderung |
| **Interim use (Zwischennutzung)** | visitBerlin is to become the city's coordination office (district press release, 2026-03-30). No list yet: ask them for a data export |
| **Aggregators** (immosuchmaschine.de, Trovit, immobilo.de, meinestadt.de) | Third-party content, heavy duplication. Terms not checked |

## Crawl status (for the history store)

`sources.common.CRAWL_STATUS` holds `{source: {"status", "count", "reason"}}` after a crawl.
Mark ads as gone **only** when the status is `complete`:

| Status | Meaning |
|---|---|
| `complete` | Every offer the source lists was read (0 is possible) |
| `partial` | Capped, a page failed, or limited by flags |
| `failed` | Nothing usable: network error, block or changed markup |
| `skipped`, or no entry | Not crawled in this run |

GSG and BIM print their own totals, and the adapters compare against them. The unfiltered
Kleinanzeigen crawl reports `partial` whenever it reaches page 50.

## Engineering implications

- **Dedupe across sources is mandatory** once there is more than one: match on
  rounded position (~30 m) + area (±5 %) + rent (±5 %); keep a `sources[]`
  list per listing rather than separate rows.
- Adapters return the same dict shape with `id` = `"<source>_<id>"`. Register them in
  `ADAPTERS` and add the label to `LANDLORDS` in `sources/common.py`.
- Units of one landlord are never merged with each other: a Gewerbehof often has several
  units of similar size and price in one building.
- State landlords publish OpenImmo; one OpenImmo parser would cover several
  of them if they agree to provide the feed.

## Sources consulted (2026-11-20)

- degewo listings & exposés: https://degewo.de/immosuche/details/die-gelegenheit-kleine-gewerbeflaeche-in-einem-seniorenwohnhaus/pdf
- Engel & Völkers Berlin industrial rentals: https://www.engelvoelkers.com/de/en/properties/com/rent/industry/berlin
- Immowelt Berlin commercial: https://www.immowelt.de/gewerbeimmobilien/berlin
- immosuchmaschine.de Berlin commercial rentals: https://www.immosuchmaschine.de/g/10115-berlin/gewerbeimmobilien-mieten
- immobilo.de Berlin retail: https://www.immobilo.de/mieten/einzelhandel/berlin
- Trovit commercial rentals: https://de.trovit.com/immobilien/mieten-gewerbe/80
- Steglitz-Zehlendorf vacancy platform: https://www.entwicklungsstadt.de/leere-schaufenster-neue-ideen-wie-steglitz-zehlendorf-gegen-gewerbeleerstand-vorgehen-will/
- Senate 10-point plan / Zentrengipfel: https://www.berlin.de/sen/web/presse/pressemitteilungen/2025/pressemitteilung.1577337.php
- Berlin commercial land (BLC/Senate): https://www.berlin.de/sen/wirtschaft/gruenden-und-foerdern/der-richtige-standort/gewerbegrundstuecke/artikel.105475.php

# Additional listing sources — assessment

Today the map has one source, Kleinanzeigen (≈1 270 ads, ~770 real rentals once
coworking, sales and virtual offices are filtered out). Candidates for more
supply, ranked by value ÷ effort ÷ legal risk. **Before building any scraper:
read the site's ToS and robots.txt**, keep request rates low, and prefer feeds or
APIs where they exist.

| # | Source | What it adds | Access | Risk / notes | Verdict |
|---|---|---|---|---|---|
| 1 | **degewo** – immosuche.degewo.de | Ground-floor shops/offices owned by the state housing company; exact address, m², rent | HTML search + OpenImmo exposé PDFs (`/uploads/tx_openimmo/…`) | Landlord-direct, high quality, low volume (dozens) | **Do first** |
| 2 | **Other state-owned landlords** – Gewobag, HOWOGE, WBM, Stadt und Land, Gesobau, berlinovo | Same kind of Kiez retail units (together they hold several thousand commercial units) | Each has its own "Gewerbe" pages; formats vary | Not verified in search — check each site's Gewerbe section; contact `gewerbe@…` for a feed | **Do next** (one adapter each) |
| 3 | **Commercial brokers** – Engel & Völkers Commercial, von Poll Commercial | Larger offices, halls, retail (E&V: ~200 industrial rentals in Berlin) | Structured listing pages | Broker ToS; moderate volume; mostly overlaps with IS24 | Good for halls/offices |
| 4 | **Aggregators** – immosuchmaschine.de (≈6 500 "Gewerbe mieten Berlin"), Trovit, immobilo.de, meinestadt.de | Breadth: mirrors of many portals | Search result pages, link out to the original | Heavy duplication; content is third-party; anti-bot likely | Only with good dedupe |
| 5 | **ImmoScout24 Gewerbe / Immowelt Gewerbe** | The largest commercial inventory in Germany | IS24 has an official API for partners; scraping is prohibited by ToS and blocked technically | Legal + technical risk | **Only via official API/partnership** |
| 6 | **Public vacancy initiatives** – Steglitz-Zehlendorf vacancy platform (2-year pilot), Senate "coordination office for vacant premises" (10-point plan), district Wirtschaftsförderung | Vacant ground floors for interim use (Zwischennutzung) — often not on portals at all | Mostly forms/contacts, no API yet | Data quality unclear; very relevant for pop-ups/cafés | Watch; ask for data exports |

## Engineering implications

- **Dedupe across sources is mandatory** once there is more than one: match on
  rounded position (~30 m) + area (±5 %) + rent (±5 %); keep a `sources[]`
  list per listing rather than separate rows.
- Generalise `scrape.py` into per-source adapters returning the same dict
  shape (`id` becomes `"<source>:<id>"`); `normalize.py`, `enrich.py`,
  `assess.py` and `store.py` then work unchanged. Each adapter also reports a
  crawl status ("THE CRAWLER CONTRACT" in `store.py`).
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

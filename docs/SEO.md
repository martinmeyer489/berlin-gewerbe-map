# Search engines: pages, keywords, rules

`seo.py` (stdlib only) turns the exported data into static German pages. The map keeps its state in
the URL fragment, so to a search engine the app is a single page; these pages carry the searchable facts.
Every number is an aggregate of our own data or a fact with a linked source. No ad texts, photos or
contact data, and no page per listing.

## Pages

| Path | For searches like | Why it exists |
|---|---|---|
| `/gewerbemieten-berlin` | gewerbemietspiegel berlin (2025, ihk), gewerbemiete berlin (durchschnitt) | Best chance: results are mostly old PDFs, news and residential rents; the newest IHK guide we found is from 2014 |
| `/gewerbemieten-berlin/<stadtteil>` | gewerbemiete + mitte / charlottenburg / kreuzberg / prenzlauer berg …; second: laden, gewerberaum, praxisräume, atelier, werkstatt mieten + Stadtteil | Own figures per district. For "mieten" searches the portals dominate, so don't expect much there |
| `/landeseigene-gewerbeflaechen-berlin` | howoge / degewo / gewobag gewerbe mieten | We found no overview of the state-owned landlords |
| `/nutzungsaenderung-berlin` | nutzungsänderung (gewerbe) berlin, + formular, antrag, bauantrag | Fits the map's suitability check |

Not built: "cafe mieten berlin", "kleines cafe mieten berlin". We have no figures for cafés alone, and a
page without its own data would be filler. The guide links to the map set to café instead.

Keywords come from Google autocomplete (December 2026). **We have no search volumes.**

### Once volumes are available

Look up (Search Console after 4 to 8 weeks, or Keyword Planner):

1. "gewerbemietspiegel berlin" against "gewerbemiete berlin" and "gewerbemieten berlin": the winner leads the title.
2. "gewerbemiete <stadtteil>" for every district: is there demand outside the centre? Otherwise raise `ENTER_N`.
3. "laden / büro / praxisräume / werkstatt mieten <stadtteil>": a page per type and district only if there is
   demand **and** at least `ENTER_N` ads in that cell.
4. "nutzungsänderung berlin kosten / formular / dauer": which section of the guide to extend.
5. "<landlord> gewerbe" for each landlord, and "cafe mieten berlin".
6. In Search Console: pages with many impressions and few clicks need a better title or description.

## Rules for the numbers (constants at the top of `seo.py`)

- A district gets a page from `ENTER_N` = 20 rent ads with a usable €/m². It loses it below `LEAVE_N` = 14
  for `GRACE_DAYS` = 14 days, or at once below `FLOOR_N` = 8, so pages don't flicker. Removed pages return 404.
- A median needs `MIN_CELL` = 5 ads, otherwise "–". Below `MIN_BERLIN` = 100 ads `seo.py` aborts.
- Counted: `rent` ads seen in the last `MAX_AGE_DAYS` = 30 days, 3 to 100 €/m², from 10 m².
  "Online" means seen in the last `SUPPLY_DAYS` = 3 days.
- If one direct landlord has 25 % or more of a district's sample, the page says so (Kreuzberg: GSG).
- Districts are the 23 boroughs from before 2001, because people search for them. An ad is assigned by its
  position (Kiez → `data/kiez_ortsteil.json`), not by the place name in the ad. Rebuild that file with
  `build_ortsteile.py` only when Berlin changes its Planungsräume.

State on 2026-12-20: 949 ads, 18 district pages. Without a page: Pankow 16, Köpenick 13,
Hohenschönhausen 13, Weißensee 11, Zehlendorf 7 (listed in the overview table only).

## How it works

- `python3 seo.py` writes `seo_out/releases/<stamp>/` and then switches the symlink `seo_out/current`, so a
  failed run leaves the old pages online. `seo_out/` is git-ignored.
- `seo_out/state.json` remembers the districts and a content hash per page. `lastmod` in the sitemap changes
  only when the content does. Don't delete the file.
- `web/public/site.json` is the one setting for the address (`base_url`), shared by `seo.py` and the homepage.
- The guide is `seo_pages/nutzungsaenderung.html`, written by hand. Landlord facts are in `seo.py`.
  Both show the date they were checked: re-read every source before changing a date. Check them at least
  twice a year and whenever the BauO Bln changes.
- The links to service.berlin.de in the guide were found by search only: the site refuses automated requests.
  Click them by hand when checking.
- robots.txt blocks `/data/assess/`. The rest of `/data/` stays crawlable, because the map needs it to
  render, but Caddy sends `X-Robots-Tag: noindex`.

## Impressum and Datenschutz

Not published: the owner's details are missing. See `legal/README.md`. Templates are in
`legal/*.example.html`; the filled-in files are git-ignored.

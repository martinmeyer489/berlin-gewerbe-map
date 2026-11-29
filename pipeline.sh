#!/usr/bin/env bash
# Full refresh: scrape -> OSM enrichment -> zoning assessment -> Cloudflare D1.
#   ./pipeline.sh              # everything (D1 step skipped if CF_API_TOKEN unset)
#   ./pipeline.sh --no-scrape  # re-run enrichment/assessment on existing listings
set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" != "--no-scrape" ]]; then
  python3 scrape.py                       # incremental; normalizes too
fi

if [[ -f osm/berlin.gpkg || -f data/layers/transit.geojson ]]; then
  python3 enrich.py                       # POI layers + foot-traffic & café proximity
else
  echo "osm/berlin.gpkg and data/layers/ missing - skipping enrich (see osm/README)" >&2
fi

python3 build_kieze.py                    # 542 Berlin Kieze + MSS + BRW 2026 + StEP Zentren
python3 assess.py                         # FNP/B-Plan + ALKIS + 4-pillar Founder scoring

if [[ -n "${CF_API_TOKEN:-}" || -s "$HOME/.config/berlin-gewerbe/cf-api-token" ]]; then
  python3 sync_d1.py                      # upsert into Cloudflare D1
else
  echo "no Cloudflare token - skipping D1 sync (see README)" >&2
fi

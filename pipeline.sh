#!/usr/bin/env bash
# Full refresh: scrape -> D1 history + export -> OSM enrichment -> zoning assessment -> D1 -> insights.
#   agent-secret exec CLOUDFLARE_API_TOKEN -- ./pipeline.sh
#   ./pipeline.sh --no-scrape  # re-run enrichment/assessment on existing listings
#   ./pipeline.sh --state-only # landlords only, Kleinanzeigen paused: its ads stay, marked stale
#   ./pipeline.sh --no-store   # without Cloudflare: no history, files only
# Exit code 10: everything was refreshed, but a source failed or looks suspect, or seo.py failed.
set -euo pipefail
cd "$(dirname "$0")"

scrape=1 store=1 opts=()
for arg in "$@"; do
  case "$arg" in
    --no-scrape) scrape=0 ;;
    --no-store)  store=0; opts+=(--no-store) ;;
    --state-only) opts+=(--state-only) ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

warn=0
if (( scrape )); then
  python3 scrape.py "${opts[@]}" || warn=$?   # incremental; records history, exports listings.json
  if (( warn != 0 && warn != 10 )); then exit "$warn"; fi
fi

if [[ -f osm/berlin.gpkg || -f data/layers/transit.geojson ]]; then
  python3 enrich.py                       # POI layers + foot-traffic & café proximity
else
  echo "osm/berlin.gpkg and data/layers/ missing - skipping enrich (see osm/README)" >&2
fi

python3 build_kieze.py                    # 542 Berlin Kieze + MSS + BRW 2026 + StEP Zentren
python3 assess.py                         # FNP/B-Plan + ALKIS + 4-pillar Founder scoring
python3 seo.py || { echo "WARNING: seo.py failed, the previous search-engine pages stay online" >&2; warn=10; }

if (( store )); then
  python3 store.py ingest-enriched        # latest scores into D1 (fails loudly without a token)
  # market insights are an extra: without them the map still works, so only warn
  python3 insights.py || echo "WARNING: insights.py failed, data/insights/ keeps its last state" >&2
fi
exit "$warn"

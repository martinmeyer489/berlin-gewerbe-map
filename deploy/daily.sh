#!/usr/bin/env bash
# Scheduled refresh, run by the systemd user timer (deploy/systemd/).
#   deploy/daily.sh                # daily: scrape -> D1 history -> enrich/assess -> export -> Telegram summary
#   deploy/daily.sh --refresh-geo  # monthly: also drop the Kieze/planning WFS caches so they are re-fetched
# A lock makes sure two runs never overlap. Logs go to data/logs/ (git-ignored).
set -uo pipefail
cd "$(dirname "$0")/.."

mkdir -p data/logs
LOG="data/logs/run-$(date +%F).log"
exec 9>data/logs/.lock
if ! flock -n 9; then
  echo "$(date -Is) another run is active - skipping" >>"$LOG"; exit 0
fi
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start $* ==="

# Skip when the shared host is short on disk (another agent's build can fill it).
free_mb=$(df -Pm . | awk 'NR==2{print $4}')
if (( free_mb < 800 )); then
  python3 notify.py "Gewerbe-Map: run skipped, only ${free_mb} MB disk free"
  echo "abort: ${free_mb} MB free"; exit 1
fi

if [[ "${1:-}" == "--refresh-geo" ]]; then
  rm -rf data/cache/kieze data/cache/planning
fi

# Cloudflare D1 (history store) + R2 (raw pages, backups) are the system of record;
# the token comes from the shared secret store and only lives in this process env.
CF="agent-secret exec CLOUDFLARE_API_TOKEN --"

# pipeline exit codes: 0 ok | 10 map refreshed, but a source failed or looks suspect |
# 3 D1 unreachable, crawl kept in data/pending/ | anything else: a step crashed.
# The summary below reports every one of them; systemd shows non-zero runs as failed.
status=0
# PIPELINE_ARGS=--state-only pauses Kleinanzeigen (set it in the systemd unit)
$CF ./pipeline.sh ${PIPELINE_ARGS:-} || status=$?
if [[ "$(date +%u)" == "7" ]]; then
  # weekly JSONL.gz export of all D1 tables to R2
  $CF python3 store.py backup || python3 notify.py "Gewerbe-Map: weekly D1 backup to R2 failed" || true
fi
find data/logs -name 'run-*.log' -mtime +60 -delete

$CF python3 daily_summary.py --exit-status "$status" | python3 notify.py --stdin || true
echo "=== $(date -Is) end status=$status ==="
exit "$status"

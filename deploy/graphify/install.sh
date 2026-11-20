#!/usr/bin/env bash
# (Re)create the shared Graphify setup on this host — idempotent.
set -euo pipefail
cd "$(dirname "$0")"
docker build -q --network host -t graphify-runtime:0.9.113 . >/dev/null
install -m 755 graphify-python "$HOME/.local/bin/graphify-python"
printf '#!%s\n%s\n' "$HOME/.local/bin/graphify-python" "# Shared Graphify CLI (Docker-backed) — docs: ~/GRAPHIFY.md
import sys
from graphify.__main__ import main
if __name__ == '__main__':
    sys.argv[0] = 'graphify'
    sys.exit(main())" > "$HOME/.local/bin/graphify"
chmod 755 "$HOME/.local/bin/graphify"
cp README.md "$HOME/GRAPHIFY.md"
# register the skill with every agent on this host
(cd "$HOME" && for p in claude opencode devin antigravity agents; do graphify install --platform "$p" >/dev/null; done)
POINTER='## Code knowledge graph
Graphify is installed for all agents (Docker-backed) — see ~/GRAPHIFY.md. In a repo, run
`graphify update .` once, then prefer `graphify query "<question>"`, `graphify explain X`
and `graphify-out/GRAPH_REPORT.md` over grepping. Never pip/uv-install graphify.'
for f in "$HOME/.claude/CLAUDE.md" "$HOME/.config/opencode/AGENTS.md"; do
  grep -q "^## Code knowledge graph" "$f" 2>/dev/null || printf '\n%s\n' "$POINTER" >> "$f"
done
graphify --version

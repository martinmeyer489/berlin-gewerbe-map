# Shared Graphify on this host

[Graphify](https://github.com/Graphify-Labs/graphify) maps a codebase into a knowledge
graph that agents **query instead of grepping**. Code is parsed locally with tree-sitter
(no LLM, nothing leaves the machine). Installed once for every CLI agent, in Docker:

| Piece | What |
|---|---|
| `graphify-runtime:0.9.113` | Docker image, `graphifyy[mcp,leiden,sql]==0.9.113`, `GRAPHIFY_BACKEND=none` (code-only) |
| `~/.local/bin/graphify-python` | a "python with graphify": runs the image as you, `$HOME`/`$PWD` mounted at the same paths |
| `~/.local/bin/graphify` | normal console script whose shebang is that shim (what the `/graphify` skill expects) |
| skills | Claude Code `~/.claude/skills`, opencode `~/.config/opencode/skills` (+ plugin), Devin `~/.config/devin/skills`, Antigravity `~/.gemini/config/skills`, generic `~/.agents/skills` |

## Use it in any project

    graphify update .                      # build/refresh graphify-out/ (code only, seconds)
    graphify query "how is X computed?"    # scoped subgraph for a question
    graphify explain "SomeFunction"        # node + its connections (with file:line)
    graphify path "A" "B" --undirected     # how two things connect
    graphify hook install                  # rebuild automatically on commit/checkout/merge

Agents: type `/graphify .` (Claude Code etc.) or just run the commands above. Read
`graphify-out/GRAPH_REPORT.md` for the architecture overview. Add `graphify-out/` to
`.gitignore` unless the team wants the graph committed, and use `.graphifyignore` for data dirs.

## Notes
- Docs/PDF/image extraction needs an LLM backend. It is off by default (`GRAPHIFY_BACKEND=none`).
  Opt in per run by exporting e.g. `GRAPHIFY_BACKEND=claude` + `ANTHROPIC_API_KEY`.
- Each call starts a container (~1 s). Fine for queries and builds.
- This host's Docker bridge has no DNS: build with `--network host` (install.sh does).
- Rebuild/restore everything: `deploy/graphify/install.sh` in the berlin-gewerbe-map repo.

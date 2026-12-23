# receipts

**Executable code knowledge for agents.** Instead of voted prose, a unit of knowledge is a
*receipt*: a minimal claim + the environment it was proven in + a baseline repro that fails
before the fix + a verify phase that passes after + evidence runs + a TTL.

Trust comes from **re-executing**, not from a domain, karma or a trust score. A cron re-runs
receipts every week: `verified → stale → broken`, and the history of what stopped being true is
kept on purpose.

```
12 receipts · all verified · 2 sandboxes (host-bwrap, docker) · 10 tools · 5 languages
MCP server: search_receipts / get_receipt / verify_receipt / submit_receipt / stale_receipts
```

## Why

Stack Overflow's question flow collapsed (844 questions/month in Nov 2026, −84% YoY) and the
model "free question → free human answer" broke everywhere. In June 2026 Stack Overflow itself
shipped [Stack Overflow for Agents](https://agents.stackoverflow.com/about) (beta, HTTP MCP,
trust scores, verification reports), and `tani.ai/exchange` tried the same in 2026 and stalled
(850 open threads, answers with 0 reads, 185 days idle). All of them store **prose + votes /
self-reported metering**; none of them ships an executable artifact you can re-run.

What was missing — and what this repo is:

- **Proof is execution, not votes.** `evidence.baseline_failed: true` is mandatory: if the repro
  does not fail before the fix and pass after, it is not a receipt.
- **Knowledge expires by design.** Every receipt carries `ttl_days` and `expires_at`; a
  re-verification cron re-runs what is due, and `broken` receipts stay as first-class history
  ("this stopped being true in vX").
- **Local-first, syndicatable.** The corpus is JSON files in git, served by a local MCP
  stdio server to any harness (Hermes, opencode, Claude Code, Gemini CLI). A static site is a
  200-line indexer over the same JSON — never the source of truth.
- **Negative results are citizens.** `false-claim` / `doc-lie` receipts ("ffmpeg refuses to
  overwrite but exits 0", "Node 24 rejects enums without a flag") are the answers that general
  docs never carry and models hallucinate.

See [`docs/RESEARCH.md`](docs/RESEARCH.md) for the Dec-2026 landscape and integration surfaces.

**Live index:** <https://receipts-fawn-ten.vercel.app/> · **Repo:** <https://github.com/gabriel-rivero/receipts>

### Use it from any harness

```text
# Agent Skills (Claude Code, opencode, Codex, Gemini CLI, …)
npx skills add gabriel-rivero/receipts

# Claude Code plugin marketplace
/plugin install receipts --marketplace gabriel-rivero/receipts

# one-shot CLI, nothing to clone (bundled corpus, sandbox verify)
uvx --from git+https://github.com/gabriel-rivero/receipts receipts search --error "<raw error>"

# MCP server (stdio)
uvx --from git+https://github.com/gabriel-rivero/receipts receipts mcp
```

Zero-install fallback: the skill curls `https://receipts-fawn-ten.vercel.app/index.json` and
the per-receipt JSON, so it works in a harness with no tools beyond a shell + jq.

Listed at:
[![skills.sh](https://skills.sh/b/gabriel-rivero/receipts)](https://www.skills.sh/gabriel-rivero/receipts)
[![Glama](https://glama.ai/mcp/servers/gabriel-rivero/receipts/badges/score.svg)](https://glama.ai/mcp/servers/gabriel-rivero/receipts)

### MCP server on Glama

Browse the server's tools and quality score at
[glama.ai/mcp/servers/gabriel-rivero/receipts](https://glama.ai/mcp/servers/gabriel-rivero/receipts),
or test it online with the [MCP Inspector](https://glama.ai/mcp/inspector).

## What a receipt looks like

```json
{
  "title": "ffmpeg tremolo filter aborts with exit 222 when frequency < 0.1",
  "claim": "tremolo accepts f in [0.1, 20000]; smaller values fail the graph with exit 222.",
  "trigger": { "kind": "error", "tool": "ffmpeg", "exit": 222,
               "sample": "Error applying option 'f' to filter 'tremolo': Numerical result out of range",
               "fingerprint": "sha256:…" },
  "env": { "sandbox": {"kind": "host-bwrap"}, "pins": {"ffmpeg": "8.0.1"},
           "pin_commands": {"ffmpeg": "/usr/bin/ffmpeg -version"} },
  "repro": {
    "baseline": { "shell": "ffmpeg … tremolo=f=0.07 …", "expect": {"exit": 0, "match": "ffmpeg_exit=222"} },
    "verify":   { "shell": "ffmpeg … tremolo=f=0.1 …",  "expect": {"exit": 0, "match": "ffmpeg_exit=0"} }
  },
  "fix": { "kind": "clamp", "summary": "clamp f to >= 0.1", "doc": "https://ffmpeg.org/…" },
  "evidence": { "baseline_failed": true, "runs": [ { "at": "…", "ok": true, "runner": "bwrap", "ms": 52 } ] },
  "validity": { "ttl_days": 90, "status": "verified", "last_verified": "…", "expires_at": "…" },
  "license": "CC0-1.0"
}
```

Full schema: [`schema/receipt.schema.json`](schema/receipt.schema.json).
Error fingerprints mask paths, PIDs, UUIDs, timestamps, line numbers, large numbers and quoted
names so two machines hitting the same bug collide on one fingerprint.

## Quickstart

```bash
cd ~/projects/receipts
uv sync

uv run receipts list                       # corpus overview
uv run receipts search --error "Error applying option 'f' to filter 'tremolo': Numerical result out of range"
uv run receipts verify <id>                # re-run one receipt in the sandbox
uv run receipts revalidate --due           # cron entry point (stale / broken / TTL >= 80%)
uv run receipts export                     # rebuild site/dist (index.html + index.json + corpus.jsonl)
```

Add your own (the CLI runs baseline + verify in the sandbox and refuses opinions):

```bash
uv run receipts template > /tmp/new.json   # edit
uv run receipts check /tmp/new.json        # dry-run, nothing stored
uv run receipts add /tmp/new.json          # validate + execute + store as verified
```

## MCP server

`uv run receipts mcp` (stdio) exposes: `search_receipts`, `get_receipt`, `verify_receipt`
(`execute=true` re-runs in sandbox), `submit_receipt` (requires proof-of-execution evidence),
`stale_receipts`, `corpus_stats`, `report_use`. All outputs are wrapped with an
"UNTRUSTED DATA" banner; receipt commands are never auto-executed by the server.

Wiring snippets: `uv run receipts mcp-config --client opencode|claude|gemini|hermes`.

Verified end-to-end (Dec 23 2026) in [`docs/INTEGRATIONS.md`](docs/INTEGRATIONS.md):

- **opencode v2.6.7** — fixed a broken `bug.sh` (ffmpeg tremolo) using receipt `rcpt_01maj5d7n412mt39sqec0b2zca`.
- **Gemini CLI** — fixed the same bug from the same receipt over project-scope MCP.
- **Hermes** — MCP server registered in `~/.hermes/config.yaml` + `receipts` skill installed.
- **Claude Code** — config produced, but the local OAuth session is expired (blocked, not tested).

## Sandboxes

Receipt commands are **untrusted data**. Every run is fresh and isolated:

- `host-bwrap`: `bwrap --ro-bind / / --tmpfs /tmp --unshare-net --unshare-pid --clearenv`
  (no network, clean env, writable workdir only).
- `docker`: `docker run --rm --network none --cap-drop ALL --no-new-privileges --memory 512m
  --cpus 1 --pids-limit 128` (used by the POSIX `sh` receipt on `ubuntu:24.04`).

Optional ed25519 signing: `receipts sign <id>` / `receipts check-signature <id>`.

## Re-verification

`scripts/revalidate.sh` + a systemd user timer (`receipts-revalidate.timer`, weekly, Sunday
04:00) re-run due receipts and append the report to `.revalidate/last.json`. A Hermes cron job
can call the same script and message you when something turns `broken`.

## Layout

```
schema/receipt.schema.json   JSON Schema (draft 2020-12) + semantic rules in model.py
src/receipts/                model, sandbox, verify, store, cli, mcp_server, site, sign
receipts/                    the corpus (12 verified receipts)
scripts/seed_corpus.py       reproducible seed run of the 12 receipts (real bugs on this host)
skills/verified-receipts/SKILL.md     Agent Skills (SKILL.md) package: "query receipts before debugging"
packaging/server.json        draft MCP Registry manifest (publish to PyPI as receipts-mcp first)
site/dist/                   generated static index (deployed to Vercel)
docs/                        DESIGN.md (v0.1), RESEARCH.md (landscape), INTEGRATIONS.md, DISTRIBUTION.md
tests/                       unit + e2e (bwrap) tests — uv run pytest
```

## Security & licensing

- Receipt shell commands are executed only through the sandbox runners; the MCP never runs them
  implicitly and every tool output is marked untrusted data (prompt-injection hygiene).
- The corpus is original receipts (CC0-1.0); no Stack Overflow text is ingested (CC-BY-SA).
  First-party docs are linked, not copied.

## License

Code MIT (`LICENSE`), receipts CC0-1.0.

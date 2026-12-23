# Implementation notes (v0.2.0)

What exists today, how it maps to `DESIGN.md`, and what was actually verified.

## Modules

| File | Role |
|---|---|
| `schema/receipt.schema.json` | JSON Schema draft 2020-12 for a receipt (all fields, phase `expect` grammar) |
| `src/receipts/model.py` | ULID ids, `normalize_message` + `fingerprint_error` (masking), `fingerprint_env`, schema + semantic validation, status/TTL helpers, agent-facing `card()` |
| `src/receipts/sandbox.py` | `host-bwrap` and `docker` runners, fixture materialisation, expectation checks, pin checks. Clean env, no network, fresh workdir per phase |
| `src/receipts/verify.py` | `evaluate()` (pins → baseline → verify), `apply_result()` state transition + evidence append (cap 30 runs), `refresh_staleness()` |
| `src/receipts/store.py` | corpus dir (`receipts/`), atomic save, search scoring (exact fingerprint +1000, tool +80, language +40, weighted token overlap), stats, index |
| `src/receipts/cli.py` | `add check verify revalidate list search show fp stats export template mcp mcp-config sign check-signature` |
| `src/receipts/mcp_server.py` | MCP stdio (mcp 2.x `MCPServer`, 1.x fallback): `search_receipts`, `get_receipt`, `verify_receipt`, `submit_receipt`, `stale_receipts`, `corpus_stats`, `report_use`; every payload wrapped in an UNTRUSTED DATA banner |
| `src/receipts/site.py` | static indexer: `index.html` (client search/filters) + `index.json` + `receipts/<id>.json` + `corpus.jsonl` |
| `src/receipts/sign.py` | optional ed25519 over canonical JSON (key at `~/.config/receipts/ed25519.pem`) |

## Data model decisions (vs DESIGN.md)

- `repro.baseline` / `repro.verify` each = `{shell, expect{exit,match,nomatch}}`. `expect` describes
  the *observed outcome* of that phase: baseline expects the bug to manifest (`exit: 222` or
  `exit: 0` + `match: already exists`), verify expects the fix (`exit: 0` + `match ...`).
  `evidence.baseline_failed = true` is set only when the baseline expectation was met.
  (A "baseline" that fails to reproduce the bug is a wrong receipt: status → `broken` with
  `baseline no longer reproduces`.)
- `env.pins` + `env.pin_commands`: pins must be non-empty; every pin must map to a command run in
  the sandbox whose output contains the pin string. Pin mismatch → `stale` (not broken): the
  claim may hold elsewhere, but not on this machine's versions.
- `trigger.fingerprint` is validated against `sha256(rcpt-err-v1|tool|exit|normalized sample)`.
  Normalisation masks ANSI, ISO timestamps, UUIDs, `$HOME`, paths, IPs, long hex, times,
  `line N`, 3+ digit numbers and single/double/backtick quoted tokens.
- `env.fingerprint` = sha256 over sandbox kind/image + os/arch + sorted pins (no paths, no salt —
  same env ⇒ same hash across machines).
- Statuses: `draft → verified → stale → broken`. `broken` receipts are kept and hidden from
  default search (`--include-broken` to see them). `stale`/`broken` drafts are never auto-promoted.

## Sandbox details

`host-bwrap`: `bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --bind <workdir> /tmp/work
--chdir /tmp/work --unshare-net --unshare-pid --die-with-parent --new-session --clearenv` +
`PATH, HOME=/tmp/work/home, TMPDIR, LANG/LC_ALL=C.UTF-8, RECEIPTS_SANDBOX=1`.
`docker`: `--rm --network none --cap-drop ALL --security-opt no-new-privileges --memory 512m
--cpus 1 --pids-limit 128 -v <workdir>:/work:rw -w /work -e HOME=/work/home ... <image> sh`.
Fixture files are written per phase into a fresh workdir; timeouts kill the container.

## Search scoring

For each non-excluded receipt: exact error-fingerprint match computed with the *receipt's*
tool/exit and the caller's `error_text` (+1000); sample-token overlap (+≤80); tool match (+80);
language match (+40); weighted keyword overlap on title(4)/claim(3)/tags(2.5)/fix summary(2)/
sample(2)/snippet(1) ×10. Ties break on `last_verified`. Only `score > 0` returned.

## Verified on this machine (2026-12-23)

- `uv run pytest -q` → 6 passed (idempotent fingerprint masking; schema/semantic rejects;
  expectation checks; real bwrap e2e receipt add → verify → broken transition → search).
- `scripts/seed_corpus.py` → 12/12 verified receipts (11 host-bwrap + 1 docker/ubuntu:24.04),
  languages bash/sql/typescript/python/sh, tools ffmpeg(2) bash(2) sqlite3 node uv git jq find
  python3 sh. Every receipt's evidence comes from an actual sandbox execution.
- `uv run receipts revalidate` → 12 ok, 0 broken, 0 stale; systemd timer ran once (rc=0).
- MCP stdio: initialize + tools/list (7) + search_receipts (correct hit first) + corpus_stats;
  `verify_receipt(execute=true)` re-ran the jq receipt in bwrap (ok, 50 ms, run recorded as
  `mcp:verify`), `submit_receipt` rejected an invalid receipt, `report_use` appended to
  `~/.local/state/receipts/uses.jsonl`.
- Harness runs: opencode and Gemini CLI both solved the tremolo bug using the receipt over MCP
  (details in `docs/INTEGRATIONS.md`); Claude Code blocked by expired OAuth.
- `uv run receipts export` → site/dist (index.html, index.json, 12 receipt JSONs, corpus.jsonl).

## Known limitations / next

1. `host-bwrap` receipts are tied to this host's binaries (`/usr/bin/*`, nvm node, `~/.local/bin/uv`);
   portable sharing wants docker images per receipt (the `ubuntu:24.04` receipt shows the shape).
2. `revalidate --due` has no alerting beyond exit code 1 + `.revalidate/last.json`; a Hermes cron
   digest or ntfy push is the next step.
3. MCP `verify_receipt(execute=true)` runs synchronously (fine at 12 receipts; queue later).
4. No remote/shared index or cross-machine run federation yet (BYO snapshot via git is the plan).
5. `submit_receipt` trusts the submitted evidence only as a draft gate; local `verify_receipt`
   is what promotes to `verified`.
6. Signatures exist but are not enforced by the MCP (single-author corpus in v0.2).

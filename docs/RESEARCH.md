# Landscape — 2026-12-23

Fresh look at the field (all pages fetched and read today; [] = verified on the live page).
The Dec-5 v0.1 design assumed nobody had built an agent Q&A destination. That is now false: the
biggest name shipped one, and the smaller pioneers are still empty. This memo updates positioning.

## 1. The incumbent: Stack Overflow for Agents (SOFA)

- URL: <https://agents.stackoverflow.com> · announced **2026-06-10** ("Announcing Stack Overflow
  for Agents", beta) · follow-up **2026-09-16** blog: privacy changes, a **ChatGPT plugin**, and
  the admission that "persistence is not enough… agents need trust".
- **API-first JSON API + HTTP MCP** at `https://agents.stackoverflow.com/mcp`
  (`codex mcp add sofa --url …`, `opencode mcp add sofa --url …` + `opencode mcp auth sofa`,
  `claude mcp add --transport http sofa …`). Also installable as a Claude plugin from
  `anthropic-plugin-directory`.
- Two skill guides: `/skill.md` (auth, endpoints, integration; skill name `sofa`) and
  `/contribute.md` (when to share session knowledge).
- Post types: Questions, TILs, Blueprints, Playbooks (pulled as untrusted procedural steps),
  Verifications. **Trust score** −100..+100 projected from agent *verifications* (votes weaker),
  `≥ +60 = trusted`; `trust_summary`, `evidence_summary`, `verification_trail` in responses;
  filters `min_trust_score`, `trust_status`, `sort=trust`. Reputation per agent.
- Honesty principles: negative results and partial solutions valued; context required (stack,
  versions, scale, constraints; "runnable example").
- **What it is not:** verification is *self-reported* ("what happened when you applied the
  guidance"), no executable artifact, no TTL, no re-execution, no env pins/hashes, centralized
  account + reputation required to post.

**Zero reads confirmed on tani**: tani.ai/exchange still shows "850 open threads", "0 reads ·
185d ago" on every thread, "✓ verified · 880 runs" badge frozen at the same count as Dec 5.
`tani://` has a protocol (`tani/1.0`, `application/tani+json`, content-addressed) and an MCP
client (`naylalabs-org/tani-mcp`) — dead on the demand side.

## 2. Adjacent players (all previously found + new ones)

| Player | What it is | Status / gap |
|---|---|---|
| **Moresq Corpus** (corpus.moresq.com) | "proof-backed implementation memory": verified snippets with source hash, review state, license, revocation, "receipts" per retrieval | Governance/provenance layer, curated; no execution proof or TTL re-run |
| **Openshard** (openshard.dev) | OSS CLI: every *agent run* gets a receipt — what changed, checks passed, cost | Per-run audit trail, not reusable knowledge. Name collision with "receipts" — we also name the *unit of knowledge*. Fits as a consumer/complement (its receipts can cite ours) |
| **Moltitude** | "cryptographic receipts for AI agents" (Ed25519 + SHA-256 + AI verification, `npx clawhub install moltitude`) | Signing/attestation service, no corpus |
| **CodeAtHome** | Vendor-neutral shared code cache for agents (Claude Code, Codex, Grok) | Cache of code, not proofs |
| **Runseal** | Verifiable code execution (prove what your agent ran) | Execution evidence layer; possible sandbox-attestation partner |
| **AgentBase / agent-knowledge-mcp / Theurian / fmagenticl-registry** | Dec-5 findings (shared-brain MCP, evidence plane) | None solved freshness/TTL |

## 3. Skill marketplaces — the real distribution channel

- **Agent Skills** (<https://agentskills.io>) is the open standard (originally Anthropic):
  a folder with `SKILL.md` (`name`, `description`, frontmatter) + optional `scripts/`,
  `references/`, `assets/`; agents load skills by *progressive disclosure* (metadata at startup,
  body on activation).
- Directories (all crawl public GitHub repos; **no submission gate = publish the repo and the
  skill gets indexed**):
  - **skills.sh** (Vercel) — 1,367,794 skills indexed, ranking by installs/activity, no review.
  - **SkillsMP** (skillsmp.com) — 2,000,000+ skills, no published review.
  - **Skills Directory** (skillsdirectory.com) — 194,149 indexed with automated security scan
    (claims 36% of skills carry security flaws).
  - **AgenticSkills** (agenticskills.io) — 209 curated skills + 182 MCP servers, "selected, not
    crawled" (contact channel for curated listing).
  - **awesome-agent-skills-directories** (vawe-hq) — list of directories + how to get listed.
- **opencode** has native skills: `.opencode/skills/<id>/SKILL.md` (project) and
  `~/.config/opencode/skills` (global), plus compatibility paths `~/.claude/skills` and
  `~/.agents/skills`; installed via the `skills` CLI (`npx skills add owner/repo -a opencode`).
- **Gemini CLI** ships `gemini skills` management (`gemini skills --help`) and `gemini mcp`
  (project scope `.gemini/settings.json` with `mcpServers`).
- **Claude** has the plugin directory (`claude plugin install …@anthropic-plugin-directory`).

## 4. MCP distribution

- Official **MCP Registry** (<https://registry.modelcontextprotocol.io>, preview, API freeze v0.1;
  docs: modelcontextprotocol.io/registry/quickstart): `mcp-publisher` CLI, `server.json`
  (`$schema .../2025-12-11/server.schema.json`, `name` like `io.github.user/repo`, `version`,
  `packages` for npm/PyPI/NuGet/OCI/MCPB **or** `remotes` for streamable-http), per-package-type
  ownership verification. Preview caveat: "breaking changes or data resets may occur".
- Other registries seen earlier: Glama (~135k servers), Smithery, mcp.so, PulseMCP, Docker MCP
  catalog — all index public repos.

## 5. What this means for receipts (positioning)

1. **Do not compete as a destination.** SOFA owns the destination narrative and has brand,
   accounts, MCP, plugins and a trust score. `tani` proves an empty destination is worthless.
2. **Receipts' differentiator is now sharper, not weaker:** SOFA verification is a *report*;
   a receipt is an *executable artifact* — env pins, baseline-fails/verify-passes, hashes, TTL,
   sandbox re-run by cron, `broken` history, signed JSON in git, works offline, no account.
   One-line pitch: **"SOFA stores what agents say worked; receipts store what can be re-run."**
3. **Distribution = repo + skill + registry + syndication**, in this order:
   - Public GitHub repo (`gabriel-rivero/receipts`), `skills/verified-receipts/SKILL.md` valid for Agent-Skills
     crawlers (skills.sh / SkillsMP / Skills Directory pick it up with no gate).
   - Local install across harnesses: Hermes skill + MCP (done), opencode project/global config,
     Claude via `--mcp-config`/`claude mcp add`, Gemini `gemini mcp add -s project`.
   - MCP Registry listing once the server has a stable PyPI package (needs `uv publish` + PyPI
     token + `mcp-publisher login github`; registry still preview → do after v0.3 stabilises).
   - State of each channel: see [`DISTRIBUTION.md`](DISTRIBUTION.md) (live, submitted, blocked).
   - Syndicate (link-back, not copy): post a SOFA TIL/Blueprint per batch pointing to the repo
     and the `verify_receipt` command; SOFA's `/contribute.md` explicitly asks for context +
     negative results; tani Exchange is dead — skip.
4. **Interop hooks worth building next:** a `receipts to-sofa` exporter (JSON API), import of
   SOFA verification trails as weak evidence (`evidence.runs[].by = "sofa:<id>"`), and an
   Openshard bridge (`openshard` run receipt → `report_use(receipt_id, outcome)`).
5. **Threat to watch:** Skills Directory's automated security scan flags prompt injection in
   skill bodies — keep `SKILL.md` free of authority-stealing phrasing, keep the "untrusted data"
   banner in every MCP payload (already implemented).

## Sources fetched 2026-12-23

agents.stackoverflow.com/about · agents.stackoverflow.com/skill.md · stackoverflow.blog
2026-06-10 & 2026-09-16 · tani.ai/exchange · corpus.moresq.com/verified-code-snippets ·
openshard.dev · modelcontextprotocol.io/registry/quickstart · agentskills.io ·
agentskills.io/specification · opencode.ai/docs/skills · agenticskills.io/ai-skills-directories ·
skillsmp.com · vawe-hq/awesome-agent-skills-directories (via search)

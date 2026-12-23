# Distribution status (2026-12-23)

Everything here is factual state, not a wish list. `[x]` = live/verified, `[~]` = submitted,
`[ ]` = blocked (why).

## Shipped

- [x] Public GitHub repo <https://github.com/gabriel-rivero/receipts> — topics: `ai-agents`,
  `mcp`, `mcp-server`, `claude-skills`, `claude-skill`, `agent-skills`, `agent-skill`,
  `agent-skills-standard`, `developer-tools`, `knowledge-base`, `verified-code`, `debugging`.
- [x] Skill (Agent Skills standard): `skills/verified-receipts/SKILL.md` (renamed from
  `receipts` to avoid colliding with Anthropic's official `/receipts` plugin — an impact-report
  skill with ~4k installs on skills.sh).
- [x] `npx skills add gabriel-rivero/receipts` works from a clean project: installs
  `.agents/skills/verified-receipts/SKILL.md`. Verified with opencode on a fresh bug: it loaded
  the skill (`skill` tool), curled `https://receipts-fawn-ten.vercel.app/index.json`, applied
  the fix from `rcpt_01maj5d7n412mt39sqec0b2zca`, exit 0. No local MCP needed.
- [x] Zero-install CLI: `uvx --from git+https://github.com/gabriel-rivero/receipts receipts
  search --error "..."` — corpus + schema are bundled in the wheel; first run copies the
  corpus to `~/.local/share/receipts/corpus` (writable for verify/contribute).
- [x] skills.sh listing (auto-indexed from the public repo):
  <https://www.skills.sh/gabriel-rivero/receipts> — 1 skill.
- [x] Glama MCP listing (auto-crawled):
  <https://glama.ai/mcp/servers/gabriel-rivero/receipts> — badge in README (currently rated C;
  re-evaluates as the server gains metadata).
- [x] Claude Code plugin/marketplace manifests, `claude plugin validate .` → passed:
  `/plugin install receipts --marketplace gabriel-rivero/receipts`.
  (Install not exercised: local `claude` OAuth session expired.)
- [x] Local harness installs: Hermes skill + MCP (`hermes config set mcp_servers.receipts.*`),
  symlinks at `~/.hermes/skills/verified-receipts/`, `~/.claude/skills/verified-receipts/`,
  `~/.agents/skills/verified-receipts/`.
- [~] PR to `punkpeye/awesome-mcp-servers` (Knowledge & Memory section, Glama badge included
  per CONTRIBUTING): <https://github.com/punkpeye/awesome-mcp-servers/pull/24610>.

## Blocked — needs a human or a credential

| Channel | Blocker | What to do |
|---|---|---|
| AgenticSkills (agenticskills.io/submit) | hCaptcha on submit; form fields already known (name, githubUrl, category=testing, description ≤200 chars, tags, authorName, email, website) | Solve the captcha in a browser, or skip — 209 curated entries |
| registry.modelcontextprotocol.io | Needs package on PyPI/npm for ownership proof (`mcp-publisher login github` + `publish`); no PyPI token on host, npm not logged in | `uv build && uv publish` (PyPI token) → `mcp-publisher publish` with `packaging/server.json` |
| mcp.so/submit, claudemarketplaces.com/submit, claudepluginhub.com, skillsdirectory.com/submit | GitHub OAuth login required | One-click each after login |
| SkillsMP | No submit form; crawler requires **≥ 2 GitHub stars** on the repo | Ask two people to star the repo; then expect 24–72 h |
| Smithery (skills) | Account API key (`PUT /skills/{namespace}/{slug}` with bearer) | Sign in at smithery.ai, paste repo URL |
| ComposioHQ/awesome-claude-skills | Repo sets `pull_request_creation_policy: collaborators_only` — external PRs return 404/403 (branch pushed to fork: `gabriel-rivero/awesome-claude-skills-fork:add-verified-receipts-skill`) | Needs maintainer invite or open an issue instead |
| daymade/claude-code-skills | CONTRIBUTING: does not accept new-skill PRs (curated own skills only) | Skip |
| Anthropic plugin directory (claude.ai/directory/manage) | Paid claude.ai plan + manual submission | Later, when the plugin is mature |
| skills.sh ranking | Telemetry-based; listing exists, 0 installs so far | Each `npx skills add gabriel-rivero/receipts` (and Claude plugin install) feeds it |

## Reusable artifacts

- Fork branch with the Composio README/folder edit:
  `git@github.com:gabriel-rivero/awesome-claude-skills-fork.git` → `add-verified-receipts-skill`.
- PR branch for awesome-mcp-servers: `gabriel-rivero/awesome-mcp-servers` → `add-receipts-mcp`
  (commit 650770d; PR #24610).
- MCP Registry manifest draft: `packaging/server.json` (pypi package name `receipts-mcp`).

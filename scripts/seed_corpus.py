#!/usr/bin/env python3
"""Seed the corpus with real, executed receipts.

Each draft is validated + executed in the sandbox through the real CLI, so
evidence and fingerprints come from this machine, not from hand-written JSON.

Run:  uv run python scripts/seed_corpus.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

NODE = "/home/grivero/.nvm/versions/node/v24.15.0/bin/node"
UV = "/home/grivero/.local/bin/uv"
PY = "/usr/bin/python3"

HOST_PINS = {
    "ffmpeg": ("8.0.1", "/usr/bin/ffmpeg -version"),
    "bash": ("5.3.9", "/usr/bin/bash --version"),
    "node": ("24.15.0", f"{NODE} --version"),
    "uv": ("0.11.16", f"{UV} --version"),
    "git": ("2.56.1", "/usr/bin/git --version"),
    "jq": ("1.8.1", "/usr/bin/jq --version"),
    "sqlite3": ("3.46.1", "/usr/bin/sqlite3 --version"),
    "python3": ("3.14.4", f"{PY} --version"),
    "find": ("4.10.0", "/usr/bin/find --version"),
}


def host_draft(*, tools, **kw):
    pins = {t: HOST_PINS[t][0] for t in tools}
    pin_commands = {t: HOST_PINS[t][1] for t in tools}
    d = {
        "schema_version": 1,
        "tags": [],
        "language": "bash",
        "env": {
            "sandbox": {"kind": "host-bwrap"},
            "os": "linux",
            "arch": "x86_64",
            "pins": pins,
            "pin_commands": pin_commands,
        },
        "repro": {"fixture": {}, "timeout_s": 60},
        "evidence": {"baseline_failed": False, "runs": []},
        "validity": {"ttl_days": 90, "status": "draft", "last_verified": None, "expires_at": None, "status_reason": None},
        "provenance": {"author": "gabriel@n250", "harness": "hermes", "project": "receipts-seed"},
        "license": "CC0-1.0",
    }
    d.update(kw)
    return d


DRAFTS: list[dict] = []

# 1 — ffmpeg tremolo out of range
DRAFTS.append(host_draft(
    tools=["ffmpeg"],
    title="ffmpeg tremolo filter aborts with exit 222 when frequency < 0.1",
    claim="The tremolo audio filter accepts f in [0.1, 20000]; a smaller value fails the whole filtergraph with exit code 222 and a bare 'Numerical result out of range' instead of clamping. Clamp f to >= 0.1 before building the graph.",
    tags=["ffmpeg", "filters", "audio", "exit-code"],
    language="bash",
    trigger={
        "kind": "error",
        "tool": "ffmpeg",
        "exit": 222,
        "sample": "Error applying option 'f' to filter 'tremolo': Numerical result out of range",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": 'ffmpeg -hide_banner -nostdin -f lavfi -i "anoisesrc=d=1" -af "tremolo=f=0.07:d=0.5" -f null - 2>&1; echo "ffmpeg_exit=$?"',
            "expect": {"exit": 0, "match": "out of range[\\s\\S]*ffmpeg_exit=222"},
        },
        "verify": {
            "shell": 'ffmpeg -hide_banner -nostdin -f lavfi -i "anoisesrc=d=1" -af "tremolo=f=0.1:d=0.5" -f null - 2>&1; echo "ffmpeg_exit=$?"',
            "expect": {"exit": 0, "match": "ffmpeg_exit=0", "nomatch": "out of range"},
        },
    },
    fix={
        "kind": "clamp",
        "summary": "Clamp tremolo frequency to >= 0.1 (range is [0.1, 20000]); do not rely on ffmpeg to validate it gracefully.",
        "snippet": 'f = max(0.1, desired_f)\nfilters.append(f"tremolo=f={f}:d={depth}")',
        "doc": "https://ffmpeg.org/ffmpeg-filters.html#tremolo",
        "applies_to": "verified on ffmpeg 8.0.1",
    },
))

# 2 — ffmpeg refuses overwrite but exits 0
DRAFTS.append(host_draft(
    tools=["ffmpeg"],
    title="ffmpeg refuses to overwrite an existing output file yet exits 0",
    claim="With stdin not a TTY, ffmpeg prints \"File 'x' already exists. Exiting.\" and leaves the old file untouched but returns exit code 0. Scripts checking $? think the export succeeded. Pass -y to overwrite deliberately (or remove the file first).",
    tags=["ffmpeg", "overwrite", "exit-code", "false-success"],
    language="bash",
    trigger={
        "kind": "false-claim",
        "tool": "ffmpeg",
        "exit": 0,
        "sample": "File 'out.wav' already exists. Exiting.",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": (
                'ffmpeg -hide_banner -nostdin -y -loglevel error -f lavfi -i "sine=frequency=440:duration=0.2" out.wav\n'
                'cp out.wav orig.wav\n'
                'ffmpeg -hide_banner -nostdin -loglevel error -f lavfi -i "sine=frequency=880:duration=0.2" out.wav 2>&1\n'
                'echo "ffmpeg_exit=$?"\n'
                'if cmp -s out.wav orig.wav; then echo "content=unchanged"; else echo "content=changed"; fi'
            ),
            "expect": {"exit": 0, "match": "already exists[\\s\\S]*ffmpeg_exit=0[\\s\\S]*content=unchanged"},
        },
        "verify": {
            "shell": (
                'ffmpeg -hide_banner -nostdin -y -loglevel error -f lavfi -i "sine=frequency=440:duration=0.2" out.wav\n'
                'cp out.wav orig.wav\n'
                'ffmpeg -hide_banner -nostdin -y -loglevel error -f lavfi -i "sine=frequency=880:duration=0.2" out.wav 2>&1\n'
                'echo "ffmpeg_exit=$?"\n'
                'if cmp -s out.wav orig.wav; then echo "content=unchanged"; else echo "content=changed"; fi'
            ),
            "expect": {"exit": 0, "match": "ffmpeg_exit=0[\\s\\S]*content=changed", "nomatch": "already exists"},
        },
    },
    fix={
        "kind": "flags",
        "summary": "Pass -y when overwriting is intended; never trust ffmpeg's exit code alone — verify the output file mtime/size changed.",
        "snippet": "ffmpeg -y -i in.wav out.wav   # or rm -f out.wav first",
        "doc": "https://ffmpeg.org/ffmpeg.html#Main-options",
        "applies_to": "verified on ffmpeg 8.0.1",
    },
))

# 3 — pipefail
DRAFTS.append(host_draft(
    tools=["bash"],
    title="bash pipeline exit status hides earlier failures unless set -o pipefail",
    claim="Without pipefail, `false | tee log` returns 0 (status of the last command), so set -e never fires and CI/scripts continue after a failed step. Add `set -o pipefail` at the top of any script that pipes.",
    tags=["bash", "pipefail", "set-e", "scripting"],
    language="bash",
    trigger={
        "kind": "behavior",
        "tool": "bash",
        "exit": 0,
        "sample": "rc=0 after false | tee /dev/null",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": 'false | tee /dev/null; echo "rc=$?"',
            "expect": {"exit": 0, "match": "rc=0"},
        },
        "verify": {
            "shell": 'set -o pipefail\nfalse | tee /dev/null\nrc=$?\necho "rc=$rc"\nexit "$rc"',
            "expect": {"exit": "nonzero", "match": "rc=1"},
        },
    },
    fix={
        "kind": "patch",
        "summary": "Use `set -euo pipefail` as the first line of bash scripts (plus `IFS=$'\\n\\t'`).",
        "snippet": "#!/usr/bin/env bash\nset -euo pipefail",
        "doc": "https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html",
        "applies_to": "bash >= 3.0",
    },
))

# 4 — local masks exit code
DRAFTS.append(host_draft(
    tools=["bash"],
    title="`local x=$(cmd)` masks the command's exit status under set -e",
    claim="`local` is itself a command, so `local x=$(false)` returns 0 and set -e does not abort. Declare the variable first (`local x; x=$(cmd)`) or capture `$?` explicitly.",
    tags=["bash", "set-e", "local", "scripting"],
    language="bash",
    trigger={
        "kind": "behavior",
        "tool": "bash",
        "exit": 0,
        "sample": "local x=$(false) does not trigger set -e",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": '/usr/bin/bash -c \'set -e; f(){ local x=$(false); echo "survived=$x"; }; f; echo "after"\'',
            "expect": {"exit": 0, "match": "survived=[\\s\\S]*after"},
        },
        "verify": {
            "shell": '/usr/bin/bash -c \'set -e; f(){ local x; x=$(false); echo "survived=$x"; }; f; echo "after"\'',
            "expect": {"exit": "nonzero", "nomatch": "survived="},
        },
    },
    fix={
        "kind": "patch",
        "summary": "Split declaration and assignment so the assignment's exit code propagates under set -e.",
        "snippet": "local x\nx=$(cmd)   # set -e now aborts if cmd fails",
        "doc": "https://www.gnu.org/software/bash/manual/html_node/Bourne-Shell-Builtins.html#index-local",
        "applies_to": "bash all versions",
    },
))

# 5 — sqlite foreign_keys off by default
DRAFTS.append(host_draft(
    tools=["sqlite3"],
    title="SQLite ignores FOREIGN KEY constraints unless PRAGMA foreign_keys=ON per connection",
    claim="Foreign keys declared in the schema are not enforced by default in the sqlite3 CLI or any new connection: orphan rows insert silently. Run PRAGMA foreign_keys=ON on every connection (it is per-connection, not persistent).",
    tags=["sqlite", "foreign-keys", "pragma", "constraints"],
    language="sql",
    trigger={
        "kind": "config",
        "tool": "sqlite3",
        "exit": 0,
        "sample": "INSERT orphan succeeds: foreign key constraint NOT enforced by default",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": (
                'sqlite3 :memory: "CREATE TABLE p(id INTEGER PRIMARY KEY); '
                "CREATE TABLE c(pid INTEGER REFERENCES p(id)); "
                'INSERT INTO c VALUES (99); SELECT \'orphan_rows=\' || count(*) FROM c;"'
            ),
            "expect": {"exit": 0, "match": "orphan_rows=1"},
        },
        "verify": {
            "shell": (
                'sqlite3 :memory: "PRAGMA foreign_keys=ON; CREATE TABLE p(id INTEGER PRIMARY KEY); '
                "CREATE TABLE c(pid INTEGER REFERENCES p(id)); "
                'INSERT INTO c VALUES (99);" 2>&1'
            ),
            "expect": {"exit": "nonzero", "match": "FOREIGN KEY constraint failed"},
        },
    },
    fix={
        "kind": "config",
        "summary": "Enable PRAGMA foreign_keys=ON right after opening each connection (per-connection setting).",
        "snippet": "PRAGMA foreign_keys = ON;  -- run this on every new connection",
        "doc": "https://www.sqlite.org/foreignkeys.html#fk_enable",
        "applies_to": "SQLite 3.6.19+",
    },
))

# 6 — node TypeScript enum needs transform-types
DRAFTS.append(host_draft(
    tools=["node"],
    title="Node 24 type stripping rejects TypeScript `enum` unless --experimental-transform-types",
    claim="Node 24 runs .ts files by stripping types, which fails with ERR_UNSUPPORTED_TYPESCRIPT_SYNTAX on enums/namespaces/parameter properties. Either avoid those constructs or run node with --experimental-transform-types.",
    tags=["node", "typescript", "enum", "type-stripping"],
    language="typescript",
    trigger={
        "kind": "error",
        "tool": "node",
        "exit": 1,
        "sample": "SyntaxError [ERR_UNSUPPORTED_TYPESCRIPT_SYNTAX]: TypeScript enum is not supported in strip-only mode",
    },
    repro={
        "fixture": {"color.ts": "enum Color { Red = 1 }\nconsole.log(Color.Red);\n"},
        "timeout_s": 60,
        "baseline": {
            "shell": f"{NODE} color.ts 2>&1",
            "expect": {"exit": "nonzero", "match": "ERR_UNSUPPORTED_TYPESCRIPT_SYNTAX"},
        },
        "verify": {
            "shell": f"{NODE} --experimental-transform-types color.ts 2>/dev/null",
            "expect": {"exit": 0, "match": "^1$"},
        },
    },
    fix={
        "kind": "flags",
        "summary": "Replace enum with `const` objects + union types, or pass --experimental-transform-types to node.",
        "snippet": "const Color = { Red: 1 } as const;\ntype Color = (typeof Color)[keyof typeof Color];\n// or: node --experimental-transform-types file.ts",
        "doc": "https://nodejs.org/api/typescript.html#type-stripping",
        "applies_to": "node >= 22.6 strip-only; >= 22.7 transform-types",
    },
))

# 7 — uv pip needs a venv
DRAFTS.append(host_draft(
    tools=["uv"],
    title="uv pip install fails outside a virtual environment unless you pass --system or create one",
    claim="`uv pip install` does not touch system Python: without an active or discoverable .venv it exits 2 with 'No virtual environment found'. Create `uv venv` and use `--python .venv/bin/python`, or pass `--system` explicitly.",
    tags=["uv", "venv", "python", "packaging"],
    language="bash",
    trigger={
        "kind": "error",
        "tool": "uv",
        "exit": 2,
        "sample": "error: No virtual environment found; run `uv venv` to create an environment, or pass `--system` to install into a non-virtual environment",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": f"UV_OFFLINE=1 {UV} pip install requests 2>&1",
            "expect": {"exit": "nonzero", "match": "No virtual environment found"},
        },
        "verify": {
            "shell": (
                f"env -u VIRTUAL_ENV -u CONDA_PREFIX UV_OFFLINE=1 {UV} venv --quiet .venv && "
                f"env -u VIRTUAL_ENV -u CONDA_PREFIX UV_OFFLINE=1 {UV} pip list --python .venv/bin/python && echo uv_venv_ok"
            ),
            "expect": {"exit": 0, "match": "uv_venv_ok"},
        },
    },
    fix={
        "kind": "flags",
        "summary": "Create a project venv (uv venv) or point uv at an interpreter with --python; use --system only when system Python is really intended.",
        "snippet": "uv venv .venv\nuv pip install --python .venv/bin/python <pkg>\n# or: uv pip install --system <pkg>",
        "doc": "https://docs.astral.sh/uv/pip/environments/",
        "applies_to": "uv >= 0.4",
    },
))

# 8 — git author identity unknown
DRAFTS.append(host_draft(
    tools=["git"],
    title="git commit aborts with 'Author identity unknown' when user.name/email are not configured",
    claim="In a clean HOME (CI container, service user, sandbox) git commit exits 128 with 'Author identity unknown' until user.name and user.email exist in config or env. Pass them per-command with -c or set GIT_AUTHOR_*/GIT_COMMITTER_*.",
    tags=["git", "commit", "ci", "identity"],
    language="bash",
    trigger={
        "kind": "error",
        "tool": "git",
        "exit": 128,
        "sample": "Author identity unknown\n*** Please tell me who you are.",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": 'git init -q . && echo hi > a.txt && git add a.txt && git commit -m "x" 2>&1',
            "expect": {"exit": "nonzero", "match": "Author identity unknown"},
        },
        "verify": {
            "shell": 'git init -q . && echo hi > a.txt && git add a.txt && git -c user.name="Receipt Bot" -c user.email="bot@example.invalid" commit -q -m "x" && echo commit_ok',
            "expect": {"exit": 0, "match": "commit_ok"},
        },
    },
    fix={
        "kind": "config",
        "summary": "Set identity per invocation with -c (or export GIT_AUTHOR_NAME/EMAIL + GIT_COMMITTER_NAME/EMAIL) in CI and service contexts.",
        "snippet": 'git -c user.name="Bot" -c user.email="bot@example.invalid" commit -m "msg"',
        "doc": "https://git-scm.com/book/en/v2/Getting-Started-First-Time-Git-Setup",
        "applies_to": "git all versions",
    },
))

# 9 — jq --arg is a string
DRAFTS.append(host_draft(
    tools=["jq"],
    title="jq --arg always binds a string; number arithmetic needs --argjson",
    claim="`jq --arg n 5` makes $n a string, so `$n + 1` fails with 'string (\"5\") and number (1) cannot be added' (exit 5) or silently concatenates with another string. Use --argjson for numbers/booleans/null/arrays.",
    tags=["jq", "argjson", "json", "types"],
    language="bash",
    trigger={
        "kind": "error",
        "tool": "jq",
        "exit": 5,
        "sample": "jq: error (at <unknown>): string (\"5\") and number (1) cannot be added",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": '/usr/bin/jq -n --arg n 5 \'{v: ($n + 1)}\' 2>&1',
            "expect": {"exit": "nonzero", "match": "cannot be added"},
        },
        "verify": {
            "shell": '/usr/bin/jq -n --argjson n 5 \'{v: ($n + 1)}\'',
            "expect": {"exit": 0, "match": '"v": 6'},
        },
    },
    fix={
        "kind": "patch",
        "summary": "Use --argjson for non-string values (numbers, booleans, JSON literals), --arg only for strings.",
        "snippet": 'jq -n --argjson n 5 \'{v: ($n + 1)}\'   # -> {"v": 6}',
        "doc": "https://jqlang.org/manual/#invoking-jq",
        "applies_to": "jq >= 1.5",
    },
))

# 10 — find | xargs breaks on spaces
DRAFTS.append(host_draft(
    tools=["find"],
    title="find | xargs splits filenames on whitespace; use -print0 | xargs -0",
    claim="Default xargs splits input on any whitespace, so filenames containing spaces are broken into separate arguments and rm/ffmpeg/etc. fail (xargs exit 123) or act on wrong paths. Pair find -print0 with xargs -0 (or -exec ... +).",
    tags=["find", "xargs", "filenames", "spaces"],
    language="bash",
    trigger={
        "kind": "error",
        "tool": "find",
        "exit": 123,
        "sample": "rm: cannot remove 'one': No such file or directory",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": (
                'mkdir d && touch "d/one two.txt" d/three.txt\n'
                'find d -name \'*.txt\' | xargs rm 2>&1\n'
                'echo "xargs_rc=$?"\n'
                'echo "leftover=$(ls d | wc -l)"'
            ),
            "expect": {"exit": 0, "match": "No such file or directory[\\s\\S]*xargs_rc=123[\\s\\S]*leftover=1"},
        },
        "verify": {
            "shell": (
                'mkdir d && touch "d/one two.txt" d/three.txt\n'
                'find d -name \'*.txt\' -print0 | xargs -0 rm\n'
                'echo "xargs_rc=$?"\n'
                'echo "leftover=$(ls d | wc -l)"'
            ),
            "expect": {"exit": 0, "match": "xargs_rc=0[\\s\\S]*leftover=0"},
        },
    },
    fix={
        "kind": "patch",
        "summary": "Use -print0 with xargs -0 (POSIX-portable alternative: find -exec cmd {} +).",
        "snippet": "find . -name '*.txt' -print0 | xargs -0 rm --\n# safer still:\nfind . -name '*.txt' -exec rm -- {} +",
        "doc": "https://www.gnu.org/software/findutils/manual/html_node/find_html/xargs-options.html",
        "applies_to": "GNU findutils >= 4.2.5",
    },
))

# 11 — argparse allows abbreviations
DRAFTS.append(host_draft(
    tools=["python3"],
    title="Python argparse silently accepts abbreviated long options (--verb for --verbose)",
    claim="ArgumentParser has allow_abbrev=True by default, so any unambiguous prefix of a long option is accepted: a typo like --verb runs instead of erroring, and scripts gain accidental flags. Pass allow_abbrev=False to require exact option names.",
    tags=["python", "argparse", "cli", "abbreviation"],
    language="python",
    trigger={
        "kind": "behavior",
        "tool": "python3",
        "exit": 0,
        "sample": "Namespace(verbose=True) parsed from abbreviated --verb",
    },
    repro={
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": (
                f'{PY} -c \'import argparse; p=argparse.ArgumentParser(); '
                'p.add_argument("--verbose", action="store_true"); '
                'print(p.parse_args(["--verb"]))\''
            ),
            "expect": {"exit": 0, "match": "verbose=True"},
        },
        "verify": {
            "shell": (
                f'{PY} -c \'import argparse; p=argparse.ArgumentParser(allow_abbrev=False); '
                'p.add_argument("--verbose", action="store_true"); '
                'p.parse_args(["--verb"])\' 2>&1'
            ),
            "expect": {"exit": "nonzero", "match": "unrecognized arguments: --verb"},
        },
    },
    fix={
        "kind": "config",
        "summary": "Construct ArgumentParser(allow_abbrev=False) when you want typos to fail loudly.",
        "snippet": 'p = argparse.ArgumentParser(allow_abbrev=False)',
        "doc": "https://docs.python.org/3/library/argparse.html#allow-abbrev",
        "applies_to": "Python >= 3.5",
    },
))

# 12 — docker sandbox: dash does not support [[ ]]
DRAFTS.append({
    "schema_version": 1,
    "tags": ["posix", "sh", "dash", "bashism"],
    "language": "sh",
    "title": "POSIX sh (dash, Ubuntu /bin/sh) rejects bash [[ ]] with 'not found'",
    "claim": "`[[ ... ]]` is a bash/ksh keyword; /bin/sh on Debian/Ubuntu is dash and fails with 'sh: 1: [[: not found'. Use single-bracket [ ] with quoted variables in portable scripts, or declare #!/bin/bash explicitly.",
    "trigger": {
        "kind": "error",
        "tool": "sh",
        "exit": 127,
        "sample": "sh: 1: [[: not found",
    },
    "env": {
        "sandbox": {"kind": "docker", "image": "ubuntu:24.04"},
        "os": "linux",
        "arch": "x86_64",
        "pins": {"dash": "0.5.12"},
        "pin_commands": {"dash": "dpkg-query -W -f='${Version}' dash"},
    },
    "repro": {
        "fixture": {},
        "timeout_s": 60,
        "baseline": {
            "shell": "sh -c '[[ 1 = 1 ]] && echo ok' 2>&1",
            "expect": {"exit": "nonzero", "match": "not found"},
        },
        "verify": {
            "shell": "sh -c '[ 1 = 1 ] && echo ok'",
            "expect": {"exit": 0, "match": "ok"},
        },
    },
    "fix": {
        "kind": "patch",
        "summary": "Use POSIX test `[ ... ]` (quoted) for portability, or a bash shebang when you rely on [[ ]].",
        "snippet": 'if [ "$a" = "$b" ]; then echo same; fi\n# or: #!/usr/bin/env bash',
        "doc": "https://pubs.opengroup.org/onlinepubs/9799919799/utilities/test.html",
        "applies_to": "dash 0.5.12 (Ubuntu 24.04)",
    },
    "evidence": {"baseline_failed": False, "runs": []},
    "validity": {"ttl_days": 180, "status": "draft", "last_verified": None, "expires_at": None, "status_reason": None},
    "provenance": {"author": "gabriel@n250", "harness": "hermes", "project": "receipts-seed"},
    "license": "CC0-1.0",
})


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    tmpdir = Path(tempfile.mkdtemp(prefix="rcpt-seeds-"))
    ok = 0
    # make the seed run idempotent: skip fingerprints already in the corpus
    existing: set[str] = set()
    listed = subprocess.run(["uv", "run", "receipts", "list", "--json"], cwd=root, capture_output=True, text=True)
    if listed.returncode == 0:
        try:
            existing = {c.get("trigger_fingerprint") for c in json.loads(listed.stdout)}
        except Exception:
            existing = set()
    for i, draft in enumerate(DRAFTS, 1):
        sys.path.insert(0, str(root / "src"))
        from receipts import model  # noqa: E402

        d = model.fill_derived(json.loads(json.dumps(draft)))
        if d["trigger"]["fingerprint"] in existing:
            print(f"[SKIP] {i:02d} {draft['title'][:70]}")
            ok += 1
            continue
        f = tmpdir / f"{i:02d}.json"
        f.write_text(json.dumps(draft, indent=2, ensure_ascii=False), encoding="utf-8")
        p = subprocess.run(
            ["uv", "run", "receipts", "add", str(f), "--by", "seed"],
            cwd=root, capture_output=True, text=True,
        )
        status = "OK" if p.returncode == 0 else "FAIL"
        last = [l for l in (p.stdout + p.stderr).strip().splitlines() if l.strip()]
        print(f"[{status}] {i:02d} {draft['title'][:70]}")
        if p.returncode != 0:
            print("    " + "\n    ".join(last[-8:]))
        else:
            ok += 1
    print(f"\n{ok}/{len(DRAFTS)} seeded")
    return 0 if ok == len(DRAFTS) else 1


if __name__ == "__main__":
    sys.exit(main())

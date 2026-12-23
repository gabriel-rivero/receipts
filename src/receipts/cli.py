"""CLI for receipts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import model, verify
from .sandbox import SandboxError
from .store import Store, StoreError

TEMPLATE = {
    "schema_version": 1,
    "title": "Short human title of the pitfall",
    "claim": "What is true: tool X fails when Y; fix Z works from version A to B.",
    "tags": ["tool", "topic"],
    "language": "bash",
    "trigger": {
        "kind": "error",
        "tool": "tool-name",
        "exit": 1,
        "sample": "exact error line the tool prints (volatile data will be masked)",
    },
    "env": {
        "sandbox": {"kind": "host-bwrap"},
        "os": "linux",
        "arch": "x86_64",
        "pins": {"tool": "1.2.3"},
        "pin_commands": {"tool": "tool --version"},
    },
    "repro": {
        "fixture": {},
        "timeout_s": 60,
        "baseline": {"shell": "# command that manifests the bug", "expect": {"exit": "nonzero", "match": "error substring"}},
        "verify": {"shell": "# command with the fix applied", "expect": {"exit": 0, "match": "success substring"}},
    },
    "fix": {
        "kind": "workaround",
        "summary": "One-line fix description",
        "snippet": "the fixed invocation or patch",
        "doc": "https://first-party-doc-url",
        "applies_to": ">=1.0,<2",
    },
    "evidence": {"baseline_failed": False, "runs": []},
    "validity": {"ttl_days": 90, "status": "draft", "last_verified": None, "expires_at": None, "status_reason": None},
    "provenance": {"author": "gabriel@n250", "harness": "hermes"},
    "license": "CC0-1.0",
}


def out(msg: str = "") -> None:
    print(msg, flush=True)


def _print_eval(ev: verify.Evaluation, verbose: bool = True) -> None:
    mark = "OK" if ev.ok else "FAIL"
    out(f"[{mark}] pins={'ok' if ev.pins_ok else 'bad'} baseline={'ok' if ev.baseline_ok else 'bad'} verify={'ok' if ev.verify_ok else 'bad'} runner={ev.runner or '-'} {ev.ms}ms")
    if ev.reasons:
        for r in ev.reasons:
            out(f"  reason: {r}")
    if verbose and not ev.ok:
        for name, res in (("baseline", ev.baseline), ("verify", ev.verify)):
            if res is None:
                continue
            out(f"  --- {name}: exit={res.exit} ({(res.stdout + res.stderr).strip()[:600]})")


def cmd_add(args: argparse.Namespace) -> int:
    store = Store()
    raw = Path(args.file).read_text(encoding="utf-8")
    rec = json.loads(raw)
    if not rec.get("id"):
        rec["id"] = model.new_id()
    model.fill_derived(rec)
    try:
        model.validate_schema(rec)
    except model.ValidationError as e:
        out("Schema errors:\n  " + "\n  ".join(e.problems))
        return 2
    if args.draft:
        store.save(rec, validate=False)
        out(f"saved draft {rec['id']}")
        return 0
    store.save(rec, validate=False)
    ev = verify.evaluate(rec)
    verify.apply_result(rec, ev, by=args.by)
    _print_eval(ev)
    problems = model.validate_schema(rec) + model.validate_semantics(rec)
    if problems:
        out("problems:\n  " + "\n  ".join(problems))
        return 2
    store.save(rec)
    out(f"saved {rec['id']} status={(rec['validity'])['status']}")
    return 0 if ev.ok else 1


def cmd_check(args: argparse.Namespace) -> int:
    rec = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if not rec.get("id"):
        rec["id"] = model.new_id()
    model.fill_derived(rec)
    problems = model.validate_schema(rec)
    if problems:
        out("Schema errors:\n  " + "\n  ".join(problems))
        return 2
    ev = verify.evaluate(rec)
    _print_eval(ev, verbose=True)
    if args.json:
        out(json.dumps(ev.to_dict(), indent=2))
    return 0 if ev.ok else 1


def cmd_verify(args: argparse.Namespace) -> int:
    store = Store()
    rec = store.load(args.id)
    ev = verify.evaluate(rec)
    verify.apply_result(rec, ev, by=args.by)
    store.save(rec)
    if args.json:
        out(json.dumps(ev.to_dict(), indent=2))
    else:
        _print_eval(ev, verbose=not args.quiet)
        out(f"{rec['id']} -> {rec['validity']['status']}")
    return 0 if ev.ok else 1


def _select_for_revalidate(store: Store, due_only: bool, frac: float) -> list[dict]:
    selected = []
    for r in store.all(refresh=True):
        st = (r.get("validity") or {}).get("status")
        if st == "draft":
            continue
        if due_only:
            if st in ("stale", "broken") or model.ttl_progress(r) >= frac:
                selected.append(r)
        else:
            selected.append(r)
    return selected


def cmd_revalidate(args: argparse.Namespace) -> int:
    store = Store()
    selected = _select_for_revalidate(store, args.due, args.frac)
    results = []
    for rec in selected:
        ev = verify.evaluate(rec)
        before = (rec.get("validity") or {}).get("status")
        verify.apply_result(rec, ev, by=args.by)
        store.save(rec, validate=False)
        after = (rec.get("validity") or {}).get("status")
        results.append({
            "id": rec["id"],
            "title": rec.get("title"),
            "before": before,
            "after": after,
            "ok": ev.ok,
            "reasons": ev.reasons,
        })
        if not args.quiet:
            tag = "ok" if ev.ok else "FAIL"
            out(f"[{tag}] {rec['id']} {before}->{after}  {rec.get('title','')[:70]}")
    summary = {
        "at": model.now_iso(),
        "checked": len(results),
        "ok": sum(1 for r in results if r["ok"]),
        "broken": [r["id"] for r in results if r["after"] == "broken"],
        "stale": [r["id"] for r in results if r["after"] == "stale"],
        "results": results,
    }
    if args.json:
        out(json.dumps(summary, indent=2))
    else:
        out(f"revalidated {summary['checked']} receipts: {summary['ok']} ok, {len(summary['broken'])} broken, {len(summary['stale'])} stale")
    return 1 if summary["broken"] else 0


def cmd_list(args: argparse.Namespace) -> int:
    store = Store()
    rs = store.all()
    if args.status:
        rs = [r for r in rs if (r.get("validity") or {}).get("status") == args.status]
    rs.sort(key=lambda r: (r.get("validity") or {}).get("last_verified") or "", reverse=True)
    if args.json:
        out(json.dumps([model.card(r) for r in rs], indent=2))
        return 0
    for r in rs:
        v = r.get("validity") or {}
        out(f"{(v.get('status') or '?'):8} {r['id']}  {(r.get('title') or '')[:64]:64}  {v.get('last_verified') or '-'}")
    out(f"{len(rs)} receipt(s)")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    store = Store()
    hits = store.search(
        query=args.query or "",
        error_text=args.error or "",
        language=args.language or "",
        tool=args.tool or "",
        include_stale=args.include_stale,
        include_broken=args.include_broken,
        limit=args.limit,
    )
    if args.json:
        out(json.dumps(hits, indent=2))
        return 0
    if not hits:
        out("no matching receipts")
        return 1
    for h in hits:
        out(f"* {h['id']}  [{h['status']}]  {h['title']}  (score {h['score']})")
        out(f"    claim: {h['claim']}")
        out(f"    fix:   {h['fix_summary']}")
        if h.get("fix_snippet"):
            out("    snippet: " + h["fix_snippet"].replace("\n", " ⏎ ")[:300])
        out(f"    pins:  {json.dumps(h.get('pins') or {})}  applies_to={h.get('applies_to') or '?'}  age={h.get('age_days')}d  last_verified={h.get('last_verified')}")
        if h.get("doc"):
            out(f"    doc:   {h['doc']}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    store = Store()
    r = store.load(args.id)
    if args.json:
        out(json.dumps(r, indent=2))
    else:
        out(json.dumps(r, indent=2, ensure_ascii=False))
    return 0


def cmd_fp(args: argparse.Namespace) -> int:
    if args.message:
        msg = " ".join(args.message)
    else:
        msg = sys.stdin.read()
    out(model.fingerprint_error(args.tool, args.exit, msg))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    s = Store().stats()
    if args.json:
        out(json.dumps(s, indent=2))
    else:
        out(f"total: {s['total']}  by_status: {s['by_status']}  by_language: {s['by_language']}  by_tool: {s['by_tool']}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .site import export_site

    store = Store()
    dest = Path(args.out) if args.out else store.root.parent / "site" / "dist"
    info = export_site(store, dest)
    out(f"exported {info['count']} receipts -> {dest}")
    for k, v in info.items():
        if k != "count":
            out(f"  {k}: {v}")
    return 0


def cmd_template(args: argparse.Namespace) -> int:
    out(json.dumps(TEMPLATE, indent=2, ensure_ascii=False))
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import serve

    serve()
    return 0


def cmd_mcp_config(args: argparse.Namespace) -> int:
    import shutil
    import os

    exe = shutil.which("receipts") or str(Path(sys.executable).parent / "receipts")
    root = str(Store().root)
    env = {"RECEIPTS_DIR": root}
    client = args.client
    if client == "opencode":
        cfg = {"mcp": {"servers": {"receipts": {"type": "local", "command": [exe, "mcp"], "environment": env, "enabled": True, "timeout": 60000}}}}
        out(json.dumps(cfg, indent=2))
    elif client == "claude":
        cfg = {"mcpServers": {"receipts": {"command": exe, "args": ["mcp"], "env": env}}}
        out(json.dumps(cfg, indent=2))
    elif client == "gemini":
        cfg = {"mcpServers": {"receipts": {"command": exe, "args": ["mcp"], "env": env}}}
        out(json.dumps(cfg, indent=2))
    elif client == "hermes":
        cfg = {"mcp_servers": {"receipts": {"command": exe, "args": ["mcp"], "env": env, "timeout": 300}}}
        out(json.dumps(cfg, indent=2))
    else:
        out(json.dumps({"receipts": {"command": [exe, "mcp"], "env": env}}, indent=2))
    return 0


def cmd_sign(args: argparse.Namespace) -> int:
    from .sign import sign_receipt, verify_receipt_sig

    if args.command == "sign":
        store = Store()
        r = store.load(args.id)
        r["sig"] = sign_receipt(r)
        store.save(r, validate=False)
        out(f"signed {r['id']}")
    else:
        store = Store()
        r = store.load(args.id)
        out("valid" if verify_receipt_sig(r) else "invalid")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="receipts", description="Executable knowledge receipts for agents")
    p.add_argument("--root", help="corpus dir (default: receipts/)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("add", help="validate + verify + store a receipt JSON")
    s.add_argument("file")
    s.add_argument("--draft", action="store_true", help="store without executing")
    s.add_argument("--by", default="cli")
    s.set_defaults(fn=cmd_add)

    s = sub.add_parser("check", help="run a receipt JSON against the sandbox without storing")
    s.add_argument("file")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("verify", help="re-run one stored receipt and update its status")
    s.add_argument("id")
    s.add_argument("--by", default="cli")
    s.add_argument("--json", action="store_true")
    s.add_argument("--quiet", action="store_true")
    s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("revalidate", help="re-run receipts (cron entry point)")
    s.add_argument("--due", action="store_true", help="only stale/broken or TTL >= frac")
    s.add_argument("--frac", type=float, default=0.8)
    s.add_argument("--by", default="cron")
    s.add_argument("--quiet", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_revalidate)

    s = sub.add_parser("list", help="list stored receipts")
    s.add_argument("--status", choices=["draft", "verified", "stale", "broken"])
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("search", help="search receipts")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--error", help="raw error text; exact fingerprint match wins")
    s.add_argument("--language")
    s.add_argument("--tool")
    s.add_argument("--include-stale", action="store_true")
    s.add_argument("--include-broken", action="store_true")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_search)

    s = sub.add_parser("show", help="print a full receipt")
    s.add_argument("id")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_show)

    s = sub.add_parser("fp", help="compute an error fingerprint")
    s.add_argument("--tool", default="")
    s.add_argument("--exit", default="")
    s.add_argument("message", nargs="*")
    s.set_defaults(fn=cmd_fp)

    s = sub.add_parser("stats", help="corpus stats")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_stats)

    s = sub.add_parser("export", help="generate static index (index.json + index.html + receipt pages)")
    s.add_argument("--out", default=None)
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("template", help="print a receipt skeleton")
    s.set_defaults(fn=cmd_template)

    s = sub.add_parser("mcp", help="run the MCP stdio server")
    s.add_argument("devnull", nargs="?", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_mcp)

    s = sub.add_parser("mcp-config", help="print MCP client config snippet")
    s.add_argument("--client", default="json", choices=["json", "opencode", "claude", "gemini", "hermes"])
    s.set_defaults(fn=cmd_mcp_config)

    s = sub.add_parser("sign", help="sign a receipt with local ed25519 key")
    s.add_argument("id")
    s.set_defaults(fn=cmd_sign, command="sign")

    s = sub.add_parser("check-signature", help="verify a receipt signature")
    s.add_argument("id")
    s.set_defaults(fn=cmd_sign, command="check-signature")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "root", None):
        import os

        os.environ["RECEIPTS_DIR"] = args.root
    try:
        return int(args.fn(args) or 0)
    except (StoreError, model.ValidationError, SandboxError) as e:
        out(f"error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

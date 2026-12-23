"""Receipt data model: ids, fingerprints, schema + semantic validation."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "receipt.schema.json"
_repo_schema = Path(__file__).resolve().parents[3] / "schema" / "receipt.schema.json"
_pkg_schema = Path(__file__).resolve().parent / "_schema" / "receipt.schema.json"
for _cand in (_repo_schema, _pkg_schema):
    if not SCHEMA_PATH.exists() and _cand.exists():
        SCHEMA_PATH = _cand

CROCKFORD = "0123456789abcdefghjkmnpqrstvwxyz"


def ulid(ts_ms: int | None = None) -> str:
    """26-char ULID (lexicographically sortable)."""
    ts_ms = int(time.time() * 1000) if ts_ms is None else ts_ms
    t = ts_ms
    tmp = []
    for _ in range(10):
        tmp.append(CROCKFORD[t % 32])
        t //= 32
    time_part = "".join(reversed(tmp))
    rand = "".join(secrets.choice(CROCKFORD) for _ in range(16))
    return time_part + rand


def new_id() -> str:
    return "rcpt_" + ulid()


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# ---------------------------------------------------------------- fingerprints

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?\b")
_TIME = re.compile(r"\b\d{2}:\d{2}:\d{2}\b")
_IP = re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")
_PATH = re.compile(r"(?<![\w])(?:~|/)[\w.@%+-]+(?:/[\w.@%+-]+)+/?")
_HOME = re.compile(r"/home/[\w.-]+")
_HEX = re.compile(r"\b(?:0x)?[0-9a-f]{8,}\b", re.I)
_NUM = re.compile(r"\b\d{3,}\b")
_QUOTED = re.compile(r"['\"`][^'\"`\n]{1,120}['\"`]")
_LINE = re.compile(r"\bline \d+\b", re.I)
_WS = re.compile(r"\s+")


def normalize_message(text: str) -> str:
    """Mask volatile data so identical bugs share a fingerprint."""
    s = _ANSI.sub("", text or "")
    s = _ISO.sub("<TS>", s)
    s = _UUID.sub("<UUID>", s)
    s = _HOME.sub("<HOME>", s)
    s = _PATH.sub("<PATH>", s)
    s = _IP.sub("<IP>", s)
    s = _HEX.sub("<HEX>", s)
    s = _TIME.sub("<TIME>", s)
    s = _LINE.sub("line <N>", s)
    s = _NUM.sub("<N>", s)
    s = _QUOTED.sub("<Q>", s)
    s = _WS.sub(" ", s).strip().lower()
    return s


def fingerprint_error(tool: str, exit_code: Any, message: str) -> str:
    payload = f"rcpt-err-v1|{(tool or '').strip().lower()}|{exit_code}|{normalize_message(message)}"
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fingerprint_env(env: dict) -> str:
    sandbox = env.get("sandbox", {})
    material = {
        "v": "rcpt-env-v1",
        "sandbox": sandbox.get("kind"),
        "image": sandbox.get("image", ""),
        "os": env.get("os", ""),
        "arch": env.get("arch", ""),
        "pins": dict(sorted((env.get("pins") or {}).items())),
    }
    return "sha256:" + hashlib.sha256(canonical_json(material).encode("utf-8")).hexdigest()


def out_hash(stdout: str, stderr: str, exit_code: int | None) -> str:
    return "sha256:" + hashlib.sha256(
        f"{exit_code}\n{stdout}\n{stderr}".encode("utf-8", "replace")
    ).hexdigest()


# ----------------------------------------------------------------- validation

_schema_cache: dict | None = None


def load_schema() -> dict:
    global _schema_cache
    if _schema_cache is None:
        _schema_cache = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _schema_cache


class ValidationError(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


def validate_schema(receipt: dict) -> list[str]:
    import jsonschema

    validator = jsonschema.Draft202012Validator(load_schema())
    errors = sorted(validator.iter_errors(receipt), key=lambda e: list(e.absolute_path))
    problems = []
    for e in errors:
        loc = ".".join(str(p) for p in e.absolute_path) or "<root>"
        problems.append(f"schema: {loc}: {e.message}")
    return problems


def validate_semantics(receipt: dict, require_verified: bool = False) -> list[str]:
    """Hard rules from DESIGN.md that JSON Schema cannot express."""
    problems: list[str] = []
    trig = receipt.get("trigger") or {}
    fp = trig.get("fingerprint")
    expected = fingerprint_error(trig.get("tool", ""), trig.get("exit"), trig.get("sample", ""))
    if fp and fp != expected:
        problems.append(
            f"trigger.fingerprint does not match tool/exit/sample (expected {expected})"
        )
    if receipt.get("trigger", {}).get("kind") == "doc-lie" and not (receipt.get("fix") or {}).get("doc"):
        problems.append("doc-lie receipts must link the doc they contradict (fix.doc)")
    pins = (receipt.get("env") or {}).get("pins") or {}
    cmds = (receipt.get("env") or {}).get("pin_commands") or {}
    missing = [k for k in pins if k not in cmds]
    if missing:
        problems.append(f"env.pin_commands missing for pins: {', '.join(missing)}")
    ev = receipt.get("evidence") or {}
    status = (receipt.get("validity") or {}).get("status")
    if require_verified or status == "verified":
        if not ev.get("baseline_failed"):
            problems.append("evidence.baseline_failed must be true for a verified receipt")
        if not ev.get("runs"):
            problems.append("verified receipt needs at least one evidence run")
    return problems


def validate(receipt: dict, require_verified: bool = False) -> None:
    problems = validate_schema(receipt) + validate_semantics(receipt, require_verified)
    if problems:
        raise ValidationError(problems)


def fill_derived(receipt: dict) -> dict:
    """Compute fingerprints if absent. Mutates and returns."""
    trig = receipt.setdefault("trigger", {})
    if not trig.get("fingerprint"):
        trig["fingerprint"] = fingerprint_error(
            trig.get("tool", ""), trig.get("exit"), trig.get("sample", "")
        )
    env = receipt.setdefault("env", {})
    if not env.get("fingerprint"):
        env["fingerprint"] = fingerprint_env(env)
    receipt.setdefault("schema_version", 1)
    receipt.setdefault("license", "CC0-1.0")
    return receipt


def is_stale(receipt: dict) -> bool:
    v = receipt.get("validity") or {}
    if v.get("status") != "verified":
        return True
    exp = parse_iso(v.get("expires_at"))
    if exp is None:
        return True
    return datetime.now(timezone.utc) > exp


def ttl_progress(receipt: dict) -> float:
    """0.0 just verified, 1.0 expired."""
    v = receipt.get("validity") or {}
    last = parse_iso(v.get("last_verified"))
    exp = parse_iso(v.get("expires_at"))
    if not last or not exp or exp <= last:
        return 1.0
    now = datetime.now(timezone.utc)
    return max(0.0, min(1.5, (now - last).total_seconds() / (exp - last).total_seconds()))


def card(receipt: dict) -> dict:
    """Compact agent-facing view."""
    v = receipt.get("validity") or {}
    trig = receipt.get("trigger") or {}
    env = receipt.get("env") or {}
    fix = receipt.get("fix") or {}
    age_days = None
    last = parse_iso(v.get("last_verified"))
    if last:
        age_days = int((datetime.now(timezone.utc) - last).total_seconds() // 86400)
    return {
        "id": receipt.get("id"),
        "title": receipt.get("title"),
        "claim": receipt.get("claim"),
        "language": receipt.get("language"),
        "tool": trig.get("tool"),
        "exit": trig.get("exit"),
        "error_sample": trig.get("sample"),
        "trigger_fingerprint": trig.get("fingerprint"),
        "status": v.get("status"),
        "last_verified": v.get("last_verified"),
        "expires_at": v.get("expires_at"),
        "age_days": age_days,
        "pins": env.get("pins"),
        "fix_kind": fix.get("kind"),
        "fix_summary": fix.get("summary"),
        "fix_snippet": fix.get("snippet"),
        "doc": fix.get("doc"),
        "applies_to": fix.get("applies_to"),
        "tags": receipt.get("tags") or [],
        "verified_by_execution": v.get("status") == "verified" and not is_stale(receipt),
    }


def write_atomic(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    tmp.write_text(data, encoding="utf-8")
    tmp.replace(path)

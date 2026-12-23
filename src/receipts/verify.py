"""Verification: run a receipt's repro phases in the sandbox and update its state."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from . import model
from .sandbox import RunResult, check_expect, check_pins, run_command


@dataclass
class Evaluation:
    ok: bool
    baseline_ok: bool
    verify_ok: bool
    pins_ok: bool
    reasons: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    observed_pins: dict = field(default_factory=dict)
    baseline: RunResult | None = None
    verify: RunResult | None = None
    runner: str = ""
    env_fingerprint: str = ""
    ms: int = 0

    def to_dict(self, include_output: bool = True) -> dict:
        d = {
            "ok": self.ok,
            "baseline_ok": self.baseline_ok,
            "verify_ok": self.verify_ok,
            "pins_ok": self.pins_ok,
            "reasons": self.reasons,
            "problems": self.problems,
            "observed_pins": self.observed_pins,
            "runner": self.runner,
            "env_fingerprint": self.env_fingerprint,
            "ms": self.ms,
        }
        if include_output:
            d["baseline"] = self.baseline.to_dict() if self.baseline else None
            d["verify"] = self.verify.to_dict() if self.verify else None
        return d


def evaluate(receipt: dict) -> Evaluation:
    """Run pin checks + baseline + verify phases. Pure: does not mutate receipt."""
    t0 = time.monotonic()
    env = receipt.get("env") or {}
    env_fp = model.fingerprint_env(env)
    reasons: list[str] = []

    try:
        pins_ok, observed, pin_problems = check_pins(receipt)
    except Exception as e:  # sandbox unavailable
        return Evaluation(False, False, False, False, reasons=[f"sandbox error: {e}"], runner="error")
    if not pins_ok:
        reasons.extend(pin_problems)

    repro = receipt.get("repro") or {}
    baseline_spec = repro.get("baseline") or {}
    verify_spec = repro.get("verify") or {}

    baseline_res = None
    verify_res = None
    baseline_ok = False
    verify_ok = False
    runner = ""

    try:
        baseline_res = run_command(receipt, baseline_spec.get("shell", ""), phase_name="baseline")
        runner = baseline_res.runner
        baseline_ok, reason = check_expect(baseline_spec.get("expect") or {}, baseline_res)
        if not baseline_ok:
            reasons.append(f"baseline: {reason}")
    except Exception as e:
        reasons.append(f"baseline sandbox error: {e}")

    if pins_ok:
        try:
            verify_res = run_command(receipt, verify_spec.get("shell", ""), phase_name="verify")
            runner = verify_res.runner or runner
            verify_ok, reason = check_expect(verify_spec.get("expect") or {}, verify_res)
            if not verify_ok:
                reasons.append(f"verify: {reason}")
        except Exception as e:
            reasons.append(f"verify sandbox error: {e}")

    ok = bool(pins_ok and baseline_ok and verify_ok)
    ms = int((time.monotonic() - t0) * 1000)
    return Evaluation(
        ok=ok,
        baseline_ok=baseline_ok,
        verify_ok=verify_ok,
        pins_ok=pins_ok,
        reasons=reasons,
        problems=[],
        observed_pins=observed,
        baseline=baseline_res,
        verify=verify_res,
        runner=runner,
        env_fingerprint=env_fp,
        ms=ms,
    )


def apply_result(receipt: dict, ev: Evaluation, by: str = "cli", persist: bool = True) -> dict:
    """Update receipt state from an evaluation. Returns the receipt."""
    now = datetime.now(timezone.utc)
    now_s = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    validity = receipt.setdefault("validity", {})
    evidence = receipt.setdefault("evidence", {})
    ttl = int(validity.get("ttl_days") or 90)
    prev_status = validity.get("status", "draft")

    run = {
        "at": now_s,
        "ok": ev.ok,
        "baseline_ok": ev.baseline_ok,
        "verify_ok": ev.verify_ok,
        "pins_ok": ev.pins_ok,
        "runner": ev.runner or "unknown",
        "env_fingerprint": ev.env_fingerprint,
        "observed_pins": ev.observed_pins,
        "exit": ev.verify.exit if ev.verify else None,
        "out_hash": model.out_hash(
            (ev.verify.stdout if ev.verify else "") or "",
            (ev.verify.stderr if ev.verify else "") or "",
            ev.verify.exit if ev.verify else None,
        ),
        "ms": ev.ms,
        "by": by,
    }
    if ev.reasons:
        run["note"] = "; ".join(ev.reasons)[:400]
    runs = evidence.setdefault("runs", [])
    runs.append(run)
    if len(runs) > 30:
        del runs[:-30]

    if ev.ok:
        evidence["baseline_failed"] = True
        validity["status"] = "verified"
        validity["last_verified"] = now_s
        validity["expires_at"] = (now + timedelta(days=ttl)).strftime("%Y-%m-%dT%H:%M:%SZ")
        validity["status_reason"] = None
    elif not ev.pins_ok:
        # environment changed: knowledge may still hold elsewhere, but not here
        if prev_status == "verified":
            validity["status"] = "stale"
        validity["status_reason"] = "env pins mismatch: " + "; ".join(ev.reasons)[:300]
    else:
        if ev.baseline_ok and not ev.verify_ok:
            reason = "verify phase failed: " + "; ".join(ev.reasons)[:300]
        elif not ev.baseline_ok:
            reason = "baseline no longer reproduces: " + "; ".join(ev.reasons)[:300]
        else:
            reason = "; ".join(ev.reasons)[:300]
        validity["status"] = "broken" if prev_status != "draft" else "draft"
        validity["status_reason"] = reason
    return receipt


def refresh_staleness(receipt: dict) -> dict:
    """Mark verified receipts whose TTL elapsed as stale (no execution)."""
    v = receipt.setdefault("validity", {})
    if v.get("status") == "verified":
        exp = model.parse_iso(v.get("expires_at"))
        if exp is None or datetime.now(timezone.utc) > exp:
            v["status"] = "stale"
            v["status_reason"] = "TTL expired"
    return receipt

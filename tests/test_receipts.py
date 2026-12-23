"""Unit + e2e tests for receipts (pytest)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from receipts import model, verify
from receipts.sandbox import RunResult, check_expect
from receipts.store import Store


def test_normalize_masks_volatile_parts():
    a = model.normalize_message("Error at /home/gabriel/projects/x.py line 42: uuid 3f2a9c1e-1234-4abc-9def-0123456789ab at 2026-12-01T21:14:00Z")
    b = model.normalize_message("Error at /home/other/src/y.py line 7: uuid 11111111-2222-4333-8444-555555555555 at 2025-01-05T00:00:01Z")
    assert a == b
    assert model.normalize_message("File 'out.wav' already exists") == model.normalize_message("File 'other.mp3' already exists")
    assert model.fingerprint_error("ffmpeg", 222, "Value out of range") == model.fingerprint_error("FFmpeg", "222", "  value   out of range ")


def test_fingerprint_stable_and_distinct():
    fp1 = model.fingerprint_error("git", 128, "Author identity unknown")
    fp2 = model.fingerprint_error("git", 128, "Author identity unknown")
    fp3 = model.fingerprint_error("git", 1, "Author identity unknown")
    assert fp1 == fp2
    assert fp1 != fp3
    assert fp1.startswith("sha256:") and len(fp1) == 71


def test_schema_rejects_missing_pins(sample_receipt):
    r = json.loads(json.dumps(sample_receipt))
    del r["env"]["pins"]
    problems = model.validate_schema(r)
    assert problems


def test_semantic_requires_pin_commands(sample_receipt):
    r = json.loads(json.dumps(sample_receipt))
    r["env"]["pin_commands"] = {}
    model.fill_derived(r)
    problems = model.validate_semantics(r)
    assert any("pin_commands" in p for p in problems)


def test_check_expect():
    assert check_expect({"exit": 0}, RunResult(0, "ok", "", 1))[0]
    assert not check_expect({"exit": 2}, RunResult(0, "ok", "", 1))[0]
    assert check_expect({"exit": "nonzero"}, RunResult(1, "", "", 1))[0]
    assert check_expect({"exit": 0, "match": "out of range"}, RunResult(0, "Value out of range", "", 1))[0]
    assert not check_expect({"exit": 0, "nomatch": "error"}, RunResult(0, "some error", "", 1))[0]
    assert not check_expect({"exit": 0}, RunResult(None, "", "", 1, timed_out=True))[0]


@pytest.mark.skipif(not shutil.which("bwrap"), reason="bwrap not installed")
def test_e2e_add_verify_and_search(tmp_path):
    store = Store(tmp_path / "receipts")
    receipt = {
        "schema_version": 1,
        "id": model.new_id(),
        "title": "tr fails when 1 equals 1 in test fixture",
        "claim": "Fixture receipt: baseline prints bad and verify prints good for the e2e test.",
        "tags": ["fixture"],
        "language": "bash",
        "trigger": {"kind": "behavior", "tool": "echo", "exit": 0, "sample": "fixture baseline bad output"},
        "env": {
            "sandbox": {"kind": "host-bwrap"},
            "os": "linux",
            "arch": "x86_64",
            "pins": {"coreutils": "9"},
            "pin_commands": {"coreutils": "echo coreutils 9"},
        },
        "repro": {
            "fixture": {},
            "timeout_s": 30,
            "baseline": {"shell": "echo baseline_bad", "expect": {"exit": 0, "match": "baseline_bad"}},
            "verify": {"shell": "echo verify_good && exit 0", "expect": {"exit": 0, "match": "verify_good"}},
        },
        "fix": {"kind": "patch", "summary": "nothing to fix", "applies_to": "test"},
        "evidence": {"baseline_failed": False, "runs": []},
        "validity": {"ttl_days": 30, "status": "draft", "last_verified": None, "expires_at": None, "status_reason": None},
        "provenance": {"author": "test"},
        "license": "CC0-1.0",
    }
    model.fill_derived(receipt)
    store.save(receipt, validate=False)
    ev = verify.evaluate(receipt)
    assert ev.ok, ev.reasons
    verify.apply_result(receipt, ev, by="test")
    store.save(receipt)
    assert receipt["validity"]["status"] == "verified"
    assert receipt["evidence"]["baseline_failed"] is True

    hits = store.search(query="fixture baseline")
    assert hits and hits[0]["id"] == receipt["id"]
    hits = store.search(error_text="fixture baseline bad output")
    assert hits and hits[0]["score"] >= 1000

    # break the verify phase -> broken, kept as history, excluded from default search
    receipt["repro"]["verify"]["shell"] = "echo nope && exit 3"
    ev = verify.evaluate(receipt)
    verify.apply_result(receipt, ev, by="test")
    store.save(receipt)
    assert receipt["validity"]["status"] == "broken"
    assert store.search(query="fixture baseline") == []
    assert store.search(query="fixture baseline", include_broken=True)


@pytest.fixture
def sample_receipt():
    return {
        "schema_version": 1,
        "id": "rcpt_" + model.ulid(),
        "title": "sample title here",
        "claim": "something claim-like and long enough",
        "trigger": {"kind": "error", "tool": "x", "exit": 1, "sample": "boom"},
        "env": {
            "sandbox": {"kind": "host-bwrap"},
            "pins": {"x": "1"},
            "pin_commands": {"x": "x --version"},
        },
        "repro": {
            "baseline": {"shell": "false", "expect": {"exit": "nonzero"}},
            "verify": {"shell": "true", "expect": {"exit": 0}},
        },
        "fix": {"kind": "patch", "summary": "fix it"},
        "evidence": {"baseline_failed": False, "runs": []},
        "validity": {"ttl_days": 30, "status": "draft"},
        "provenance": {"author": "test"},
        "license": "CC0-1.0",
    }

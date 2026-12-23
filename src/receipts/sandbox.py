"""Sandboxed execution of receipt phases.

Receipt commands are UNTRUSTED DATA. Every run goes through bwrap (host, read-only
rootfs + no network + tmpfs /tmp) or docker (--network none, no caps, limits).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, asdict
from pathlib import Path

DEFAULT_TIMEOUT_S = 60


@dataclass
class RunResult:
    exit: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False
    runner: str = ""

    @property
    def output(self) -> str:
        return (self.stdout or "") + "\n" + (self.stderr or "")

    def to_dict(self) -> dict:
        return asdict(self)


def _tail(s: str, n: int = 8000) -> str:
    if len(s) <= n:
        return s
    return "...[truncated]...\n" + s[-n:]


def sandbox_dir(root: Path | None = None) -> Path:
    base = root or Path(os.environ.get("RECEIPTS_SANDBOX", "")) if os.environ.get("RECEIPTS_SANDBOX") else None
    if base is None:
        repo = Path(__file__).resolve().parents[2]
        base = repo / ".sandbox"
    d = Path(base)
    d.mkdir(parents=True, exist_ok=True)
    return d


class SandboxError(RuntimeError):
    pass


def _prepare_workdir(receipt: dict, phase_name: str) -> tuple[Path, Path]:
    rid = receipt.get("id", "draft")
    base = sandbox_dir() / "runs" / rid
    if base.exists():
        shutil.rmtree(base, ignore_errors=True)
    wd = base / phase_name
    wd.mkdir(parents=True, exist_ok=True)
    (wd / "home").mkdir(exist_ok=True)
    fixture = (receipt.get("repro") or {}).get("fixture") or {}
    for rel, content in fixture.items():
        rel = rel.lstrip("/")
        if ".." in Path(rel).parts:
            raise SandboxError(f"fixture path escapes workdir: {rel}")
        dest = wd / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    return base, wd


def _run_bwrap(wd: Path, script: str, timeout_s: int) -> RunResult:
    if not shutil.which("bwrap"):
        raise SandboxError("bwrap not found on host")
    script_path = wd / ".rcpt_phase.sh"
    script_path.write_text(script, encoding="utf-8")
    cmd = [
        "bwrap",
        "--ro-bind", "/", "/",
        "--dev", "/dev",
        "--proc", "/proc",
        "--tmpfs", "/tmp",
        "--bind", str(wd), "/tmp/work",
        "--chdir", "/tmp/work",
        "--unshare-net",
        "--unshare-pid",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--setenv", "PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "--setenv", "HOME", "/tmp/work/home",
        "--setenv", "TMPDIR", "/tmp",
        "--setenv", "LANG", "C.UTF-8",
        "--setenv", "LC_ALL", "C.UTF-8",
        "--setenv", "RECEIPTS_SANDBOX", "1",
        "--", "/bin/bash", "/tmp/work/.rcpt_phase.sh",
    ]
    t0 = time.monotonic()
    timed_out = False
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        code = p.returncode
        out, err = p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        code = None
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = (e.stderr or b"").decode("utf-8", "replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
    ms = int((time.monotonic() - t0) * 1000)
    return RunResult(code, _tail(out), _tail(err), ms, timed_out, "bwrap")


def _run_docker(wd: Path, script: str, timeout_s: int, image: str) -> RunResult:
    if not shutil.which("docker"):
        raise SandboxError("docker not found on host")
    script_path = wd / ".rcpt_phase.sh"
    script_path.write_text(script, encoding="utf-8")
    name = "rcpt-" + hashlib.sha256(os.urandom(16)).hexdigest()[:12]
    cmd = [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--memory", "512m", "--cpus", "1", "--pids-limit", "128",
        "-v", f"{wd}:/work:rw",
        "-w", "/work",
        "-e", "HOME=/work/home", "-e", "TMPDIR=/tmp", "-e", "LANG=C.UTF-8",
        "-e", "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        image, "sh", "/work/.rcpt_phase.sh",
    ]
    t0 = time.monotonic()
    timed_out = False
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        code = None
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = (e.stderr or b"").decode("utf-8", "replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
    ms = int((time.monotonic() - t0) * 1000)
    return RunResult(code, _tail(out), _tail(err), ms, timed_out, "docker")


def run_command(receipt: dict, script: str, phase_name: str = "phase", timeout_s: int | None = None) -> RunResult:
    """Run one shell script for a receipt in its declared sandbox, fresh workdir."""
    timeout = timeout_s or int((receipt.get("repro") or {}).get("timeout_s") or DEFAULT_TIMEOUT_S)
    _base, wd = _prepare_workdir(receipt, phase_name)
    env = receipt.get("env") or {}
    sb = env.get("sandbox") or {"kind": "host-bwrap"}
    kind = sb.get("kind", "host-bwrap")
    if kind == "docker":
        return _run_docker(wd, script, timeout, sb["image"])
    if kind == "host-bwrap":
        return _run_bwrap(wd, script, timeout)
    raise SandboxError(f"unknown sandbox kind: {kind}")


def check_expect(expect: dict, res: RunResult) -> tuple[bool, str]:
    """Evaluate an expectation block against a run result."""
    if res.timed_out:
        return False, f"timed out after {res.duration_ms} ms"
    want_exit = expect.get("exit")
    ok = True
    reason = ""
    if want_exit == "zero":
        ok = res.exit == 0
        if not ok:
            reason = f"expected exit 0, got {res.exit}"
    elif want_exit == "nonzero":
        ok = res.exit not in (0, None)
        if not ok:
            reason = f"expected nonzero exit, got {res.exit}"
    elif isinstance(want_exit, int):
        ok = res.exit == want_exit
        if not ok:
            reason = f"expected exit {want_exit}, got {res.exit}"
    if ok and expect.get("match"):
        if not re.search(expect["match"], res.output, re.I | re.M):
            ok = False
            reason = f"output does not match /{expect['match']}/"
    if ok and expect.get("nomatch"):
        if re.search(expect["nomatch"], res.output, re.I | re.M):
            ok = False
            reason = f"output unexpectedly matches /{expect['nomatch']}/"
    return ok, reason


def check_pins(receipt: dict) -> tuple[bool, dict, list[str]]:
    """Run env.pin_commands inside the sandbox; verify each pin string appears."""
    env = receipt.get("env") or {}
    pins = env.get("pins") or {}
    cmds = env.get("pin_commands") or {}
    observed: dict[str, str] = {}
    problems: list[str] = []
    for name, want in pins.items():
        cmd = cmds.get(name)
        if not cmd:
            problems.append(f"{name}: no pin_command")
            continue
        res = run_command(receipt, cmd, phase_name=f"pin-{name}", timeout_s=30)
        first = ""
        for line in (res.stdout or "").splitlines():
            if line.strip():
                first = line.strip()
                break
        observed[name] = first[:200]
        if res.exit != 0:
            problems.append(f"{name}: pin command failed (exit {res.exit})")
        elif want.lower() not in (res.stdout or "").lower():
            problems.append(f"{name}: expected {want!r}, observed {first!r}")
    return (len(problems) == 0), observed, problems

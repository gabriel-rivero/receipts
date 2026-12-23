"""Corpus store: load/save/search receipts on disk."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from . import model
from .verify import refresh_staleness

REPO_ROOT = Path(__file__).resolve().parents[2]


def default_root() -> Path:
    env = os.environ.get("RECEIPTS_DIR")
    if env:
        return Path(env).expanduser()
    repo_corpus = REPO_ROOT / "receipts"
    if repo_corpus.is_dir() and any(repo_corpus.glob("rcpt_*.json")):
        return repo_corpus
    # installed mode (uvx / pip): keep a writable copy under XDG data dir,
    # seeded from the corpus bundled in the package
    data_dir = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "receipts" / "corpus"
    bundled = Path(__file__).resolve().parent / "_corpus"
    if not any(data_dir.glob("rcpt_*.json")) and bundled.is_dir():
        import shutil

        data_dir.mkdir(parents=True, exist_ok=True)
        for p in bundled.glob("rcpt_*.json"):
            shutil.copy2(p, data_dir / p.name)
    return data_dir


class StoreError(RuntimeError):
    pass


class Store:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else default_root()
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, rid: str) -> Path:
        if not re.fullmatch(r"rcpt_[0-9a-z]{26}", rid):
            raise StoreError(f"invalid receipt id: {rid!r}")
        return self.root / f"{rid}.json"

    def ids(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("rcpt_*.json"))

    def load(self, rid: str) -> dict:
        p = self.path_for(rid)
        if not p.exists():
            raise StoreError(f"receipt not found: {rid}")
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, receipt: dict, validate: bool = True) -> dict:
        model.fill_derived(receipt)
        if validate:
            model.validate(receipt)
        rid = receipt["id"]
        model.write_atomic(self.path_for(rid), json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
        return receipt

    def delete(self, rid: str) -> None:
        p = self.path_for(rid)
        if p.exists():
            p.unlink()

    def all(self, refresh: bool = True) -> list[dict]:
        out = []
        for rid in self.ids():
            try:
                r = self.load(rid)
            except Exception:
                continue
            if refresh:
                refresh_staleness(r)
            out.append(r)
        return out

    # ------------------------------------------------------------- search
    _TOKEN = re.compile(r"[a-z0-9_.+-]{2,}")

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return Store._TOKEN.findall((text or "").lower())

    def search(
        self,
        query: str = "",
        error_text: str = "",
        language: str = "",
        tool: str = "",
        include_stale: bool = False,
        include_broken: bool = False,
        limit: int = 5,
    ) -> list[dict]:
        receipts = self.all()
        q_tokens = self._tokens(query)
        e_tokens = self._tokens(error_text)
        scored: list[tuple[float, dict]] = []
        for r in receipts:
            v = r.get("validity") or {}
            status = v.get("status")
            stale = model.is_stale(r)
            if status == "draft":
                continue
            if status == "broken":
                if not include_broken:
                    continue
            elif stale or status == "stale":
                if not include_stale:
                    continue
            trig = r.get("trigger") or {}
            score = 0.0
            if error_text:
                # exact fingerprint match for this receipt's tool/exit
                fp = model.fingerprint_error(trig.get("tool", ""), trig.get("exit"), error_text)
                if fp == trig.get("fingerprint"):
                    score += 1000
                else:
                    sample_tokens = set(self._tokens(trig.get("sample", "")))
                    overlap = set(e_tokens) & sample_tokens
                    if sample_tokens:
                        score += 60 * len(overlap) / max(1, min(len(sample_tokens), max(1, len(set(e_tokens)))))
                score += 20 * len(set(e_tokens) & set(self._tokens(trig.get("sample", "")))) / max(1, len(set(e_tokens)) or 1)
            if tool and trig.get("tool", "").lower() == tool.lower():
                score += 80
            if language and (r.get("language") or "").lower() == language.lower():
                score += 40
            if q_tokens:
                fields = [
                    (r.get("title", ""), 4.0),
                    (r.get("claim", ""), 3.0),
                    ((r.get("fix") or {}).get("summary", ""), 2.0),
                    (" ".join(r.get("tags") or []), 2.5),
                    (trig.get("sample", ""), 2.0),
                    ((r.get("fix") or {}).get("snippet", ""), 1.0),
                ]
                total = 0.0
                qt = set(q_tokens)
                for text, w in fields:
                    toks = set(self._tokens(text))
                    hit = len(qt & toks)
                    if hit:
                        total += w * (hit / max(1, len(qt)))
                score += total * 10
            if score > 0:
                scored.append((score, r))
        scored.sort(key=lambda x: (-x[0], x[1].get("validity", {}).get("last_verified") or ""))
        out = []
        for score, r in scored[: max(0, limit)]:
            c = model.card(r)
            c["score"] = round(score, 1)
            out.append(c)
        return out

    def by_fingerprint(self, fp: str) -> list[dict]:
        return [r for r in self.all() if (r.get("trigger") or {}).get("fingerprint") == fp]

    # ------------------------------------------------------------- stats
    def stats(self) -> dict:
        rs = self.all()
        by_status: dict[str, int] = {}
        by_lang: dict[str, int] = {}
        by_tool: dict[str, int] = {}
        for r in rs:
            st = (r.get("validity") or {}).get("status", "?")
            by_status[st] = by_status.get(st, 0) + 1
            lang = r.get("language") or "unknown"
            by_lang[lang] = by_lang.get(lang, 0) + 1
            tool = (r.get("trigger") or {}).get("tool", "unknown")
            by_tool[tool] = by_tool.get(tool, 0) + 1
        return {
            "total": len(rs),
            "by_status": by_status,
            "by_language": by_lang,
            "by_tool": by_tool,
            "generated_at": model.now_iso(),
        }

    def index(self) -> dict:
        cards = [model.card(r) for r in self.all()]
        cards.sort(key=lambda c: (-(c.get("status") == "verified" and c.get("verified_by_execution")), c.get("title") or ""))
        return {
            "schema": "receipts-index-v1",
            "generated_at": model.now_iso(),
            "count": len(cards),
            "receipts": cards,
            "stats": self.stats(),
        }

"""Static index generator: index.json + index.html + one JSON per receipt."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import model
from .store import Store

INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>receipts — verified code knowledge</title>
<style>
  :root { color-scheme: dark; --bg:#0d1117; --panel:#161b22; --line:#30363d; --fg:#e6edf3; --mut:#8b949e; --ok:#3fb950; --warn:#d29922; --bad:#f85149; --acc:#58a6ff; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace; }
  header { padding:28px 20px 18px; border-bottom:1px solid var(--line); max-width:1100px; margin:0 auto; }
  h1 { margin:0 0 6px; font-size:22px; letter-spacing:-0.5px; }
  .sub { color:var(--mut); font-size:13px; }
  main { max-width:1100px; margin:0 auto; padding:18px 20px 60px; }
  .bar { display:flex; gap:10px; flex-wrap:wrap; margin:16px 0; }
  input, select { background:var(--panel); color:var(--fg); border:1px solid var(--line); padding:8px 10px; border-radius:6px; font:inherit; }
  input { flex:1; min-width:220px; }
  .stats { display:flex; gap:18px; flex-wrap:wrap; color:var(--mut); font-size:12px; margin-bottom:8px; }
  article { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:14px 16px; margin:12px 0; }
  article h2 { margin:0 0 4px; font-size:16px; }
  .meta { display:flex; gap:10px; flex-wrap:wrap; align-items:center; font-size:12px; color:var(--mut); margin-bottom:8px; }
  .pill { padding:1px 7px; border-radius:20px; border:1px solid var(--line); }
  .verified { color:var(--ok); border-color:var(--ok); }
  .stale { color:var(--warn); border-color:var(--warn); }
  .broken { color:var(--bad); border-color:var(--bad); }
  .claim { margin:6px 0; }
  pre { background:#0b0f14; border:1px solid var(--line); border-radius:6px; padding:10px; overflow:auto; font-size:13px; white-space:pre-wrap; word-break:break-word; }
  a { color:var(--acc); }
  details summary { cursor:pointer; color:var(--acc); font-size:13px; }
  .empty { color:var(--mut); padding:30px 0; text-align:center; }
</style>
</head>
<body>
<header>
  <h1>receipts</h1>
  <div class="sub">Executable code knowledge: each entry was <b>re-run in a sandbox</b>, pins its env, and expires unless re-verified. <a href="index.json">index.json</a> · <a href="https://github.com/gabriel-rivero/receipts">source</a></div>
</header>
<main>
  <div class="stats" id="stats"></div>
  <div class="bar">
    <input id="q" placeholder="search: error text, tool, keyword…" autofocus>
    <select id="lang"><option value="">all languages</option></select>
    <select id="status"><option value="">all statuses</option><option>verified</option><option>stale</option><option>broken</option></select>
  </div>
  <div id="list"></div>
</main>
<script>
let DATA = null;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function load(){
  const res = await fetch("index.json", {cache:"no-store"});
  DATA = await res.json();
  const st = DATA.stats || {};
  document.getElementById("stats").innerHTML =
    `<span>${DATA.count} receipts</span><span>${st.by_status?.verified||0} verified</span><span>${st.by_status?.stale||0} stale</span><span>${st.by_status?.broken||0} broken</span><span>generated ${esc(DATA.generated_at)}</span>`;
  const langs = [...new Set(DATA.receipts.map(r => r.language).filter(Boolean))].sort();
  document.getElementById("lang").innerHTML += langs.map(l => `<option>${esc(l)}</option>`).join("");
  render();
}
function score(r, toks){
  if(!toks.length) return 1;
  const hay = [r.title, r.claim, r.tool, r.error_sample, r.fix_summary, r.fix_snippet, (r.tags||[]).join(" ")].join(" ").toLowerCase();
  return toks.reduce((a,t)=>a+(hay.includes(t)?1:0),0);
}
function render(){
  const q = document.getElementById("q").value.trim().toLowerCase();
  const lang = document.getElementById("lang").value;
  const status = document.getElementById("status").value;
  const toks = q.split(/\s+/).filter(Boolean);
  const rows = DATA.receipts
    .filter(r => (!lang || r.language===lang) && (!status || r.status===status))
    .map(r => ({r, s: score(r, toks)}))
    .filter(x => x.s > 0)
    .sort((a,b) => b.s - a.s);
  const list = document.getElementById("list");
  if(!rows.length){ list.innerHTML = '<div class="empty">no receipts match</div>'; return; }
  list.innerHTML = rows.map(({r}) => `
    <article>
      <h2>${esc(r.title)}</h2>
      <div class="meta">
        <span class="pill ${esc(r.status)}">${esc(r.status)}</span>
        <span>${esc(r.language||'')}</span><span>${esc(r.tool||'')}</span>
        ${r.exit!==undefined?`<span>exit ${esc(r.exit)}</span>`:''}
        <span>verified ${esc(r.last_verified||'never')}${r.age_days!=null?` (${r.age_days}d ago)`:''}</span>
        <span>expires ${esc(r.expires_at||'-')}</span>
      </div>
      <div class="claim">${esc(r.claim)}</div>
      <details><summary>fix · repro · pins</summary>
        <p><b>${esc(r.fix_kind||'')}</b> ${esc(r.fix_summary||'')}</p>
        ${r.fix_snippet?`<pre>${esc(r.fix_snippet)}</pre>`:''}
        <p>pins: <code>${esc(JSON.stringify(r.pins||{}))}</code> · applies_to: <code>${esc(r.applies_to||'?')}</code></p>
        <p>error sample: <code>${esc(r.error_sample||'')}</code></p>
        <p>fingerprint: <code>${esc(r.trigger_fingerprint||'')}</code></p>
        <p>${r.doc?`<a href="${esc(r.doc)}" rel="noreferrer">first-party doc</a> · `:''}<a href="receipts/${esc(r.id)}.json">receipt json</a></p>
      </details>
    </article>`).join("");
}
document.getElementById("q").addEventListener("input", render);
document.getElementById("lang").addEventListener("change", render);
document.getElementById("status").addEventListener("change", render);
load();
</script>
</body>
</html>
"""


def export_site(store: Store, dest: Path) -> dict:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    idx = store.index()
    (dest / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
    (dest / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    rdir = dest / "receipts"
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True)
    for r in store.all():
        (rdir / f"{r['id']}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    # a tiny machine-readable feed
    with (dest / "corpus.jsonl").open("w", encoding="utf-8") as f:
        for r in store.all():
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return {
        "count": idx["count"],
        "index": str(dest / "index.json"),
        "html": str(dest / "index.html"),
        "stats": idx["stats"]["by_status"],
    }

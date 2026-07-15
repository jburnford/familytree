"""Generational migration map for one person's full ancestry.

    python3 make_genmap.py out/ancestry_cameron_clark_clifford_burns.json

Design (locked with the historian + dataviz method):
  * an ARC is one generation's move: parent's birthplace -> child's birthplace
  * a DOT grows with each generation that stayed put -- four Burns generations in
    Maitland beat a one-generation stop in Scotsguard (dot area ~ births revealed)
  * four categorical branch colours = the four grandparent lines, fixed slot order,
    validated with the dataviz palette script on these exact surfaces
    (light WARN on slots 2-3 -> relief: legend + generation panel + direct labels)
  * a generation stepper accumulates arcs outward from the root; play = slow reveal
  * gaps (unknown/ungrounded birthplaces) are counted and listed, never hidden
Self-contained: coastline + data inlined; no external requests.
"""

import json
import os
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "out/ancestry_cameron_clark_clifford_burns.json"
data = json.load(open(SRC, encoding="utf-8"))
world = json.load(open("assets/world.geojson", encoding="utf-8"))

# who is NOT linked by any arc or stay, and why -- the map must show this itself
def _mappable(e):
    f, t = e.get("from"), e.get("to")
    if f and t:                               # an arc: both ends need coordinates
        return all(x.get("lat") not in (None, "") for x in (f, t))
    return e.get("lat") not in (None, "")     # a stay: its one place does
linked = set()
for e in data["arcs"] + data["stays"]:
    if _mappable(e):                          # a coordless edge cannot draw, so it
        linked.add(e["parent"]); linked.add(e["child"])   # must not count as linked
unlinked = []
for p in data["people"]:
    if p["gen"] == 0 or p["id"] in linked:
        continue
    b = p.get("birth") or {}
    reason = ("no birth event in the records" if not b else
              "birth has no place recorded" if not b.get("place_raw") else
              f"birthplace \u2018{b['place_raw'][:38]}\u2019 not grounded yet" if not b.get("qid")
              else "own birthplace fine \u2014 no parent or child is mappable yet")
    unlinked.append({"id": p["id"], "name": p["name"], "gen": p["gen"],
                     "branches": p.get("branches") or [], "reason": reason})
unlinked.sort(key=lambda u: (u["gen"], u["name"]))
data["unlinked"] = unlinked

first = data["root"]["name"].split()[0]
n_anc = len(data["people"]) - 1
n_grounded = sum(1 for p in data["people"] if (p.get("birth") or {}).get("qid"))
years = [p["birth"]["year"] for p in data["people"]
         if p.get("birth") and p["birth"].get("year")]

HTML = """<title>__FIRST__’s __GENS__ generations</title>
<style>
  /* palette.md tokens + map surfaces; series slots validated on THESE surfaces */
  :root{
    --surface:#fcfcfb; --page:#f9f9f7; --ink:#0b0b0b; --ink2:#52514e;
    --muted:#898781; --grid:#e1e0d9; --line:#c3c2b7;
    --sea:#eef2f4; --land:#e5dfd6; --coast:#c9c0b4; --halo:#fcfcfb;
    --s1:#2a78d6; --s2:#1baf7a; --s3:#eda100; --s4:#e34948;
  }
  @media (prefers-color-scheme: dark){
    :root{ --surface:#1a1a19; --page:#0d0d0d; --ink:#ffffff; --ink2:#c3c2b7;
      --muted:#898781; --grid:#2c2c2a; --line:#383835;
      --sea:#12171a; --land:#2b2620; --coast:#4a4239; --halo:#12171a;
      --s1:#3987e5; --s2:#199e70; --s3:#c98500; --s4:#e66767; }
  }
  :root[data-theme="dark"]{ --surface:#1a1a19; --page:#0d0d0d; --ink:#ffffff;
    --ink2:#c3c2b7; --muted:#898781; --grid:#2c2c2a; --line:#383835;
    --sea:#12171a; --land:#2b2620; --coast:#4a4239; --halo:#12171a;
    --s1:#3987e5; --s2:#199e70; --s3:#c98500; --s4:#e66767; }
  :root[data-theme="light"]{ --surface:#fcfcfb; --page:#f9f9f7; --ink:#0b0b0b;
    --ink2:#52514e; --muted:#898781; --grid:#e1e0d9; --line:#c3c2b7;
    --sea:#eef2f4; --land:#e5dfd6; --coast:#c9c0b4; --halo:#fcfcfb;
    --s1:#2a78d6; --s2:#1baf7a; --s3:#eda100; --s4:#e34948; }

  *{box-sizing:border-box}
  body{margin:0;background:var(--page);color:var(--ink);
    font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
  .wrap{max-width:1180px;margin:0 auto;padding:22px 20px 48px}
  h1{font-size:1.35rem;margin:0 0 2px;font-weight:650;letter-spacing:-.01em}
  .sub{color:var(--ink2);font-size:.85rem;margin:0 0 14px}

  .bar{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:0 0 10px}
  .step{display:flex;gap:6px;align-items:center;background:var(--surface);
    border:1px solid var(--grid);border-radius:9px;padding:5px 8px}
  .step button{background:none;border:1px solid var(--line);color:var(--ink);
    border-radius:6px;min-width:30px;height:28px;cursor:pointer;font-size:14px}
  .step button:hover{border-color:var(--ink2)}
  .step button:disabled{opacity:.35;cursor:default}
  .step .lbl{font-variant-numeric:tabular-nums;font-size:.85rem;
    color:var(--ink2);min-width:112px;text-align:center}
  .legend{display:flex;gap:6px;flex-wrap:wrap}
  .chip{display:flex;gap:7px;align-items:center;background:var(--surface);
    border:1px solid var(--grid);border-radius:16px;padding:4px 12px;
    cursor:pointer;font-size:.82rem;color:var(--ink)}
  .chip .sw{width:10px;height:10px;border-radius:50%}
  .chip.dim{opacity:.38}
  .chip:hover{border-color:var(--ink2)}

  .mapbox{position:relative;background:var(--sea);border:1px solid var(--grid);
    border-radius:10px;overflow:hidden}
  svg{display:block;width:100%;height:auto;touch-action:none}
  .land{fill:var(--land);stroke:var(--coast);stroke-width:.35;
    vector-effect:non-scaling-stroke}
  .arc{fill:none;stroke-width:2;vector-effect:non-scaling-stroke;
    stroke-linecap:round;transition:opacity .35s}
  .arc.new{stroke-width:3.5}
  .arcHit{fill:none;stroke:transparent;stroke-width:12;
    vector-effect:non-scaling-stroke;cursor:pointer}
  .dot.isoseed{stroke:var(--ink);stroke-width:3}
  .dot{stroke:var(--halo);stroke-width:2;vector-effect:non-scaling-stroke;
    cursor:pointer;transition:opacity .35s}
  .plbl{font-size:10.5px;fill:var(--ink2);paint-order:stroke;stroke:var(--halo);
    stroke-width:3px;pointer-events:none}
  .hint{position:absolute;bottom:8px;right:12px;color:var(--muted);font-size:11px}
  .ctl{position:absolute;top:10px;right:10px;display:flex;gap:6px}
  .ctl button{background:var(--surface);color:var(--ink);border:1px solid var(--grid);
    width:30px;height:30px;border-radius:6px;font-size:15px;cursor:pointer}

  .panel{margin-top:14px;background:var(--surface);border:1px solid var(--grid);
    border-radius:10px;padding:14px 16px}
  .panel h2{margin:0 0 8px;font-size:.95rem;font-weight:650}
  .glist{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));
    gap:4px 18px;font-size:.83rem}
  .prow{display:flex;gap:8px;align-items:baseline;padding:2px 0}
  .prow .sw{width:9px;height:9px;border-radius:50%;flex:none;position:relative;top:1px}
  .prow .nm{color:var(--ink)}
  .prow .meta{color:var(--muted);font-size:.76rem;white-space:nowrap;
    overflow:hidden;text-overflow:ellipsis}
  .prow.gap .nm{color:var(--muted)}
  .unl{font-size:.65rem;padding:1px 6px;border-radius:8px;background:rgba(180,83,9,.16);color:var(--warn);font-weight:600}
  .gapnote{margin-top:10px;color:var(--muted);font-size:.78rem}

  #tip{position:fixed;pointer-events:none;opacity:0;transition:opacity .1s;z-index:9;
    background:var(--surface);border:1px solid var(--grid);border-radius:8px;
    padding:9px 12px;max-width:300px;box-shadow:0 6px 22px rgba(0,0,0,.18);
    font-size:.8rem;color:var(--ink2)}
  #tip b{color:var(--ink)}
  #tip .sw{display:inline-block;width:9px;height:9px;border-radius:50%;
    margin-right:5px;position:relative;top:1px}
</style>

<div class="wrap">
  <h1>__FIRST__’s __GENS__ generations</h1>
  <p class="sub">Each arc is one generation’s move — from where a parent was born to
    where their child was born. Dots grow for every generation that stayed.
    __NANC__ ancestors, __Y0__–__Y1__; __NGROUND__ grounded birthplaces; <b>__NUNL__ not yet linked</b> (listed below).</p>

  <div class="bar">
    <div class="step">
      <button id="prev" title="Back one generation">◀</button>
      <span class="lbl" id="genlbl"></span>
      <button id="next" title="Out one generation">▶</button>
      <button id="play" title="Play" style="min-width:52px">▶ play</button>
    </div>
    <div class="legend" id="legend"></div>
  </div>

  <div class="mapbox">
    <svg id="map" viewBox="0 0 1000 520" preserveAspectRatio="xMidYMid meet"></svg>
    <div class="ctl">
      <button id="zin">+</button><button id="zout">−</button>
      <button id="zrst" style="width:auto;padding:0 8px;font-size:11px">fit</button>
    </div>
    <div class="hint">click a circle to isolate its lineage · click water to release · scroll to zoom at cursor · drag to pan</div>
    <div id="isoinfo" style="display:none;position:absolute;top:10px;left:10px;
      background:var(--surface);border:1px solid var(--grid);border-radius:7px;
      padding:5px 11px;font-size:.78rem;color:var(--ink2)"></div>
  </div>

  <div class="panel">
    <details id="unlbox">
      <summary style="cursor:pointer;font-weight:650">Not yet linked: __NUNL__ ancestors — every one, with the reason</summary>
      <div class="glist" id="unllist" style="margin-top:8px"></div>
    </details>
    <hr style="border:none;border-top:1px solid var(--grid);margin:12px 0">
    <h2 id="ptitle"></h2>
    <div class="glist" id="glist"></div>
    <div class="gapnote" id="gapnote"></div>
  </div>
</div>
<div id="tip"></div>

<script>
const DATA = __DATA__, WORLD = __WORLD__;
const UNLINKED_IDS = new Set((DATA.unlinked||[]).map(u=>u.id));
const BR = DATA.branches;                       // fixed slot order = grandparent order
const COL = i => `var(--s${(i % 4) + 1})`;
const colOf = names => {
  const b = (names && names[0]) || null;
  const i = BR.indexOf(b);
  return i >= 0 ? COL(i) : "var(--muted)";      // root + parents: neutral ink
};

// ---------- projection: equirectangular, fit to the used coordinates ----------
const pts = [];
DATA.people.forEach(p => { const b = p.birth;
  if (b && b.qid && b.lat != null) pts.push([+b.lon, +b.lat]); });
const W = 1000, H = 520, pad = 5;
let x0 = Math.min(...pts.map(p => p[0])) - pad, x1 = Math.max(...pts.map(p => p[0])) + pad;
let y0 = Math.min(...pts.map(p => p[1])) - pad, y1 = Math.max(...pts.map(p => p[1])) + pad;
{ const t = W / H, w = x1 - x0, h = y1 - y0;
  if (w / h < t) { const a = (h * t - w) / 2; x0 -= a; x1 += a; }
  else           { const a = (w / t - h) / 2; y0 -= a; y1 += a; } }
const px = lo => (lo - x0) / (x1 - x0) * W;
const py = la => (y1 - la) / (y1 - y0) * H;

const svg = document.getElementById('map'), NS = 'http://www.w3.org/2000/svg';
const gLand = document.createElementNS(NS,'g'), gArc = document.createElementNS(NS,'g'),
      gDot  = document.createElementNS(NS,'g'), gLbl = document.createElementNS(NS,'g');
svg.append(gLand, gArc, gDot, gLbl);
const poly = rr => rr.map(r => 'M' + r.map(c => px(c[0]).toFixed(1) + ',' +
                py(c[1]).toFixed(1)).join('L') + 'Z').join('');
for (const f of WORLD.features){
  const g = f.geometry; let d = '';
  if (g.type === 'Polygon') d = poly(g.coordinates);
  else if (g.type === 'MultiPolygon') d = g.coordinates.map(poly).join('');
  if (!d) continue;
  const p = document.createElementNS(NS,'path');
  p.setAttribute('d', d); p.setAttribute('class','land'); gLand.appendChild(p);
}

// ---------- state ----------
const MAXG = DATA.max_gen;
let gen = 1;                                    // generations revealed (1 = parents)
let focus = null;                               // branch isolate, or null
let playing = null;

const tip = document.getElementById('tip');
function showTip(ev, html){
  tip.innerHTML = html; tip.style.opacity = 1;
  tip.style.left = Math.min(ev.clientX + 14, innerWidth - 316) + 'px';
  tip.style.top  = (ev.clientY + 14) + 'px';
}
const hideTip = () => tip.style.opacity = 0;

const fmt = y => y == null ? '?' : y;
const visBranch = brs => focus == null ||
  (brs && brs.length ? brs.includes(focus) : true);  // neutral gens always visible

// ---------- arcs (one path + one fat invisible hit path each) ----------
function arcPath(a){
  const ax = px(+a.from.lon), ay = py(+a.from.lat);
  const bx = px(+a.to.lon),   by = py(+a.to.lat);
  const dx = bx - ax, dy = by - ay, d = Math.hypot(dx, dy) || 1;
  const k = Math.min(0.22 * d, 46);             // gentle great-circle-ish bulge
  const mx = (ax + bx) / 2 - dy / d * k, my = (ay + by) / 2 + dx / d * k;
  return `M${ax.toFixed(1)},${ay.toFixed(1)} Q${mx.toFixed(1)},${my.toFixed(1)} ` +
         `${bx.toFixed(1)},${by.toFixed(1)}`;
}
// an arc needs BOTH endpoints on the map; +null is 0 in JS and would silently
// plot a phantom migration to 0°,0° in the Gulf of Guinea
const ARCS = DATA.arcs.filter(a =>
  a.from.lat != null && a.to.lat != null &&
  a.from.lat !== "" && a.to.lat !== "");
// full parent->child graph for lineage tracing: arcs + stays + gaps, so the chain
// survives even where a step has no mappable move
const EDGES = DATA.arcs.map(e => ({...e, kind:'arc'}))
  .concat(DATA.stays.map(e => ({...e, kind:'stay'})),
          DATA.gaps.map(e => ({...e, kind:'gap'})));
const childEdges = new Map(), parentEdges = new Map();
const _push = (m,k,e) => { const a=m.get(k); if (a) a.push(e); else m.set(k,[e]); };
for (const e of EDGES){ _push(childEdges, e.parent, e); _push(parentEdges, e.child, e); }
const PEOPLE_BY_ID = new Map(DATA.people.map(p => [p.id, p]));

let iso = null;    // {people:Set, edges:Set, label, seedQid, seedCount}
let CUR_DOTS = [];  // dots of the current render, for central click routing
function collectChain(seedIds){
  const P = new Set(seedIds), E = new Set();
  let stack = [...seedIds];                 // descend: how they connect to the root
  while (stack.length){
    const id = stack.pop();
    for (const e of (childEdges.get(id) || []))
      if (!E.has(e)){ E.add(e); if (!P.has(e.child)){ P.add(e.child); stack.push(e.child); } }
  }
  stack = [...seedIds];                     // ascend: where their line came from
  while (stack.length){
    const id = stack.pop();
    for (const e of (parentEdges.get(id) || []))
      if (!E.has(e)){ E.add(e); if (!P.has(e.parent)){ P.add(e.parent); stack.push(e.parent); } }
  }
  return { people: P, edges: E,
           edgeKeys: new Set([...E].map(e => e.parent + '|' + e.child)) };
}
function isolateAt(d){
  const seeds = d.people.map(p => p.id);
  const ch = collectChain(seeds);
  iso = { ...ch, label: d.label, seedQid: d.qid, seedCount: seeds.length };
  focus = null;
  [...document.getElementById('legend').children].forEach(c => c.classList.remove('dim'));
  document.getElementById('isoinfo').style.display = '';
  document.getElementById('isoinfo').textContent =
    `isolating the ${d.label} lineage — click water or press Esc to release`;
  render();
}
function clearIso(){
  if (!iso) return;
  iso = null;
  document.getElementById('isoinfo').style.display = 'none';
  render();
}
addEventListener('keydown', e => { if (e.key === 'Escape') clearIso(); });

const arcEls = ARCS.map(a => {
  const path = document.createElementNS(NS,'path');
  path.setAttribute('d', arcPath(a)); path.setAttribute('class','arc');
  path.style.stroke = colOf(a.branches);
  const hit = document.createElementNS(NS,'path');
  hit.setAttribute('d', arcPath(a)); hit.setAttribute('class','arcHit');
  const html = `<span class="sw" style="background:${colOf(a.branches)}"></span>` +
    `<b>${a.parent_name}</b> b.${fmt(a.y_parent)} ${a.from.label}<br>` +
    `→ <b>${a.child_name}</b> b.${fmt(a.y_child)} ${a.to.label}` +
    `<br>${(a.branches || []).join(' + ') || '—'} line · generation ${a.gen}`;
  hit.addEventListener('mousemove', ev => showTip(ev, html));
  hit.addEventListener('mouseleave', hideTip);
  gArc.append(path, hit);
  return { a, path, hit };
});

// ---------- dots: births per place among revealed generations ----------
const dotIndex = new Map();                     // qid -> {el, lblEl, place}
function dotData(){
  const m = new Map();
  for (const p of DATA.people){
    const b = p.birth;
    if (!b || !b.qid || b.lat == null) continue;
    const inChain = iso && iso.people.has(p.id);
    if (!inChain && (p.gen > gen || !visBranch(p.branches))) continue;
    if (iso && !inChain && p.gen > gen) continue;
    const d = m.get(b.qid) || { qid: b.qid, label: b.label, lat: +b.lat, lon: +b.lon,
                                n: 0, people: [], brs: {}, lastGen: 0, chain: false };
    d.n += 1; d.people.push(p); d.lastGen = Math.max(d.lastGen, p.gen);
    if (inChain) d.chain = true;
    (p.branches && p.branches.length ? p.branches.slice(0,1) : ['—'])
      .forEach(x => d.brs[x] = (d.brs[x] || 0) + 1);
    m.set(b.qid, d);
  }
  return m;
}

// ---------- view (zoom/pan) ----------
const view = { k: 1, cx: W/2, cy: H/2 };
function apply(){
  const w = W/view.k, h = H/view.k;
  view.cx = Math.max(w/2, Math.min(W - w/2, view.cx));
  view.cy = Math.max(h/2, Math.min(H - h/2, view.cy));
  svg.setAttribute('viewBox', `${view.cx - w/2} ${view.cy - h/2} ${w} ${h}`);
  render();
}

let lastNew = new Set();
function render(){
  // arcs: revealed + branch-visible; opacity fades with age (recent bold, deep faint)
  for (const {a, path, hit} of arcEls){
    if (iso){
      // isolation trumps the stepper: the chain shows whole, the rest is a ghost
      const inChain = iso.edgeKeys.has(a.parent + '|' + a.child);
      path.style.display = ''; hit.style.display = inChain ? '' : 'none';
      path.style.opacity = inChain ? 0.95 : 0.04;
      path.classList.remove('new');
      continue;
    }
    // reveal with the PARENT's generation (a.gen+1): the arc is that generation's
    // move, and drawing it earlier leaks a generation you haven't stepped to yet
    const on = a.gen + 1 <= gen && visBranch(a.branches);
    path.style.display = hit.style.display = on ? '' : 'none';
    if (!on) continue;
    // fade follows the frontier: the just-revealed generation is bold, arcs from
    // earlier steps recede so the map stays readable at 14 generations deep
    const age = gen - (a.gen + 1);
    path.style.opacity = Math.max(0.14, 0.9 * Math.pow(0.76, age)).toFixed(2);
    path.classList.toggle('new', lastNew.has(a));
  }
  // dots sized by births revealed: area ~ n  (Maitland grows past Scotsguard)
  gDot.innerHTML = ''; gLbl.innerHTML = ''; CUR_DOTS = []; dotIndex.clear();
  const dots = [...dotData().values()].sort((a,b) => b.n - a.n);
  const rOf = n => (3.2 + 4.6 * Math.sqrt(n)) / view.k;   // constant screen size
  for (const d of dots){
    const major = Object.entries(d.brs).sort((a,b) => b[1] - a[1])[0][0];
    const c = document.createElementNS(NS,'circle');
    c.setAttribute('cx', px(d.lon)); c.setAttribute('cy', py(d.lat));
    c.setAttribute('r', rOf(d.n)); c.setAttribute('class','dot');
    c.style.fill = colOf([major]);
    if (iso){
      c.style.fillOpacity = d.chain ? 0.95 : 0.07;
      if (d.qid === iso.seedQid) c.classList.add('isoseed');
    } else {
      const dage = gen - d.lastGen;
      c.style.fillOpacity = Math.max(0.35, 0.9 * Math.pow(0.86, dage)).toFixed(2);
    }
    c.dataset.di = String(CUR_DOTS.length);
    CUR_DOTS.push(d);
    const who = d.people.slice(0, 6).map(p =>
      `${p.name} b.${fmt((p.birth||{}).year)}`).join('<br>');
    const brs = Object.entries(d.brs).map(([k,v]) => `${k} ${v}`).join(' · ');
    c.addEventListener('mousemove', ev => showTip(ev,
      `<b>${d.label}</b> — ${d.n} birth${d.n>1?'s':''} through generation ${gen}` +
      `<br>${brs}<br>${who}${d.people.length>6 ? '<br>…' : ''}`));
    c.addEventListener('mouseleave', hideTip);
    gDot.appendChild(c);

  }
  renderPanel();
  document.getElementById('genlbl').textContent =
    `generation ${gen} of ${MAXG}`;
  document.getElementById('prev').disabled = gen <= 1;
  document.getElementById('next').disabled = gen >= MAXG;
}

// ---------- generation panel (the table view / relief labels) ----------
const REL = ["", "parents", "grandparents", "great-grandparents"];
function relName(g){
  if (g < REL.length) return REL[g];
  return "great×" + (g - 2) + "-grandparents";
}
function renderPanel(){
  if (iso){
    const ppl = [...iso.people].map(id => PEOPLE_BY_ID.get(id)).filter(Boolean)
      .sort((a,b) => b.gen - a.gen || (a.branches[0]||'').localeCompare(b.branches[0]||''));
    document.getElementById('ptitle').textContent =
      `The ${iso.label} lineage — ${iso.seedCount} born there, ${ppl.length} in the connected line`;
    document.getElementById('glist').innerHTML = ppl.map(p => {
      const b = p.birth || {};
      const ok = b.qid; const yr = b.year ? `b.${b.year}` : '';
      const where = ok ? b.label
        : (b.place_raw ? `“${b.place_raw.slice(0,28)}” ungrounded` : 'birthplace unknown');
      return `<div class="prow ${ok?'':'gap'}">
        <span class="sw" style="background:${colOf(p.branches)}"></span>
        <span class="nm">${p.name}${p.collapse ? ' ⧉' : ''}</span>
        <span class="meta">gen ${p.gen} · ${yr} ${where}</span></div>`;
    }).join('');
    const broken = [...iso.edges].filter(e => e.kind === 'gap').length;
    document.getElementById('gapnote').textContent = broken
      ? `${broken} step${broken>1?'s':''} in this lineage cannot draw (missing or ungrounded birthplace) — the list above is complete even where the map is not.`
      : 'every step of this lineage is on the map.';
    return;
  }
  const ppl = DATA.people.filter(p => p.gen === gen)
    .sort((a,b) => (BR.indexOf((a.branches||[])[0]) - BR.indexOf((b.branches||[])[0]))
                   || ((a.birth||{}).year||9999) - ((b.birth||{}).year||9999));
  document.getElementById('ptitle').textContent =
    `Generation ${gen} — ${relName(gen)} (${ppl.length} known)`;
  const gl = document.getElementById('glist');
  gl.innerHTML = ppl.map(p => {
    const b = p.birth || {};
    const ok = b.qid; const yr = b.year ? `b.${b.year}` : '';
    const where = ok ? b.label
      : (b.place_raw ? `“${b.place_raw.slice(0,28)}” ungrounded` : 'birthplace unknown');
    const unl = UNLINKED_IDS.has(p.id) ? ' <span class="unl">not linked</span>' : '';
    return `<div class="prow ${ok?'':'gap'}">
      <span class="sw" style="background:${colOf(p.branches)}"></span>
      <span class="nm">${p.name}${p.collapse ? ' ⧉' : ''}</span>
      <span class="meta">${yr} ${where}${unl}</span></div>`;
  }).join('') || '<div class="prow gap"><span class="nm">none known</span></div>';
  const g1 = DATA.gaps.filter(x => x.gen <= gen).length;
  document.getElementById('gapnote').textContent =
    `${g1} parent→child steps up to this generation have no mappable move ` +
    `(missing or ungrounded birthplace) — absence of an arc is missing data, ` +
    `not proof the family stayed. ⧉ = appears in more than one branch (cousin marriage).`;
}

// ---------- legend ----------
const lg = document.getElementById('legend');
BR.forEach((b, i) => {
  const chip = document.createElement('div');
  chip.className = 'chip';
  chip.innerHTML = `<span class="sw" style="background:${COL(i)}"></span>${b} line`;
  chip.addEventListener('click', () => {
    focus = (focus === b) ? null : b;
    [...lg.children].forEach((c, j) =>
      c.classList.toggle('dim', focus !== null && BR[j] !== focus));
    render();
  });
  lg.appendChild(chip);
});

// ---------- stepper + play ----------
function setGen(g, highlight){
  const prev = gen;
  gen = Math.max(1, Math.min(MAXG, g));
  lastNew = new Set(highlight && gen > prev
    ? ARCS.filter(a => a.gen + 1 > prev && a.gen + 1 <= gen) : []);
  render();
  // during play (or until the user takes the wheel) the camera follows the story
  if (playing || !userTouched) fitVisible();
  if (lastNew.size) setTimeout(() => { lastNew = new Set(); render(); }, 1100);
}
document.getElementById('prev').onclick = () => setGen(gen - 1);
document.getElementById('next').onclick = () => setGen(gen + 1, true);
const playBtn = document.getElementById('play');
playBtn.onclick = () => {
  if (playing){ clearInterval(playing); playing = null;
    playBtn.textContent = '▶ play'; return; }
  if (gen >= MAXG) setGen(1);
  playBtn.textContent = '❚❚';
  userTouched = false;                   // play retakes the camera
  playing = setInterval(() => {
    if (gen >= MAXG){ clearInterval(playing); playing = null;
      playBtn.textContent = '▶ play'; return; }
    setGen(gen + 1, true);
  }, 1400);
};

// ---------- zoom / pan ----------
let userTouched = false;                 // manual view survives steps; play auto-fits
function zoomAt(clientX, clientY, factor){
  // anchored on the cursor: the map point under the pointer stays under it
  const rect = svg.getBoundingClientRect();
  const fx = (clientX - rect.left) / rect.width, fy = (clientY - rect.top) / rect.height;
  const w = W / view.k, h = H / view.k;
  const mx = view.cx - w/2 + fx*w, my = view.cy - h/2 + fy*h;
  view.k = Math.max(1, Math.min(60, view.k * factor));
  const w2 = W / view.k, h2 = H / view.k;
  view.cx = mx + (0.5 - fx) * w2;  view.cy = my + (0.5 - fy) * h2;
  apply();
}
function fitVisible(){
  // frame what is actually on stage: revealed dots + revealed arc endpoints
  const pts = [];
  for (const d of dotData().values()) pts.push([px(d.lon), py(d.lat)]);
  for (const {a} of arcEls)
    if (a.gen + 1 <= gen && visBranch(a.branches)){
      pts.push([px(+a.from.lon), py(+a.from.lat)], [px(+a.to.lon), py(+a.to.lat)]);
    }
  if (!pts.length){ view.k = 1; view.cx = W/2; view.cy = H/2; apply(); return; }
  const xs = pts.map(p=>p[0]), ys = pts.map(p=>p[1]);
  const bw = Math.max(...xs) - Math.min(...xs) + 40, bh = Math.max(...ys) - Math.min(...ys) + 40;
  view.k = Math.max(1, Math.min(60, Math.min(W/bw, H/bh) * 0.92));
  view.cx = (Math.max(...xs) + Math.min(...xs)) / 2;
  view.cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  apply();
}
svg.addEventListener('wheel', e => { e.preventDefault(); userTouched = true;
  zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1.25 : 0.8); }, { passive: false });
svg.addEventListener('dblclick', e => { e.preventDefault(); userTouched = true;
  zoomAt(e.clientX, e.clientY, 1.8); });
let drag = null, dragDist = 0;
svg.addEventListener('pointerdown', e => {
  dragDist = 0;
  drag = { x: e.clientX, y: e.clientY, cx: view.cx, cy: view.cy };
  svg.setPointerCapture(e.pointerId); });
svg.addEventListener('click', e => {
  // pointer capture retargets clicks here regardless of what was under the cursor,
  // so route by hit-testing the point: circle isolates, land or sea releases
  if (dragDist > 4) return;
  const el = document.elementFromPoint(e.clientX, e.clientY);
  if (el && el.dataset && el.dataset.di !== undefined){
    const d = CUR_DOTS[+el.dataset.di];
    if (d){ isolateAt(d); return; }
  }
  if (el === svg || (el && el.classList && el.classList.contains('land'))) clearIso();
});
svg.addEventListener('pointermove', e => {
  if (!drag) return;
  dragDist = Math.max(dragDist, Math.hypot(e.clientX - drag.x, e.clientY - drag.y));
  userTouched = true;
  const sc = (W / view.k) / svg.getBoundingClientRect().width;
  view.cx = drag.cx - (e.clientX - drag.x) * sc;
  view.cy = drag.cy - (e.clientY - drag.y) * sc; apply(); });
addEventListener('pointerup', () => drag = null);
document.getElementById('zin').onclick  = () => { userTouched = true; view.k = Math.min(60, view.k*1.5); apply(); };
document.getElementById('zout').onclick = () => { userTouched = true; view.k = Math.max(1,  view.k/1.5); apply(); };
document.getElementById('zrst').onclick = () => { userTouched = false; fitVisible(); };

// the not-yet-linked list is static: populate it once. (This line was originally
// added with an unanchored replace that silently failed -- the box shipped empty.)
document.getElementById('unllist').innerHTML = (DATA.unlinked||[]).map(u => `
  <div class="prow gap">
    <span class="sw" style="background:${colOf(u.branches)}"></span>
    <span class="nm">${u.name} <span class="meta">gen ${u.gen}</span></span>
    <span class="meta">${u.reason}</span></div>`).join('')
  || '<div class="prow gap"><span class="nm">everyone is linked</span></div>';

setGen(2, false);                               // open at the grandparents
apply();
</script>
"""

html = (HTML
        .replace("__DATA__", json.dumps(data, separators=(",", ":"), default=str))
        .replace("__WORLD__", json.dumps(world, separators=(",", ":")))
        .replace("__FIRST__", first)
        .replace("__GENS__", str(data["max_gen"]))
        .replace("__NANC__", str(n_anc))
        .replace("__NGROUND__", str(n_grounded))
        .replace("__NUNL__", str(len(unlinked)))
        .replace("__Y0__", str(min(years)))
        .replace("__Y1__", str(max(years))))

os.makedirs("out", exist_ok=True)
open("out/genmap.html", "w", encoding="utf-8").write(html)
print(f"wrote out/genmap.html ({os.path.getsize('out/genmap.html')//1024} KB)")
print(f"  {len(data['arcs'])} arcs, {len(data['stays'])} stays, "
      f"{len(data['gaps'])} gaps, {data['max_gen']} generations")

"""Render the grounded places as a self-contained HTML map.

No external requests: coastline geometry and all data are inlined, because a
published Artifact blocks every external host (no tile servers, no CDNs).

Reads out/place_qid.csv (grounded places w/ lat+lon) and the graph, and joins
each place to the events and people that happened there.
"""

import csv
import json
import collections
import os

import ladybug as lb

# ---- grounded places
raw = [p for p in csv.DictReader(open("out/place_qid_verified.csv", encoding="utf-8"))
       if p.get("lat") and p.get("lon")]
# One point per QID. Nine spellings of Rowley are one town with 161 events, not nine
# overlapping circles. The strings ride along as evidence.
merged = {}
for p in raw:
    m = merged.setdefault(p["qid"], {**p, "events": 0, "variants": [], "pids": []})
    m["events"] += int(p["events"])
    m["variants"].append((int(p["events"]), p["place"]))
    m["pids"].append(p["place_id"])       # all spellings, not just the first
for m in merged.values():
    m["variants"].sort(key=lambda v: -v[0])
places = list(merged.values())
print(f"place strings: {len(raw)} -> real places: {len(places)}")

# ---- enrich from the graph: what happened at each place, and when
conn = lb.Connection(lb.Database("out/familytree.lbug"))
detail = {}
q = """
MATCH (p:Person)-[:HAS_EVENT]->(e:Event)-[:OCCURRED_AT]->(pl:Place)
RETURN pl.id, e.type, e.evclass, e.date_start, p.surname, p.name
"""
for pid, etype, ecls, dstart, surname, name in conn.execute(q):
    d = detail.setdefault(pid, {"types": collections.Counter(),
                                "classes": collections.Counter(),
                                "surnames": collections.Counter(),
                                "years": [], "people": []})
    d["types"][etype] += 1
    d["classes"][ecls] += 1
    if surname:
        d["surnames"][surname] += 1
    if dstart:
        d["years"].append(dstart.year)
    d["people"].append(name)

feats = []
for p in places:
    # merge the event detail of EVERY spelling of this place, not just one
    d = {"types": collections.Counter(), "classes": collections.Counter(),
         "surnames": collections.Counter(), "years": [], "people": []}
    for pid in p["pids"]:
        s_ = detail.get(pid)
        if not s_:
            continue
        d["types"].update(s_["types"]); d["classes"].update(s_["classes"])
        d["surnames"].update(s_["surnames"])
        d["years"] += s_["years"]; d["people"] += s_["people"]
    yrs = d["years"]
    feats.append({
        "qid": p["qid"],
        "label": p["label"],
        "place": p["variants"][0][1],
        "lat": float(p["lat"]),
        "lon": float(p["lon"]),
        "events": p["events"],
        "variants": p["variants"],
        "method": p["method"],
        "rule": p.get("rule", ""),
        "types": dict(d["types"].most_common()),
        "cls": dict(d["classes"]),
        "surnames": [s for s, _ in d["surnames"].most_common(4)],
        "y0": min(yrs) if yrs else None,
        "y1": max(yrs) if yrs else None,
        "people": sorted(set(d["people"]))[:12],
    })

feats.sort(key=lambda f: -f["events"])

# Durban, Karachi and Tallinn are REAL places in this tree, but framing the map to
# include them compresses the Atlantic world into a corner. Frame on the cluster that
# holds ~99% of events; the outliers are listed in the caption instead.
# Every verified place is plotted. The map merely OPENS focused on the Atlantic
# cluster; Tallinn, Durban, Karachi, Naples, Havana and Ambon are all really in this
# tree and must be reachable, not exiled to a footnote.
core = feats
far  = [f for f in feats if not (-140 <= f["lon"] <= 5 and 24 <= f["lat"] <= 62)]
world = json.load(open("assets/world.geojson"))

print(f"  events mapped: {sum(f['events'] for f in feats)}")
yrs = [f["y0"] for f in feats if f["y0"]]
print(f"  year range: {min(yrs) if yrs else '?'} - {max(f['y1'] for f in feats if f['y1']) if yrs else '?'}")

html = """<title>Family Tree — Places</title>
<style>
  :root{
    --bg:#faf8f5; --panel:#fff; --ink:#1c1a17; --muted:#6b6560; --line:#e3ddd4;
    --sea:#eef2f4; --land:#e5dfd6; --coast:#c9c0b4; --accent:#9c4221; --halo:#fff;
  }
  @media (prefers-color-scheme: dark){
    :root{ --bg:#16130f; --panel:#211d18; --ink:#f0ebe4; --muted:#a49c92; --line:#3a332b;
           --sea:#12171a; --land:#2b2620; --coast:#4a4239; --accent:#e8a87c; --halo:#16130f; }
  }
  :root[data-theme="dark"]{ --bg:#16130f; --panel:#211d18; --ink:#f0ebe4; --muted:#a49c92;
    --line:#3a332b; --sea:#12171a; --land:#2b2620; --coast:#4a4239; --accent:#e8a87c; --halo:#16130f; }
  :root[data-theme="light"]{ --bg:#faf8f5; --panel:#fff; --ink:#1c1a17; --muted:#6b6560;
    --line:#e3ddd4; --sea:#eef2f4; --land:#e5dfd6; --coast:#c9c0b4; --accent:#9c4221; --halo:#fff; }

  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font:15px/1.55 ui-serif,Georgia,'Times New Roman',serif;}
  header{padding:26px 22px 14px;max-width:1180px;margin:0 auto;}
  h1{font-size:1.55rem;margin:0 0 4px;letter-spacing:-.01em;font-weight:600}
  .sub{color:var(--muted);font-size:.9rem;margin:0}
  .wrap{max-width:1180px;margin:0 auto;padding:0 22px 40px;}
  .stats{display:flex;gap:26px;flex-wrap:wrap;margin:14px 0 16px;
    font:12px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--muted)}
  .stats b{display:block;color:var(--ink);font-size:1.35rem;font-weight:600;
    font-family:ui-serif,Georgia,serif}
  .mapbox{position:relative;background:var(--sea);border:1px solid var(--line);
    border-radius:10px;overflow:hidden}
  svg{display:block;width:100%;height:auto;touch-action:none}
  .land{fill:var(--land);stroke:var(--coast);stroke-width:.4;vector-effect:non-scaling-stroke}
  .pt{fill:var(--accent);fill-opacity:.62;stroke:var(--halo);stroke-width:.5;
    vector-effect:non-scaling-stroke;cursor:pointer}
  .pt:hover{fill-opacity:.95}
  .pt.sel{stroke:var(--ink);stroke-width:1.4}
  .ctl{position:absolute;top:10px;left:10px;display:flex;gap:6px}
  .ctl button{background:var(--panel);color:var(--ink);border:1px solid var(--line);
    width:30px;height:30px;border-radius:6px;font-size:15px;cursor:pointer;line-height:1}
  .ctl button:hover{border-color:var(--accent)}
  .hint{position:absolute;bottom:8px;right:12px;color:var(--muted);font-size:11px;
    font-family:ui-monospace,monospace}
  .bar{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 0}
  .bar button{background:var(--panel);border:1px solid var(--line);color:var(--ink);
    padding:5px 12px;border-radius:20px;cursor:pointer;font-size:.78rem;
    font-family:ui-monospace,monospace}
  .bar button.on{border-color:var(--accent);color:var(--accent);font-weight:600}
  .cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(232px,1fr));
    gap:10px;margin-top:16px}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:11px 13px}
  .card.on{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
  .card h3{margin:0 0 2px;font-size:.97rem;font-weight:600}
  .card .p{color:var(--muted);font-size:.76rem;margin:0 0 7px;
    font-family:ui-monospace,monospace;word-break:break-word}
  .row{display:flex;justify-content:space-between;font-size:.79rem;color:var(--muted);
    font-family:ui-monospace,monospace}
  .tags{margin-top:6px;display:flex;gap:4px;flex-wrap:wrap}
  .tag{font-size:.68rem;padding:1px 6px;border:1px solid var(--line);border-radius:9px;
    color:var(--muted);font-family:ui-monospace,monospace}
  details.vars{margin-top:6px}
  details.vars summary{cursor:pointer;font-size:.72rem;color:var(--accent);
    font-family:ui-monospace,monospace}
  .var{display:flex;justify-content:space-between;gap:8px;font-size:.7rem;
    color:var(--muted);font-family:ui-monospace,monospace;padding:2px 0;
    border-bottom:1px dotted var(--line)}
  .var span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .qid{color:var(--accent);text-decoration:none}
  .qid:hover{text-decoration:underline}
  #tip{position:fixed;pointer-events:none;opacity:0;transition:opacity .1s;z-index:9;
    background:var(--panel);border:1px solid var(--line);border-radius:7px;padding:8px 11px;
    max-width:270px;box-shadow:0 6px 22px rgba(0,0,0,.16)}
  #tip h4{margin:0 0 3px;font-size:.9rem}
  #tip p{margin:0;font-size:.76rem;color:var(--muted);font-family:ui-monospace,monospace}
  table{border-collapse:collapse;width:100%;margin-top:8px;font-size:.82rem}
  .scroll{overflow-x:auto}
  td,th{text-align:left;padding:5px 9px;border-bottom:1px solid var(--line);white-space:nowrap}
  th{font-family:ui-monospace,monospace;font-size:.72rem;color:var(--muted);font-weight:400}
</style>

<header>
  <h1>Where the family lived</h1>
  <p class="sub">Births, deaths, marriages, burials and census residences — the places this family actually was.
     __N__ real places, deduplicated from __S__ record spellings and each verified against Wikidata.
     Ports they merely travelled through are a separate layer.</p>
</header>

<div class="wrap">
  <div class="stats">
    <div><b>__N__</b>real places</div>
    <div><b>__S__</b>spellings</div>
    <div><b>__E__</b>events</div>
    <div><b>__Y0__–__Y1__</b>span</div>
    <div><b>__C__</b>countries</div>
  </div>

  <div class="mapbox">
    <svg id="map" viewBox="0 0 1000 500" preserveAspectRatio="xMidYMid meet"></svg>
    <div class="ctl">
      <button id="zin" title="Zoom in">+</button>
      <button id="zout" title="Zoom out">−</button>
      <button id="zrst" title="Show every place, worldwide" style="width:auto;padding:0 9px;font-size:11px">world</button>
    </div>
    <div class="hint">scroll to zoom · drag to pan · click a place</div>
  </div>

  <div class="bar" id="bar">
    <button data-c="LIVED" class="on">Where they lived</button>
    <button data-c="VITAL">Vital events only</button>
    <button data-c="TRAVEL">+ ports travelled through</button>
    <button data-c="ALL">Everything</button>
  </div>

  <div class="cards" id="cards"></div>
  <p class="sub" style="margin-top:18px" id="farnote"></p>
</div>
<div id="tip"></div>

<script>
const PLACES = __DATA__;
const WORLD  = __WORLD__;

const svg = document.getElementById('map');
const NS = 'http://www.w3.org/2000/svg';
const W = 1000, H = 500;

// Equirectangular, then fit tightly to the places we actually have.
const lons = PLACES.map(p=>p.lon), lats = PLACES.map(p=>p.lat);
const pad = 8;
let bb = { x0: Math.min(...lons)-pad, x1: Math.max(...lons)+pad,
           y0: Math.min(...lats)-pad, y1: Math.max(...lats)+pad };
// keep aspect sane
const bw = bb.x1-bb.x0, bh = bb.y1-bb.y0;
const target = W/H;
if (bw/bh < target){ const need=bh*target, add=(need-bw)/2; bb.x0-=add; bb.x1+=add; }
else { const need=bw/target, add=(need-bh)/2; bb.y0-=add; bb.y1+=add; }

const px = lon => (lon - bb.x0) / (bb.x1-bb.x0) * W;
const py = lat => (bb.y1 - lat) / (bb.y1-bb.y0) * H;

const gLand = document.createElementNS(NS,'g');
const gPts  = document.createElementNS(NS,'g');
svg.append(gLand, gPts);

function drawPoly(coords){
  return coords.map(ring =>
    'M' + ring.map(c => px(c[0]).toFixed(1)+','+py(c[1]).toFixed(1)).join('L') + 'Z'
  ).join('');
}
for (const f of WORLD.features){
  const g = f.geometry; let d='';
  if (g.type==='Polygon') d = drawPoly(g.coordinates);
  else if (g.type==='MultiPolygon') d = g.coordinates.map(drawPoly).join('');
  if (!d) continue;
  const path = document.createElementNS(NS,'path');
  path.setAttribute('d', d); path.setAttribute('class','land');
  gLand.appendChild(path);
}

// A map of "where the family lived" must not plot ports they merely sailed from.
// Havana is a Departure on a 1912 passenger manifest, not a home.
// Where the family actually WAS: born, married, died, buried, and living there at a
// census. NOT travel -- Havana and Naples are a holiday or a business trip on a
// passenger manifest, not a move.
const SETS = {
  LIVED:  ['VITAL','RESIDENCE'],
  VITAL:  ['VITAL'],
  TRAVEL: ['VITAL','RESIDENCE','TRAVEL','LIFE_OTHER'],
  ALL:    ['VITAL','RESIDENCE','TRAVEL','LIFE_OTHER','OTHER'],
};
let shown = 'LIVED';
const evOf = (p, set) => SETS[set].reduce((n,c)=> n + (p.cls[c]||0), 0);
const maxEv = Math.max(...PLACES.map(p=>p.events));
const r = e => e ? 2.2 + 9 * Math.sqrt(e/maxEv) : 0;

const tip = document.getElementById('tip');
const cardsEl = document.getElementById('cards');
let sel = null;

PLACES.forEach((p,i)=>{
  const c = document.createElementNS(NS,'circle');
  c.setAttribute('cx', px(p.lon)); c.setAttribute('cy', py(p.lat));
  c.setAttribute('r', r(evOf(p,shown))); c.setAttribute('class','pt'); c.dataset.i = i;
  c.addEventListener('mousemove', ev=>{
    const n = evOf(p, shown);
    tip.innerHTML = `<h4>${p.label}</h4><p>${n} event${n===1?'':'s'}${p.y0?` · ${p.y0}–${p.y1}`:''}`
      + (p.variants.length>1 ? ` · ${p.variants.length} spellings` : '')
      + `<br>${p.place}</p>`;
    tip.style.opacity=1;
    tip.style.left = Math.min(ev.clientX+13, innerWidth-286)+'px';
    tip.style.top  = (ev.clientY+13)+'px';
  });
  c.addEventListener('mouseleave', ()=> tip.style.opacity=0);
  c.addEventListener('click', ()=> select(i));
  gPts.appendChild(c);
});

// top places as cards
const TOP = PLACES.slice(0, 24);
TOP.forEach((p,i)=>{
  const d = document.createElement('div');
  d.className='card'; d.dataset.i = i;
  const ev = Object.entries(p.types).map(([k,v])=>`${k.toLowerCase()} ${v}`).join(' · ');
  d.innerHTML = `<h3>${p.label}</h3>
    <p class="p">${p.place}</p>
    <div class="row"><span>${p.events} events</span><span>${p.y0?p.y0+'–'+p.y1:'undated'}</span></div>
    ${p.variants.length>1 ? `<details class="vars"><summary>${p.variants.length} spellings in the records</summary>
      ${p.variants.map(v=>`<div class="var"><span>${v[1]}</span><b>${v[0]}</b></div>`).join('')}</details>` : ''}
    <div class="tags">${p.surnames.map(s=>`<span class="tag">${s}</span>`).join('')}</div>
    <div class="row" style="margin-top:6px">
      <a class="qid" href="https://www.wikidata.org/wiki/${p.qid}" target="_blank">${p.qid}</a>
      <span>${ev}</span></div>`;
  d.addEventListener('click', ()=> select(PLACES.indexOf(p)));
  cardsEl.appendChild(d);
});

function select(i){
  sel = (sel===i) ? null : i;
  [...gPts.children].forEach((c,j)=> c.classList.toggle('sel', j===sel));
  [...cardsEl.children].forEach(c=>
    c.classList.toggle('on', sel!==null && PLACES[sel]===TOP[+c.dataset.i]));
  if (sel!==null){
    const p = PLACES[sel];
    view.cx = px(p.lon); view.cy = py(p.lat);
    view.k = Math.max(view.k, 3.2);
    apply();
  }
}

// pan + zoom
const view = { k:1, cx:W/2, cy:H/2 };
// open focused on the Atlantic cluster (where ~99% of events are) without
// discarding the far-flung places -- "world" restores the full extent
const CORE = PLACES.filter(p => p.lon>=-140 && p.lon<=5 && p.lat>=24 && p.lat<=62);
if (CORE.length && CORE.length < PLACES.length){
  const xs=CORE.map(p=>px(p.lon)), ys=CORE.map(p=>py(p.lat));
  const x0=Math.min(...xs), x1=Math.max(...xs), y0=Math.min(...ys), y1=Math.max(...ys);
  const m=30;
  view.k = Math.max(1, Math.min(W/(x1-x0+m*2), H/(y1-y0+m*2)));
  view.cx = (x0+x1)/2; view.cy = (y0+y1)/2;
}
function apply(){
  const w = W/view.k, h = H/view.k;
  view.cx = Math.max(w/2, Math.min(W-w/2, view.cx));
  view.cy = Math.max(h/2, Math.min(H-h/2, view.cy));
  svg.setAttribute('viewBox', `${view.cx-w/2} ${view.cy-h/2} ${w} ${h}`);
  gPts.querySelectorAll('circle').forEach((c,i)=>{
    const n = evOf(PLACES[i], shown);
    c.setAttribute('r', r(n)/Math.sqrt(view.k));
    c.style.display = n ? '' : 'none';
  });
}
svg.addEventListener('wheel', e=>{
  e.preventDefault();
  const f = e.deltaY < 0 ? 1.22 : 1/1.22;
  view.k = Math.max(1, Math.min(60, view.k*f));
  apply();
}, {passive:false});
let drag=null;
svg.addEventListener('pointerdown', e=>{ drag={x:e.clientX,y:e.clientY,cx:view.cx,cy:view.cy};
  svg.setPointerCapture(e.pointerId); });
svg.addEventListener('pointermove', e=>{
  if(!drag) return;
  const rect = svg.getBoundingClientRect();
  const sc = (W/view.k)/rect.width;
  view.cx = drag.cx - (e.clientX-drag.x)*sc;
  view.cy = drag.cy - (e.clientY-drag.y)*sc;
  apply();
});
addEventListener('pointerup', ()=> drag=null);
document.getElementById('zin').onclick  = ()=>{ view.k=Math.min(60,view.k*1.5); apply(); };
document.getElementById('zout').onclick = ()=>{ view.k=Math.max(1,view.k/1.5); apply(); };
document.getElementById('zrst').onclick = ()=>{ view.k=1; view.cx=W/2; view.cy=H/2; apply(); };
document.querySelectorAll('#bar button').forEach(b=>{
  b.addEventListener('click',()=>{
    document.querySelectorAll('#bar button').forEach(x=>x.classList.remove('on'));
    b.classList.add('on'); shown=b.dataset.c; apply(); renderCards();
  });
});
apply();
const FAR = __FAR__;
if (FAR.length) document.getElementById('farnote').textContent =
  'Also in the tree, beyond the Atlantic world — click \u201cworld\u201d to see them: ' + FAR.join(', ') + '.';
</script>
"""

ymin = min([f["y0"] for f in feats if f["y0"]] or [0])
ymax = max([f["y1"] for f in feats if f["y1"]] or [0])
countries = len({f["place"].split(",")[-1].strip() for f in feats})

html = (html
        .replace("__DATA__", json.dumps(core, separators=(",", ":")))
        .replace("__FAR__", json.dumps([f["label"] for f in far]))
        .replace("__WORLD__", json.dumps(world, separators=(",", ":")))
        .replace("__N__", str(len(feats)))
        .replace("__S__", str(len(raw)))
        .replace("__E__", str(sum(f["events"] for f in feats)))
        .replace("__Y0__", str(ymin))
        .replace("__Y1__", str(ymax))
        .replace("__C__", str(countries)))

os.makedirs("out", exist_ok=True)
with open("out/map.html", "w", encoding="utf-8") as fh:
    fh.write(html)
print(f"wrote out/map.html ({os.path.getsize('out/map.html')//1024} KB)")

"""Render the thin-place audit as a self-contained review page."""

import json
import os

data = json.load(open("out/review_data.json"))
world = json.load(open("assets/world_light.geojson"))

HTML = """<title>Thin places — audit</title>
<style>
  :root{ --bg:#faf8f5; --panel:#fff; --ink:#1c1a17; --muted:#6b6560; --line:#e3ddd4;
    --sea:#eef2f4; --land:#e2dcd2; --coast:#c5bcb0; --accent:#9c4221; --warn:#b45309;
    --ok:#3f6212; --halo:#fff; }
  @media (prefers-color-scheme: dark){
    :root{ --bg:#16130f; --panel:#211d18; --ink:#f0ebe4; --muted:#a49c92; --line:#3a332b;
      --sea:#12171a; --land:#2b2620; --coast:#4a4239; --accent:#e8a87c; --warn:#fbbf24;
      --ok:#a3d977; --halo:#16130f; } }
  :root[data-theme="dark"]{ --bg:#16130f; --panel:#211d18; --ink:#f0ebe4; --muted:#a49c92;
    --line:#3a332b; --sea:#12171a; --land:#2b2620; --coast:#4a4239; --accent:#e8a87c;
    --warn:#fbbf24; --ok:#a3d977; --halo:#16130f; }
  :root[data-theme="light"]{ --bg:#faf8f5; --panel:#fff; --ink:#1c1a17; --muted:#6b6560;
    --line:#e3ddd4; --sea:#eef2f4; --land:#e2dcd2; --coast:#c5bcb0; --accent:#9c4221;
    --warn:#b45309; --ok:#3f6212; --halo:#fff; }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font:15px/1.55 ui-serif,Georgia,'Times New Roman',serif}
  .wrap{max-width:1100px;margin:0 auto;padding:26px 20px 60px}
  h1{font-size:1.5rem;margin:0 0 4px;font-weight:600;letter-spacing:-.01em}
  .sub{color:var(--muted);font-size:.9rem;margin:0 0 16px;max-width:70ch}
  .stats{display:flex;gap:24px;flex-wrap:wrap;margin:14px 0;
    font:12px/1.4 ui-monospace,Menlo,monospace;color:var(--muted)}
  .stats b{display:block;color:var(--ink);font-size:1.3rem;font-weight:600;
    font-family:ui-serif,Georgia,serif}
  .bar{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 18px}
  .bar button{background:var(--panel);border:1px solid var(--line);color:var(--ink);
    padding:5px 11px;border-radius:20px;cursor:pointer;font-size:.78rem;
    font-family:ui-monospace,monospace}
  .bar button.on{border-color:var(--accent);color:var(--accent);font-weight:600}
  .mapbox{position:relative;background:var(--sea);border:1px solid var(--line);
    border-radius:9px;overflow:hidden;margin-bottom:20px}
  svg{display:block;width:100%;height:auto}
  .land{fill:var(--land);stroke:var(--coast);stroke-width:.3;vector-effect:non-scaling-stroke}
  .dot{fill:var(--muted);fill-opacity:.5;stroke:var(--halo);stroke-width:.4;
    vector-effect:non-scaling-stroke;cursor:pointer}
  .dot.flag{fill:var(--warn);fill-opacity:.85}
  .dot.sel{fill:var(--accent);fill-opacity:1;stroke:var(--ink);stroke-width:1}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:9px;
    padding:14px 16px;margin-bottom:10px;scroll-margin-top:14px}
  .card.sel{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
  .card.flagged{border-left:3px solid var(--warn)}
  .hd{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap}
  .hd h3{margin:0;font-size:1.05rem;font-weight:600}
  .hd .d{color:var(--muted);font-size:.8rem;flex:1;min-width:180px}
  a.qid{color:var(--accent);text-decoration:none;font:12px ui-monospace,monospace}
  a.qid:hover{text-decoration:underline}
  .flags{margin:8px 0 0;padding:0;list-style:none}
  .flags li{font-size:.78rem;color:var(--warn);padding:1px 0}
  .flags li::before{content:"▲ ";font-size:.65rem}
  .sect{margin-top:10px;font:11px ui-monospace,monospace;color:var(--muted);
    text-transform:uppercase;letter-spacing:.05em}
  table{width:100%;border-collapse:collapse;margin-top:4px;font-size:.85rem}
  td{padding:4px 8px 4px 0;border-bottom:1px dotted var(--line);vertical-align:top}
  td.t{font:11px ui-monospace,monospace;color:var(--muted);width:56px;text-transform:uppercase}
  td.dt{font:12px ui-monospace,monospace;color:var(--muted);width:120px;white-space:nowrap}
  .strs{font:12px ui-monospace,monospace;color:var(--muted);margin-top:3px}
  .strs div{padding:1px 0}
  .strs b{color:var(--ink);font-weight:600}
  .dupes{background:var(--panel);border:1px solid var(--warn);border-radius:9px;
    padding:14px 16px;margin-bottom:22px}
  .dupes h2{margin:0 0 4px;font-size:1rem}
  .dupe{font:12px ui-monospace,monospace;padding:4px 0;border-bottom:1px dotted var(--line)}
  .cls{font-size:.6rem;padding:1px 5px;border-radius:8px;letter-spacing:.04em}
  .cVITAL{background:rgba(63,98,18,.14);color:var(--ok)}
  .cRESIDENCE{background:rgba(107,101,96,.16);color:var(--muted)}
  .cTRAVEL{background:rgba(180,83,9,.16);color:var(--warn);font-weight:600}
  .cOTHER,.cLIFE_OTHER{background:rgba(107,101,96,.1);color:var(--muted)}
  .empty{color:var(--muted);padding:20px;text-align:center}
</style>

<div class="wrap">
  <h1>Places we can't check by weight of evidence</h1>
  <p class="sub">A town with 161 events is self-verifying. A place with <b>one</b> event is not —
     the QID could be a same-named town in the wrong state, or a river. Below is every place
     carrying fewer than 3 events, with the actual event, the person, and every spelling the
     records used, so you can judge whether it's plausible for this family.</p>

  <div class="stats">
    <div><b>__NTHIN__</b>thin places</div>
    <div><b>__N1__</b>single-event</div>
    <div><b>__NFLAG__</b>flagged</div>
    <div><b>__NTOT__</b>places total</div>
  </div>

  <div id="dupebox"></div>

  <div class="bar">
    <button data-f="flagged" class="on">Flagged first (__NFLAG__)</button>
    <button data-f="all">All thin (__NTHIN__)</button>
    <button data-f="one">Single event (__N1__)</button>
    <button data-f="far">Outside the Atlantic world</button>
    <button data-f="vector">Similarity-matched</button>
      </div>

  <div class="mapbox">
    <svg id="map" viewBox="0 0 1000 420" preserveAspectRatio="xMidYMid meet"></svg>
  </div>

  <div id="list"></div>

  <details id="portbox" style="margin-top:26px">
    <summary style="cursor:pointer;color:var(--muted);font:12px ui-monospace,monospace">
      __NPORT__ ports excluded — passenger-manifest arrivals and departures, not places anyone lived
    </summary>
    <div id="ports" style="margin-top:10px"></div>
  </details>
</div>

<script>
const DATA = __DATA__, WORLD = __WORLD__;
const THIN = DATA.thin, DUPES = DATA.dupes, PORTS = DATA.ports||[];

// ---- duplicate QIDs: same real place split across two Wikidata items
const db = document.getElementById('dupebox');
if (DUPES.length){
  db.className='dupes';
  db.innerHTML = `<h2>${DUPES.length} places may be split across two QIDs</h2>
    <p class="sub" style="margin:0 0 8px">Same name, two Wikidata items. Some are genuinely
    different places (Richmond, Virginia vs Richmond, England); others are one place recorded
    twice — a town and its district. Those should be merged.</p>` +
    DUPES.map(d=>`<div class="dupe">${d.map(x=>
      `<a class="qid" href="https://www.wikidata.org/wiki/${x.qid}" target="_blank">${x.qid}</a>
       ${x.label} <span style="color:var(--muted)">(${x.events}ev — ${x.desc||'no description'})</span>`
    ).join(' &nbsp;~&nbsp; ')}</div>`).join('');
}

// ---- locator map
const svg=document.getElementById('map'), NS='http://www.w3.org/2000/svg';
const W=1000,H=420;
const px = lo => (lo+180)/360*W, py = la => (90-la)/180*H;
const gl=document.createElementNS(NS,'g'), gp=document.createElementNS(NS,'g');
svg.append(gl,gp);
const poly = rings => rings.map(r=>'M'+r.map(c=>px(c[0]).toFixed(1)+','+py(c[1]).toFixed(1)).join('L')+'Z').join('');
for(const f of WORLD.features){
  const g=f.geometry; let d='';
  if(g.type==='Polygon') d=poly(g.coordinates);
  else if(g.type==='MultiPolygon') d=g.coordinates.map(poly).join('');
  if(!d) continue;
  const p=document.createElementNS(NS,'path'); p.setAttribute('d',d); p.setAttribute('class','land');
  gl.appendChild(p);
}
const dots=new Map();
THIN.forEach(p=>{
  if(p.lat===null||p.lat===undefined) return;
  const c=document.createElementNS(NS,'circle');
  c.setAttribute('cx',px(p.lon)); c.setAttribute('cy',py(p.lat)); c.setAttribute('r',3);
  c.setAttribute('class','dot'+(p.flags.length?' flag':''));
  c.addEventListener('click',()=>select(p.qid,true));
  gp.appendChild(c); dots.set(p.qid,c);
});

// ---- cards
const list=document.getElementById('list');
let filter='flagged', sel=null;

function matches(p){
  if(filter==='all') return true;
  if(filter==='flagged') return p.flags.length>0;
  if(filter==='one') return p.events.length===1;
  if(filter==='far') return p.flags.some(f=>f.includes('Atlantic'));
  if(filter==='vector') return p.methods.includes('vector');
  return true;
}
function render(){
  const rows=THIN.filter(matches);
  list.innerHTML = rows.length ? rows.map(p=>`
    <div class="card ${p.flags.length?'flagged':''}" id="c_${p.qid}">
      <div class="hd">
        <h3>${p.label}</h3>
        <span class="d">${p.desc||'<i>no description</i>'}</span>
        <a class="qid" href="https://www.wikidata.org/wiki/${p.qid}" target="_blank">${p.qid}</a>
      </div>
      ${p.flags.length?`<ul class="flags">${p.flags.map(f=>`<li>${f}</li>`).join('')}</ul>`:''}
      <div class="sect">${p.events.length} event${p.events.length>1?'s':''}</div>
      <table>${p.events.map(e=>`<tr>
        <td class="t"><span class="cls c${e.cls}">${e.cls}</span></td>
        <td class="t">${e.detail? e.type+' · '+e.detail : e.type}</td>
        <td class="dt">${e.date||'—'}</td>
        <td>${e.who}</td></tr>`).join('')}</table>
      <div class="sect">recorded as</div>
      <div class="strs">${p.strings.map(s=>`<div><b>${s[0]}×</b> ${s[1]}</div>`).join('')}</div>
    </div>`).join('')
    : '<div class="empty">Nothing matches that filter.</div>';
  rows.forEach(p=>{
    const el=document.getElementById('c_'+p.qid);
    el.addEventListener('click',()=>select(p.qid,false));
  });
  dots.forEach((c,q)=> c.style.display = rows.some(p=>p.qid===q)?'':'none');
}
function select(qid, scroll){
  sel=qid;
  dots.forEach((c,q)=>c.classList.toggle('sel',q===qid));
  document.querySelectorAll('.card').forEach(c=>c.classList.toggle('sel',c.id==='c_'+qid));
  if(scroll){ const el=document.getElementById('c_'+qid);
    if(el) el.scrollIntoView({behavior:'smooth',block:'center'}); }
}
document.querySelectorAll('.bar button').forEach(b=>{
  b.addEventListener('click',()=>{
    document.querySelectorAll('.bar button').forEach(x=>x.classList.remove('on'));
    b.classList.add('on'); filter=b.dataset.f; render();
  });
});
render();

// Ports are out of the audit, but not out of the record. They are real events --
// just a different claim: passed through, not lived in.
if (PORTS.length){
  document.getElementById('ports').innerHTML = PORTS.map(p=>`
    <div class="card">
      <div class="hd"><h3>${p.label}</h3>
        <span class="d">${p.desc||''}</span>
        <a class="qid" href="https://www.wikidata.org/wiki/${p.qid}" target="_blank">${p.qid}</a></div>
      <table>${p.events.map(e=>`<tr>
        <td class="t"><span class="cls cTRAVEL">${e.detail||e.type}</span></td>
        <td class="dt">${e.date||'—'}</td><td>${e.who}</td></tr>`).join('')}</table>
    </div>`).join('');
}
</script>
"""

html = (HTML
        .replace("__DATA__", json.dumps(data, separators=(",", ":")))
        .replace("__WORLD__", json.dumps(world, separators=(",", ":")))
        .replace("__NTHIN__", str(len(data["thin"])))
        .replace("__N1__", str(data["counts"]["1"]))
        .replace("__NFLAG__", str(sum(1 for p in data["thin"] if p["flags"])))
        .replace("__NTOT__", str(data["total_places"]))
        .replace("__NPORT__", str(len(data.get("ports", [])))))

os.makedirs("out", exist_ok=True)
open("out/review.html", "w", encoding="utf-8").write(html)
print(f"wrote out/review.html ({os.path.getsize('out/review.html')//1024} KB)")

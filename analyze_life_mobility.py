#!/usr/bin/env python3
"""Within-life mobility for Clifford/Hart ancestors: life-course paths built
from all dated grounded events (birth, residences/censuses, marriage, travel,
death, burial). Complements the intergenerational (birthplace-to-birthplace)
metrics, and tests how much movement that metric hides."""
import json, math
from collections import defaultdict

anc = json.load(open("out/ancestry_cameron_desmond_clifford_burns.json"))

import ladybug as lb
_db = lb.Database("out/familytree.lbug", read_only=True)
_conn = lb.Connection(_db)
def _rows(q):
    r = _conn.execute(q); out = []
    while r.has_next():
        out.append([str(x) if hasattr(x, "isoformat") else x for x in r.get_next()])
    return out
_RET = ("RETURN p.id, p.name, e.type, e.evclass, e.date_start, e.date_raw, "
        "w.qid, w.label, w.lat, w.lon")
pev = _rows("MATCH (p:Person)-[:HAS_EVENT]->(e:Event)-[:OCCURRED_AT]->(pl:Place)"
            f"-[:SAME_AS]->(w:WikidataPlace) {_RET}")
fev = _rows("MATCH (p:Person)-[:SPOUSE_IN]->(f:Family)-[:HAS_EVENT]->(e:Event)"
            f"-[:OCCURRED_AT]->(pl:Place)-[:SAME_AS]->(w:WikidataPlace) {_RET}")

def hav(a, b):
    lat1, lon1 = a; lat2, lon2 = b
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2-lat1), math.radians(lon2-lon1)
    x = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(x))

people = {p["id"]: p for p in anc["people"]}
branch_of = {p["id"]: (p["branches"][0] if p["branches"] else "trunk") for p in anc["people"]}

# events per person (only tree ancestors), dated + grounded
# country-level centroids fabricate ocean-scale legs when they appear as
# intermediate residences (e.g. an 1871 census row grounded to 'Canada' puts a
# Saint John merchant in northern Saskatchewan); drop them from life paths
COUNTRY = {"Canada", "United States", "England", "Scotland", "Wales",
           "United Kingdom", "Ireland (island)"}
ev = defaultdict(list)
for row in pev + fev:
    pid, name, typ, evc, dstart, draw, qid, label, lat, lon = row
    if pid not in people:      # not a Clifford/Hart/Burns/Meekins ancestor
        continue
    if not dstart or lat is None:
        continue
    if label in COUNTRY and typ != "BIRT":
        continue
    year = int(str(dstart)[:4])
    ev[pid].append(dict(year=year, type=typ, evc=evc, qid=qid, label=label,
                        pt=(float(lat), float(lon))))

ORDER = {"BIRT": 0, "BAPM": 1, "CHR": 1, "DEAT": 8, "BURI": 9}
lives = {}
for pid, es in ev.items():
    es.sort(key=lambda e: (e["year"], ORDER.get(e["type"], 5)))
    # collapse consecutive same-place
    path = []
    for e in es:
        if not path or path[-1]["qid"] != e["qid"]:
            path.append(e)
    lives[pid] = dict(events=es, path=path)

def life_stats(pid):
    L = lives[pid]
    path = L["path"]
    legs = [hav(path[i]["pt"], path[i+1]["pt"]) for i in range(len(path)-1)]
    odo = sum(legs)
    birth = next((e for e in L["events"] if e["type"] == "BIRT"), None)
    maxdisp = max((hav(birth["pt"], e["pt"]) for e in L["events"]), default=0) if birth else None
    # return-mover: went >50 km from birthplace, later event back within 25 km
    ret = False
    if birth:
        away = False
        for e in L["events"]:
            d = hav(birth["pt"], e["pt"])
            if d > 50: away = True
            elif away and d < 25: ret = True
    return dict(n_events=len(L["events"]), n_places=len({e["qid"] for e in L["events"]}),
                odo=odo, legs=legs, maxdisp=maxdisp, ret=ret, path=path)

def cohort(y):
    if y is None: return "undated"
    if y < 1650: return "pre-1650"
    lo = (y // 50) * 50
    return f"{lo}-{lo+49}"

for line in ("Clifford", "Hart"):
    ids = [pid for pid in lives if branch_of.get(pid) == line]
    stats = {pid: life_stats(pid) for pid in ids}
    multi = {pid: s for pid, s in stats.items() if s["n_events"] >= 2}
    movers = {pid: s for pid, s in multi.items() if s["odo"] > 50}
    print(f"\n=== {line}: within-life mobility ===")
    print(f"ancestors with >=1 dated grounded event: {len(ids)}; with >=2 (analyzable life): {len(multi)}")
    if not multi: continue
    odos = sorted(s["odo"] for s in multi.values())
    print(f"moved >50 km within own life: {len(movers)}/{len(multi)} ({100*len(movers)/len(multi):.0f}%)")
    print(f"lifetime odometer: median {odos[len(odos)//2]:.0f} km, mean {sum(odos)/len(odos):.0f} km")
    rets = [pid for pid, s in multi.items() if s["ret"]]
    print(f"return-movers (>50 km out, back within 25 km of birthplace): {len(rets)}")
    print("  cohort      lives  moved>50km  median odo  mean odo")
    by = defaultdict(list)
    for pid, s in multi.items():
        y = (people[pid].get("birth") or {}).get("year")
        by[cohort(y)].append(s)
    keys = ["pre-1650"] + [f"{lo}-{lo+49}" for lo in range(1650, 2000, 50)] + ["undated"]
    for k in keys:
        ss = by.get(k)
        if not ss: continue
        mv = [s for s in ss if s["odo"] > 50]
        o = sorted(s["odo"] for s in ss)
        print(f"  {k:11s} {len(ss):4d}   {100*len(mv)/len(ss):5.0f}%     {o[len(o)//2]:7.0f}   {sum(o)/len(o):7.0f}")
    top = sorted(multi.items(), key=lambda kv: -kv[1]["odo"])[:6]
    print("  most-travelled lives:")
    for pid, s in top:
        p = people[pid]
        y = (p.get("birth") or {}).get("year")
        route = " > ".join(e["label"] for e in s["path"])
        if len(route) > 110: route = route[:107] + "..."
        print(f"    {s['odo']:6.0f} km, {s['n_places']} places  {p['name']} (b.{y}): {route}")

# ---- how much does birthplace-only hide? check 'stays' whose parent moved within life
stays = anc["stays"]
hidden = []
for s in stays:
    if not (set(s["branches"]) & {"Clifford", "Hart"}): continue
    pid = s["parent"]
    if pid in lives:
        st = life_stats(pid)
        if st["odo"] > 50:
            hidden.append((s, st))
print(f"\n=== circular migration hidden by birthplace-only metric ===")
ch_stays = [s for s in stays if set(s["branches"]) & {"Clifford", "Hart"}]
checkable = [s for s in ch_stays if s["parent"] in lives and life_stats(s["parent"])["n_events"] >= 2]
print(f"Clifford+Hart 'stays' (child born in parent's birthplace): {len(ch_stays)}; "
      f"parent life checkable: {len(checkable)}")
print(f"of those, parent moved >50 km within own life: {len(hidden)}")
for s, st in hidden[:10]:
    route = " > ".join(e["label"] for e in st["path"])
    if len(route) > 90: route = route[:87] + "..."
    print(f"  {s['parent_name']} (stay at {s['label']}): {st['odo']:.0f} km via {route}")

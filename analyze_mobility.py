#!/usr/bin/env python3
"""Intergenerational mobility metrics for the Clifford and Hart lines.

Every grounded parent->child link in the ancestry JSON is either an 'arc'
(birthplace QID changed between parent and child) or a 'stay' (same QID).
That parent->child birthplace displacement is the standard unit in historical
demography (Cavalli-Sforza's isolation-by-distance work, Long & Ferrie's
Anglo-American mobility comparisons), so we can compute real numbers.
"""
import json, math
from collections import defaultdict

SRC = "out/ancestry_cameron_desmond_clifford_burns.json"
d = json.load(open(SRC))

def hav(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(a))

# ---- normalise edges: each has parent, child, gen, branches, km, year (child birth), places
edges = []
for a in d["arcs"]:
    km = hav(a["from"]["lat"], a["from"]["lon"], a["to"]["lat"], a["to"]["lon"])
    edges.append(dict(parent=a["parent"], child=a["child"], gen=a["gen"],
                      branches=a["branches"], km=km, y=a.get("y_child"),
                      p_place=a["from"]["label"], c_place=a["to"]["label"],
                      p_qid=a["from"]["qid"], c_qid=a["to"]["qid"],
                      pname=a["parent_name"], cname=a["child_name"]))
for s in d["stays"]:
    edges.append(dict(parent=s["parent"], child=s["child"], gen=s["gen"],
                      branches=s["branches"], km=0.0, y=s.get("y_child"),
                      p_place=s["label"], c_place=s["label"],
                      p_qid=s["qid"], c_qid=s["qid"],
                      pname=s["parent_name"], cname=s["child_name"]))

def in_line(e, line):
    return line in e["branches"]

def bucket(km):
    if km == 0: return "same place"
    if km < 25: return "<25 km (local)"
    if km < 250: return "25-250 km (regional)"
    if km < 1000: return "250-1000 km (long)"
    return ">1000 km (continental/oceanic)"

BUCKETS = ["same place", "<25 km (local)", "25-250 km (regional)",
           "250-1000 km (long)", ">1000 km (continental/oceanic)"]

def era(y):
    if y is None: return "undated"
    if y < 1650: return "pre-1650"
    for lo in range(1650, 2050, 50):
        if y < lo + 50: return f"{lo}-{lo+49}"
    return "post"

ERAS = ["pre-1650"] + [f"{lo}-{lo+49}" for lo in range(1650, 2000, 50)] + ["2000-2049"]

def report(name, es):
    n = len(es)
    moved = [e for e in es if e["km"] > 0]
    kms = sorted(e["km"] for e in es)
    med = kms[n//2] if n else 0
    mean = sum(kms)/n if n else 0
    moved_kms = sorted(e["km"] for e in moved)
    med_m = moved_kms[len(moved_kms)//2] if moved_kms else 0
    print(f"\n=== {name} ===")
    print(f"grounded parent->child links: {n}   moved (diff birthplace): {len(moved)} ({100*len(moved)/n:.0f}%)")
    print(f"km per generation: mean {mean:.0f}, median {med:.1f}; median move-when-moved {med_m:.0f} km")
    cnt = defaultdict(int)
    for e in es: cnt[bucket(e["km"])] += 1
    for b in BUCKETS:
        if cnt[b]: print(f"  {b:34s} {cnt[b]:3d}  ({100*cnt[b]/n:.0f}%)")
    # era table
    print("  era        links  moved%  mean km  >250km")
    by = defaultdict(list)
    for e in es: by[era(e["y"])].append(e)
    for er in ERAS + ["undated"]:
        es2 = by.get(er)
        if not es2: continue
        mv = [e for e in es2 if e["km"] > 0]
        big = [e for e in es2 if e["km"] > 250]
        mk = sum(e["km"] for e in es2)/len(es2)
        print(f"  {er:10s} {len(es2):4d}   {100*len(mv)/len(es2):4.0f}%  {mk:7.0f}  {len(big):3d}")
    # biggest jumps
    top = sorted(es, key=lambda e: -e["km"])[:8]
    print("  biggest single-generation jumps:")
    for e in top:
        print(f"    {e['km']:6.0f} km  {e['p_place']} -> {e['c_place']}  ({e['pname']} -> {e['cname']}, child b.{e['y']})")
    return es

cliff = report("CLIFFORD line", [e for e in edges if in_line(e, "Clifford")])
hart  = report("HART line",     [e for e in edges if in_line(e, "Hart")])
report("BOTH (Clifford+Hart)", [e for e in edges if in_line(e, "Clifford") or in_line(e, "Hart")])
report("WHOLE TREE (all four branches)", edges)

# ---- persistence spells: consecutive-generation runs within 30 km along lineage paths
children_of = defaultdict(list)   # parent -> edges (walking UP: child -> parents)
parents_of = defaultdict(list)
E = {(e["parent"], e["child"]): e for e in edges}
for e in edges:
    parents_of[e["child"]].append(e)

people = {p["id"]: p for p in d["people"]}

def spells(line):
    """Walk every root-to-terminal path through tagged edges; record runs of
    consecutive births within 30 km."""
    tagged = [e for e in edges if in_line(e, line)]
    kids = {e["child"] for e in tagged}
    par = {e["parent"] for e in tagged}
    starts = kids - par  # youngest tagged people
    runs = defaultdict(lambda: [0, None, None, set()])  # anchor label -> [max_run, y_lo, y_hi, people]
    def walk(pid, anchor, run, ylo, yhi, members):
        ups = [e for e in parents_of[pid] if in_line(e, line)]
        ended = True
        for e in ups:
            if e["km"] <= 30:
                walk(e["parent"], anchor, run+1, min(ylo, e["y"] or ylo),
                     max(yhi, e["y"] or yhi), members | {e["pname"]})
                ended = False
            else:
                walk(e["parent"], e["p_place"], 1,
                     e["y"] or 9999, e["y"] or 0, {e["pname"]})
        if ended or not ups:
            r = runs[anchor]
            if run > r[0]:
                runs[anchor] = [run, ylo, yhi, members]
    for s in starts:
        p = people.get(s, {})
        b = p.get("birth") or {}
        walk(s, (b.get("label") or "?"), 1, b.get("year") or 9999,
             b.get("year") or 0, {p.get("name")})
    print(f"\n=== {line}: longest same-area (<=30 km) generation runs ===")
    best = sorted(runs.items(), key=lambda kv: -kv[1][0])[:10]
    for label, (r, ylo, yhi, mem) in best:
        if r >= 2:
            print(f"  {r} generations  {label:28s} ~{ylo}-{yhi}")

spells("Clifford")
spells("Hart")

# ---- odometer: deepest single lineage path, cumulative km
def deepest_path(root_id):
    best = {"len": -1}
    def walk(pid, path_edges):
        ups = parents_of[pid]
        if not ups:
            tot = sum(e["km"] for e in path_edges)
            if len(path_edges) > best["len"]:
                best.update(len=len(path_edges), km=tot, edges=list(path_edges))
            return
        for e in ups:
            path_edges.append(e); walk(e["parent"], path_edges); path_edges.pop()
    walk(root_id, [])
    return best

# straight-line: user (James, b White Rock) -> deepest ancestor
jim = next(p for p in d["people"] if p["name"] == "James Scott Clifford")
bp = deepest_path(jim["id"])
term = bp["edges"][-1]
# terminal parent's coordinates: look up their person record
tp = people.get(term["parent"], {})
tb = tp.get("birth") or {}
print(f"\n=== deepest grounded lineage from James Scott Clifford (b. White Rock 1980) ===")
print(f"generations traversed: {bp['len']}, cumulative path odometer: {bp['km']:.0f} km")
print(f"terminus: {tp.get('name')} at {term['p_place']}")
if tb.get("lat"):
    straight = hav(jim["birth"]["lat"], jim["birth"]["lon"], tb["lat"], tb["lon"])
    print(f"straight-line White Rock -> {term['p_place']}: {straight:.0f} km"
          f"  (wandering ratio {bp['km']/straight:.2f}x)")

# same, per line: deepest path restricted to tagged edges
for line in ("Clifford", "Hart"):
    tagged = [e for e in edges if in_line(e, line)]
    padj = defaultdict(list)
    for e in tagged: padj[e["child"]].append(e)
    kids = {e["child"] for e in tagged} - {e["parent"] for e in tagged}
    best = {"len": -1}
    def walk2(pid, path):
        ups = padj[pid]
        if not ups:
            if len(path) > best["len"]:
                best.update(len=len(path), km=sum(x["km"] for x in path), edges=list(path))
            return
        for e in ups:
            path.append(e); walk2(e["parent"], path); path.pop()
    for k in kids: walk2(k, [])
    if best["len"] > 0:
        t = best["edges"][-1]
        h = best["edges"][0]
        print(f"{line}: deepest tagged path {best['len']} gens, odometer {best['km']:.0f} km, "
              f"{t['p_place']} -> {h['c_place']}")

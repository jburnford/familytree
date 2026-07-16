"""Extract one person's full ancestry as migration-map data.

    python3 extract_ancestry.py "Cameron Clark Clifford Burns"

Walks PARENT_OF backwards from the person; emits out/ancestry_<slug>.json with:
  people  -- every ancestor: generation, branch (which grandparent's subtree),
             birth/death year + place (raw string, QID, coords, precision)
  arcs    -- one per parent->child edge where BOTH birthplaces are grounded and
             differ: the migration between those two generations
  stays   -- parent->child where birthplaces are the SAME place (the family stayed)
  gaps    -- edges where a birthplace is missing or ungrounded: honest holes,
             not silently dropped

Branch = the grandparent whose subtree the ancestor sits in. With pedigree collapse
(cousin marriages) an ancestor can sit in several branches; all are recorded, the
first is primary.
"""

import collections
import csv
import json
import os
import re
import sys

import ladybug as lb

NAMES = sys.argv[1:] or ["Cameron Clark Clifford Burns"]

conn = lb.Connection(lb.Database("out/familytree.lbug"))


def rows(q):
    return list(conn.execute(q))


# ---- root person(s): siblings share every ancestor, so extra roots only add
# themselves at generation 0 (and their own parent edges)
root_ids, root_names = [], []
for NAME in NAMES:
    root = rows(f"MATCH (p:Person) WHERE p.name = '{NAME}' RETURN p.id, p.name")
    if not root:
        root = rows(f"MATCH (p:Person) WHERE p.name CONTAINS '{NAME}' "
                    f"RETURN p.id, p.name")
    assert root, f"no person matching {NAME!r}"
    root_ids.append(root[0][0]); root_names.append(root[0][1])
    print(f"root: {root[0][1]} ({root[0][0]})")
root_id, root_name = root_ids[0], root_names[0]

# ---- parent edges over the whole graph (small; do ancestry walk in python)
parents = collections.defaultdict(list)      # child -> [parent ids]
for a, b in rows("MATCH (a:Person)-[:PARENT_OF]->(b:Person) RETURN a.id, b.id"):
    parents[b].append(a)

# ---- birth/death + grounded place per person
info = {}
for pid, name, sex in rows("MATCH (p:Person) RETURN p.id, p.name, p.sex"):
    info[pid] = {"id": pid, "name": name, "sex": sex or ""}

EVQ = """
MATCH (p:Person)-[:HAS_EVENT]->(e:Event {{type:'{t}'}})
OPTIONAL MATCH (e)-[:OCCURRED_AT]->(pl:Place)
OPTIONAL MATCH (pl)-[:SAME_AS]->(w:WikidataPlace)
RETURN p.id, e.date_start, e.date_raw, e.precision,
       pl.name, w.qid, w.label, w.lat, w.lon
"""
def _score(ev):
    """People often carry several birth records from different sources. Prefer the
    one that can actually go on a map: grounded place > any place > none. Keeping
    'first listed' dropped Eunice Bunn's grounded New York birth for a placeless one
    and silently severed the Bunn arc."""
    return (2 if ev["qid"] else 1 if ev["place_raw"] else 0,
            1 if ev["year"] else 0)


for t, key in (("BIRT", "birth"), ("DEAT", "death")):
    for pid, ds, draw, prec, plname, qid, wlabel, lat, lon in rows(EVQ.format(t=t)):
        if pid not in info:
            continue
        cand = {
            "year": ds.year if ds else None, "date_raw": draw or "",
            "precision": prec or "", "place_raw": plname or "",
            "qid": qid or "", "label": wlabel or "",
            "lat": lat, "lon": lon,
        }
        if key not in info[pid] or _score(cand) > _score(info[pid][key]):
            info[pid][key] = cand

# ---- person-level community overrides: the historian maps a person at the
# community they grew up in, not the hospital they were delivered at. The record
# string is preserved in place_raw; only the map location changes, tagged community.
if os.path.exists("out/person_place_overrides.csv"):
    n = 0
    for o in csv.DictReader(open("out/person_place_overrides.csv", encoding="utf-8")):
        pid = o["person_id"]
        if pid not in info:
            continue
        key = "birth" if o["event"] == "BIRT" else "death"
        b = info[pid].get(key) or {"year": None, "date_raw": "", "precision": "",
                                   "place_raw": ""}
        b.update({"qid": o["qid"], "label": o["label"],
                  "lat": float(o["lat"]), "lon": float(o["lon"]), "community": True})
        info[pid][key] = b
        n += 1
    print(f"person-level community overrides applied: {n}")

# ---- BFS up the tree with paths (generation = path length)
gen = {rid: 0 for rid in root_ids}
branch_of = collections.defaultdict(set)     # pid -> {grandparent ids}
order = list(root_ids)
frontier = [(rid, [rid]) for rid in root_ids]
while frontier:
    nxt = []
    for pid, path in frontier:
        for par in parents.get(pid, []):
            if par not in gen:
                gen[par] = len(path)
                order.append(par)
            elif len(path) < gen[par]:
                gen[par] = len(path)          # shortest path defines generation
            if len(path) >= 2:                # path[2] onward sits under a grandparent
                branch_of[par].add(path[2] if len(path) > 2 else par)
            elif len(path) == 1:              # par IS a grandparent
                branch_of[par].add(par)
            nxt.append((par, path + [par]))
    frontier = nxt

grandparents = [p for p in order if gen[p] == 2]
branch_label = {}
for gp in grandparents:
    surname = (info[gp]["name"].split()[-1] if info[gp]["name"] else gp)
    branch_label[gp] = surname
print(f"ancestors found: {len(order) - 1}  (max generation {max(gen.values())})")
print("branches (grandparents):",
      ", ".join(f"{branch_label[g]}" for g in grandparents) or "—")

# ---- assemble people
people = []
for pid in order:
    p = info[pid]
    brs = sorted(branch_of.get(pid, set()), key=lambda g: grandparents.index(g)
                 if g in grandparents else 99)
    people.append({
        "id": pid, "name": p["name"], "sex": p["sex"], "gen": gen[pid],
        "branches": [branch_label.get(b, "?") for b in brs if b in branch_label],
        "collapse": len(brs) > 1,
        "birth": p.get("birth"), "death": p.get("death"),
    })

# ---- arcs: parent birth -> child birth, per PARENT_OF edge inside the ancestor set
inset = set(gen)
arcs, stays, gaps = [], [], []
for child in order:
    for par in parents.get(child, []):
        if par not in inset:
            continue
        pb = info[par].get("birth") or {}
        cb = info[child].get("birth") or {}
        edge = {
            "parent": par, "parent_name": info[par]["name"],
            "child": child, "child_name": info[child]["name"],
            "gen": gen[child],                # the generation being born
            "branches": sorted({branch_label.get(b, "?")
                                for b in branch_of.get(par, branch_of.get(child, set()))
                                if b in branch_label}),
            "y_parent": pb.get("year"), "y_child": cb.get("year"),
        }
        if pb.get("qid") and cb.get("qid"):
            if pb["qid"] == cb["qid"]:
                stays.append({**edge, "qid": cb["qid"], "label": cb["label"],
                              "lat": cb["lat"], "lon": cb["lon"]})
            else:
                arcs.append({**edge,
                             "from": {"qid": pb["qid"], "label": pb["label"],
                                      "lat": pb["lat"], "lon": pb["lon"]},
                             "to": {"qid": cb["qid"], "label": cb["label"],
                                    "lat": cb["lat"], "lon": cb["lon"]}})
        else:
            why = []
            if not pb:
                why.append(f"{info[par]['name']}: no birth event")
            elif not pb.get("place_raw"):
                why.append(f"{info[par]['name']}: birth has no place")
            elif not pb.get("qid"):
                why.append(f"{info[par]['name']}: '{pb['place_raw'][:40]}' ungrounded")
            if not cb:
                why.append(f"{info[child]['name']}: no birth event")
            elif not cb.get("place_raw"):
                why.append(f"{info[child]['name']}: birth has no place")
            elif not cb.get("qid"):
                why.append(f"{info[child]['name']}: '{cb['place_raw'][:40]}' ungrounded")
            gaps.append({**edge, "why": "; ".join(why)})

out = {
    "root": {"id": root_id, "name": root_name},
    "roots": [{"id": i, "name": n} for i, n in zip(root_ids, root_names)],
    "max_gen": max(gen.values()),
    "branches": [branch_label[g] for g in grandparents],
    "people": people, "arcs": arcs, "stays": stays, "gaps": gaps,
}
if len(root_names) > 1:      # cameron_desmond_clifford_burns, not two full names
    slug_name = " ".join(n.split()[0] for n in root_names) \
                + " " + " ".join(root_names[0].split()[-2:])
else:
    slug_name = root_name
slug = re.sub(r"\W+", "_", slug_name.lower()).strip("_")
path = f"out/ancestry_{slug}.json"
json.dump(out, open(path, "w"), default=str)

n_ok = len(arcs) + len(stays)
print(f"\nedges: {n_ok + len(gaps)} parent->child")
print(f"  migrations (arc)   {len(arcs)}")
print(f"  stayed put (dot)   {len(stays)}")
print(f"  gaps (no place)    {len(gaps)}")
grounded = sum(1 for p in people if (p.get('birth') or {}).get('qid'))
print(f"ancestors with grounded birthplace: {grounded}/{len(people)}")
print(f"wrote {path}")

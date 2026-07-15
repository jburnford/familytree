"""Diff a Claude-in-Chrome mined branch against the GEDCOM-derived graph.

Ancestry personId -> GEDCOM xref mapping (verified against this export):
    "392413390677"  -> I392413390677
    "-719320610"    -> I_719320610      (leading '-' becomes '_')
So people join on ID, not on name. No fuzzy matching, no false merges.
"""

import csv
import json
import sys

MINED = sys.argv[1] if len(sys.argv) > 1 else "mined/burns.json"


def xref(person_id):
    pid = str(person_id)
    return "I" + ("_" + pid[1:] if pid.startswith("-") else pid)


data = json.load(open(MINED, encoding="utf-8"))
people = data["people"]

P = {r["id"]: r for r in csv.DictReader(open("out/csv/person.csv", encoding="utf-8"))}
parent_of = set()
for r in csv.DictReader(open("out/csv/parent_of.csv", encoding="utf-8")):
    parent_of.add((r["from"], r["to"]))

print(f"mined branch : {data['export']['branch']}")
print(f"tree         : {data['export']['tree']}  (id {data['export']['treeId']})")
print(f"people mined : {len(people)}\n")

known, new = [], []
for p in people:
    x = xref(p["personId"])
    (known if x in P else new).append((x, p))

print(f"=== ALREADY IN GRAPH ({len(known)}) ===")
for x, p in known:
    print(f"  {x:18s} {p['name']}")

print(f"\n=== NEW PEOPLE ({len(new)}) ===")
for x, p in new:
    print(f"  {x:18s} {p['name']:28s} {p.get('lifeRange','')}")

# new parent->child edges implied by the mined relationships
new_edges, known_edges = [], 0
for p in people:
    child = xref(p["personId"])
    for role in ("fathers", "mothers"):
        for par in p.get("relationships", {}).get(role, []):
            e = (xref(par["id"]), child)
            if e in parent_of:
                known_edges += 1
            else:
                new_edges.append((par["name"], p["name"], e))

print(f"\n=== NEW PARENT->CHILD EDGES ({len(new_edges)}) ===")
print(f"    ({known_edges} edges already in the graph, consistent)")
for pname, cname, e in new_edges:
    tag = "" if e[0] in P else "  [new person]"
    print(f"  {pname:26s} -> {cname}{tag}")

# does this actually extend any dead end?
deadends = {r["to"] for r in csv.DictReader(open("out/csv/parent_of.csv", encoding="utf-8"))}
print("\n=== DEAD ENDS RESOLVED ===")
resolved = []
for pname, cname, e in new_edges:
    cid = e[1]
    if cid in P and cid not in deadends:
        resolved.append((cname, pname))
if resolved:
    for cname, pname in resolved:
        print(f"  {cname:26s} now has parent {pname}")
else:
    print("  (none — all new edges are among newly added people)")

print("\n=== STILL DEAD-ENDED AFTER MERGE ===")
mined_ids = {xref(p["personId"]) for p in people}
gets_parent = {e[1] for _, _, e in new_edges} | {c for _, c in parent_of}
for p in people:
    x = xref(p["personId"])
    if x not in gets_parent:
        print(f"  {p['name']:28s} {p.get('lifeRange','')}  <- no parents in Ancestry either")

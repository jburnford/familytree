"""Re-ground ONLY the places affected by a change, and merge into the verified set.

Re-running all 1206 places to fix 43 is waste. This takes a substring filter, resolves
just the places that match, and patches out/place_qid_verified.csv in place.

    python3 patch_places.py london basingstoke
"""

import csv
import sys

import ground_places as g

terms = [t.lower() for t in sys.argv[1:]] or ["london"]

places = list(csv.DictReader(open("out/csv/place.csv", encoding="utf-8")))
ev = {}
for r in csv.DictReader(open("out/csv/occurred_at.csv", encoding="utf-8")):
    ev[r["to"]] = ev.get(r["to"], 0) + 1
g.ev = ev

targets = [p for p in places if any(t in p["name"].lower() for t in terms)]
print(f"affected place strings: {len(targets)} of {len(places)}  (terms: {terms})\n")

# reuse the real resolver by driving it one place at a time
overrides = {}
for o in csv.DictReader(open("out/place_overrides.csv", encoding="utf-8")):
    overrides[o["place"].strip()] = o

rejected = set()
import os
if os.path.exists("out/place_rejected.csv"):
    for r in csv.DictReader(open("out/place_rejected.csv", encoding="utf-8")):
        rejected.add(r["place"].strip())

auto, review, miss = [], [], []
for p in targets:
    name = p["name"]
    nev = ev.get(p["id"], 0)

    if name.strip() in rejected:          # the historian said no. Write nothing.
        print(f"  REJECT  {nev:>3}ev  {name[:44]:44s} (human decision)")
        miss.append({"place_id": p["id"], "place": name, "events": nev})
        continue

    ov = overrides.get(name.strip())
    if ov:
        rows = g.sparql(f"SELECT ?c WHERE {{ wd:{ov['qid']} wdt:P625 ?c . }} LIMIT 1")
        m = g.re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", rows[0]["c"] if rows else "")
        auto.append({"place_id": p["id"], "place": name, "events": nev,
                     "qid": ov["qid"], "label": ov["label"], "desc": ov.get("note", "")[:80],
                     "lat": m.group(2) if m else "", "lon": m.group(1) if m else "",
                     "container": "—", "method": "human", "rule": "override"})
        print(f"  HUMAN   {nev:>3}ev  {name[:44]:44s} -> {ov['qid']} {ov['label']}")
        continue

    parts = [x.strip() for x in name.split(",") if x.strip()]
    leaf, chain = parts[0], parts[1:]
    cands, method, container = [], "", ""
    if not chain:
        cq, lab, dsc = g.resolve_container([leaf])
        if cq:
            cands = [{"qid": cq, "label": lab, "desc": dsc, "coord": ""}]
            method, container = "self", "—"
    for depth in range(len(chain)):
        if cands:
            break
        cq, lab, dsc = g.resolve_container(chain[depth:])
        if not cq:
            continue
        cands, _ = g.lookup(cq, leaf, dsc)
        container = lab or ""
        if cands:
            if depth > 0:
                good = [c for c in cands if g.corroborated(c, chain[:depth])]
                cands = good or cands
            cands, _ = g.demote_statistical(cands)
            method = "containment" if depth == 0 else f"containment(+{depth} up)"

    if not cands:                         # same last-resort the full pipeline uses
        vs = g.mcp_search(f"{name} (historical place, settlement)")
        cands = [c for c in vs
                 if c["label"].strip().lower() == leaf.strip().lower()
                 and not g.JUNK.search(c["desc"])
                 and g.keepable(c)
                 and g.corroborated(c, chain)]
        method = "vector"

    # THE GATE: it must exist on a map. Without this, containment happily returns
    # Amtrak trains and Watsonian vice-counties (botanical recording grids).
    if cands:
        need = [c["qid"] for c in cands if not (c.get("coord") or "")]
        if need:
            real = g.is_place(need)
            cands = [c for c in cands if (c.get("coord") or "") or c["qid"] in real]

    row = {"place_id": p["id"], "place": name, "events": nev,
           "container": container, "method": method, "rule": ""}
    if len(cands) == 1:
        c = cands[0]
        coord = c.get("coord") or ""
        if not coord:
            rows = g.sparql(f"SELECT ?c WHERE {{ wd:{c['qid']} wdt:P625 ?c . }} LIMIT 1")
            coord = rows[0]["c"] if rows else ""
        m = g.re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", coord)
        row.update({"qid": c["qid"], "label": c["label"], "desc": c["desc"],
                    "lat": m.group(2) if m else "", "lon": m.group(1) if m else ""})
        auto.append(row)
        print(f"  AUTO    {nev:>3}ev  {name[:44]:44s} -> {c['qid']} {c['label']}")
    elif cands:
        print(f"  review  {nev:>3}ev  {name[:44]:44s} -> {len(cands)} candidates")
        review.append(row)
    else:
        print(f"  MISS    {nev:>3}ev  {name[:44]:44s}")
        miss.append(row)
g.save_cache()

# ---- merge into the verified set: replace matching place_ids, keep everything else
existing = list(csv.DictReader(open("out/place_qid_verified.csv", encoding="utf-8")))
cols = list(existing[0].keys())
patched = {r["place_id"]: r for r in existing}
touched = {p["id"] for p in targets}

for pid in touched:                       # drop old rows for affected places
    patched.pop(pid, None)
for r in auto:                            # add the new resolutions
    patched[r["place_id"]] = {c: r.get(c, "") for c in cols}

out = sorted(patched.values(), key=lambda r: -int(r["events"]))
with open("out/place_qid_verified.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(out)

print(f"\n  re-grounded : {len(auto)} auto, {len(review)} review, {len(miss)} miss")
print(f"  verified set: {len(existing)} -> {len(out)} rows")
print("  wrote out/place_qid_verified.csv")

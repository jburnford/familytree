"""Collapse the many GEDCOM place strings onto the real places they denote.

"Rowley, Essex, Massachusetts, United States", "Rowley, Essex Co, Mass", and even
"Rowley, Essex, Maine, United States" (a typo) are ONE town. The Wikidata QID is the
identity key that says so.

Emits:
  out/csv/wikidata_place.csv  -- one row per REAL place (the thing)
  out/csv/same_as.csv         -- Place string -> WikidataPlace (the crosswalk)

The raw Place nodes stay exactly as the GEDCOM wrote them. Provenance is not merged;
only identity is.
"""

import csv
import collections
import os

rows = list(csv.DictReader(open("out/place_qid_verified.csv", encoding="utf-8")))

byq = collections.defaultdict(list)
for r in rows:
    byq[r["qid"]].append(r)

wp, sameas = [], []
for qid, group in byq.items():
    best = max(group, key=lambda r: int(r["events"]))       # richest string wins the label
    lat = lon = ""
    for g in group:
        if g["lat"]:
            lat, lon = g["lat"], g["lon"]
            break
    wp.append({
        "qid": qid,
        "label": best["label"],
        "description": best["desc"],
        "lat": lat or "",
        "lon": lon or "",
        "n_variants": len(group),
        "verified": "true",
    })
    for g in group:
        sameas.append({"from": g["place_id"], "to": qid})

os.makedirs("out/csv", exist_ok=True)
with open("out/csv/wikidata_place.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["qid", "label", "description", "lat", "lon",
                                       "n_variants", "verified"])
    w.writeheader()
    w.writerows(sorted(wp, key=lambda r: -r["n_variants"]))
with open("out/csv/same_as.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["from", "to"])
    w.writeheader()
    w.writerows(sameas)

merged = sum(1 for v in byq.values() if len(v) > 1)
print(f"place strings      {len(rows)}")
print(f"real places (QIDs) {len(byq)}")
print(f"  of which merged from >1 string: {merged}")
print(f"  strings eliminated:             {len(rows) - len(byq)}")
print(f"\nwrote out/csv/wikidata_place.csv ({len(wp)}) and out/csv/same_as.csv ({len(sameas)})")

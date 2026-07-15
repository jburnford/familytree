"""Apply every recorded decision to the grounding files WITHOUT re-resolving.

The slow loop was: edit rule -> re-run resolver -> wait on rate-limited lookups for
answers we already had. This replaces it: overrides, rejections, and the decision
rules (corroboration incl. historic-county equivalence, not-a-place, preferences)
run locally over the candidate lists already sitting in place_review.csv.
Network use: exactly one bulk coordinate query.
"""

import csv
import re
import sys

import ground_places as g

VER, REV, UNM = ("out/place_qid_verified.csv", "out/place_review.csv",
                 "out/place_unmatched.csv")
COLS = ["place_id", "place", "events", "qid", "label", "desc", "lat", "lon",
        "container", "method", "rule"]

verified = list(csv.DictReader(open(VER, encoding="utf-8")))
review = list(csv.DictReader(open(REV, encoding="utf-8")))
unmatched = list(csv.DictReader(open(UNM, encoding="utf-8")))
overrides = {o["place"].strip(): o
             for o in csv.DictReader(open("out/place_overrides.csv", encoding="utf-8"))}
rejected = {r["place"].strip()
            for r in csv.DictReader(open("out/place_rejected.csv", encoding="utf-8"))}
g.load_established()

CAND = re.compile(r"(Q\d+)=(.*?) \((.*?)\)(?: --.*)?$")

promoted, still_review, still_unm = [], [], []

# 1) overrides + rejections win everywhere; drop stale rows for those strings
byplace = {}
for r in verified:
    byplace[r["place"].strip()] = r
for key, ov in overrides.items():
    row = byplace.get(key)
    if row and row.get("qid") != ov["qid"]:
        row.update({"qid": ov["qid"], "label": ov["label"],
                    "desc": ov.get("note", "")[:80], "lat": "", "lon": "",
                    "container": "—", "method": "human",
                    "rule": "override" + ("+PROVISIONAL" if ov.get("uncertain") else "")})

def decide(row):
    """Run the decision layer locally on a review row's stored candidates."""
    place = row["place"].strip()
    if place in rejected:
        return "rej", None
    ov = overrides.get(place)
    if ov:
        return "auto", {"qid": ov["qid"], "label": ov["label"],
                        "desc": ov.get("note", "")[:80], "method": "human",
                        "rule": "override" + ("+PROVISIONAL" if ov.get("uncertain") else "")}
    cands = []
    for part in (row.get("candidates") or "").split(" | "):
        m = CAND.match(part.strip())
        if m:
            cands.append({"qid": m.group(1), "label": m.group(2),
                          "desc": m.group(3), "coord": ""})
    if not cands:
        return "unm", None
    parts = [x.strip(" '\"") for x in place.split(",") if x.strip(" '\"")]
    leaf, chain = parts[0], parts[1:]
    cands = [c for c in cands if g.keepable(c)]
    if chain:
        good = [c for c in cands if g.corroborated(c, chain)]
        if not good:
            return "rev", None     # nothing matches the stated region: human's call
        cands = good
    cands, dem = g.demote_statistical(cands)
    pref = []
    if len(cands) > 1:
        cands, pref = g.apply_preferences(cands, leaf, None, place)
    if len(cands) == 1:
        rules = (["cdp-demoted"] if dem else []) + pref + ["desc-confirms-region"]
        return "auto", {"qid": cands[0]["qid"], "label": cands[0]["label"],
                        "desc": cands[0]["desc"], "method": row.get("method", ""),
                        "rule": "+".join(rules)}
    return "rev", None

for row in review + [u for u in unmatched if u["place"].strip() in overrides]:
    kind, upd = decide(row)
    if kind == "auto":
        promoted.append({**{c: row.get(c, "") for c in COLS}, **upd})
    elif kind == "rev":
        still_review.append(row)
    elif kind == "unm":
        still_unm.append(row)
unm_keep = [u for u in unmatched if u["place"].strip() not in overrides]

# 2) one bulk coordinate query for everything that needs one
need = sorted({r["qid"] for r in promoted if not r.get("lat")} |
              {r["qid"] for r in byplace.values() if r.get("qid") and not r.get("lat")})
coords = {}
for i in range(0, len(need), 150):
    vals = " ".join(f"wd:{q}" for q in need[i:i+150])
    try:
        rows_ = g.sparql(f"SELECT ?item ?c WHERE {{ VALUES ?item {{ {vals} }} "
                         f"?item wdt:P625 ?c . }}")
    except g.QueryFailed as e:
        # a transient endpoint flap must not abort the whole decision pass --
        # rows just keep empty coords and the next run fills them
        print(f"  ! coord chunk failed ({e}); continuing without")
        continue
    for b in rows_:
        m = re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", b["c"])
        if m:
            coords[b["item"].rsplit("/", 1)[-1]] = (m.group(2), m.group(1))
for r in list(byplace.values()) + promoted:
    if r.get("qid") in coords and not r.get("lat"):
        r["lat"], r["lon"] = coords[r["qid"]]

# 3) merge + write
seen = set(byplace)
for r in promoted:
    key = r["place"].strip()
    if key not in seen:
        byplace[key] = r
        seen.add(key)
out = sorted(byplace.values(), key=lambda r: -int(r["events"]))
with open(VER, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
    w.writeheader(); w.writerows(out)
with open(REV, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "n", "candidates",
                                       "container", "method", "rule"], extrasaction="ignore")
    w.writeheader(); w.writerows(sorted(still_review, key=lambda r: -int(r["events"])))
with open(UNM, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "container",
                                       "method", "rule"], extrasaction="ignore")
    w.writeheader(); w.writerows(sorted(unm_keep, key=lambda r: -int(r["events"])))

pe = sum(int(r["events"]) for r in promoted)
print(f"promoted {len(promoted)} strings ({pe} events) with zero re-resolution")
print(f"verified: {len(verified)} -> {len(out)} | review: {len(review)} -> "
      f"{len(still_review)} | unmatched: {len(unmatched)} -> {len(unm_keep)}")
for r in sorted(promoted, key=lambda r: -int(r["events"]))[:14]:
    print(f"   {r['events']:>3}ev  {r['place'][:44]:44s} -> {r['qid']} {r['label'][:20]}"
          f"  [{r['rule'].split('+')[-2] if '+' in r['rule'] else r['rule']}]")

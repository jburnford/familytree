"""Audit view for thinly-evidenced places.

A place with 146 events is self-verifying -- it is obviously the family's home town.
A place with ONE event is not: the QID could be a same-named town in the wrong state,
a river, or a village in Barbados. The only way to judge is to see the actual event --
who, what, when -- and ask whether it is plausible for this family.

So: every WikidataPlace with <3 events, with its events, the people, and every raw
string the records used. Sorted so the most suspicious come first.
"""

import collections
import csv
import json
import os

import ladybug as lb

MAX_EVENTS = 3

conn = lb.Connection(lb.Database("out/familytree.lbug"))

# how each place was grounded (method/rule live in the CSV, not the graph)
meta = {}
for r in csv.DictReader(open("out/place_qid_verified.csv", encoding="utf-8")):
    m = meta.setdefault(r["qid"], {"methods": set(), "rules": set()})
    m["methods"].add(r["method"])
    if r["rule"]:
        m["rules"].add(r["rule"])

rows = conn.execute("""
MATCH (p:Person)-[:HAS_EVENT]->(e:Event)-[:OCCURRED_AT]->(pl:Place)-[:SAME_AS]->(w:WikidataPlace)
RETURN w.qid, w.label, w.description, w.lat, w.lon, w.n_variants,
       e.type, e.detail, e.evclass, e.date_raw, e.date_start, p.name, p.id, pl.name
""")

places = {}
for qid, label, desc, lat, lon, nvar, etype, edet, ecls, draw, dstart, who, pid, raw in rows:
    p = places.setdefault(qid, {
        "qid": qid, "label": label, "desc": desc or "",
        "lat": lat, "lon": lon, "n_variants": nvar,
        "events": [], "strings": collections.Counter(),
    })
    p["events"].append({"type": etype, "detail": edet or "", "cls": ecls,
                        "date": draw or "",
                        "year": dstart.year if dstart else None,
                        "who": who, "pid": pid})
    p["strings"][raw] += 1

# Ports are not places the family lived. Havana is a Departure on a 1912 manifest;
# Durban is where Laura Burpee sailed for Southampton in 1935. They are correctly
# grounded and correctly recorded -- they simply are not what this audit is FOR,
# which is "is this a plausible place for this family to have been rooted?"
travel_only = [p for p in places.values()
               if {e["cls"] for e in p["events"]} <= {"TRAVEL", "OTHER"}]
TRAVEL_QIDS = {p["qid"] for p in travel_only}

# Places the historian has already ruled on. They leave the queue for good -- a review
# tool that keeps re-asking settled questions is worse than no tool.
confirmed = {}
if os.path.exists("out/place_confirmed.csv"):
    for c in csv.DictReader(open("out/place_confirmed.csv", encoding="utf-8")):
        confirmed[c["qid"]] = c

# Explicitly rejected: the record points at nothing groundable. Recording the decision
# matters -- otherwise the place silently reappears in the queue every rebuild.
rejected = {}
if os.path.exists("out/place_rejected.csv"):
    for r in csv.DictReader(open("out/place_rejected.csv", encoding="utf-8")):
        rejected[r["place"].strip()] = r

# A PROVISIONAL override is a decision made under doubt. It must stay in the queue --
# writing a QID is not the same as being sure of it, and the flag is the whole point.
uncertain = {}
if os.path.exists("out/place_overrides.csv"):
    for o in csv.DictReader(open("out/place_overrides.csv", encoding="utf-8")):
        if o.get("uncertain"):
            uncertain[o["qid"]] = o

thin = [p for p in places.values()
        if (len(p["events"]) < MAX_EVENTS or p["qid"] in uncertain)
        and p["qid"] not in TRAVEL_QIDS
        and p["qid"] not in confirmed]

# --- suspicion scoring: what would make a historian look twice?
NOT_SETTLEMENT = ("river", "dam", "stream", "brook", "mountain", "lake", "bay",
                  "island", "castle", "church", "building", "district",
                  "electoral", "constituency", "region of")
CORE = lambda p: (p["lat"] is not None and -140 <= p["lon"] <= 5 and 24 <= p["lat"] <= 62)

for p in thin:
    m = meta.get(p["qid"], {"methods": set(), "rules": set()})
    p["methods"] = sorted(m["methods"])
    p["rules"] = sorted(m["rules"])
    flags = []
    if "vector" in m["methods"]:
        flags.append("grounded by similarity search, not containment")
    if any(x.startswith("containment(+") for x in m["methods"]):
        flags.append("container was widened to find it")
    if any("UNVERIFIED" in r for r in m["rules"]):
        flags.append("could not be corroborated against the stated region")
    d = p["desc"].lower()
    if any(w in d for w in NOT_SETTLEMENT):
        flags.append(f"not obviously a settlement: “{p['desc']}”")
    if not CORE(p):
        flags.append("far outside the family's Atlantic world")
    if p["lat"] is None:
        flags.append("no coordinates")
    if p["qid"] in uncertain:
        flags.insert(0, "PROVISIONAL — " + uncertain[p["qid"]]["note"][:170])
    p["flags"] = flags
    p["score"] = len(flags)
    p["strings"] = [[n, s] for s, n in p["strings"].most_common()]
    p["events"].sort(key=lambda e: (e["year"] or 9999))

thin.sort(key=lambda p: (-p["score"], len(p["events"]), p["label"]))

# places sharing a label -> possible duplicate QIDs (Basingstoke vs Basingstoke and Deane)
bylabel = collections.defaultdict(list)
for p in places.values():
    bylabel[p["label"].split(" and ")[0].split(",")[0].strip().lower()].append(p)
dupes = [[{"qid": x["qid"], "label": x["label"], "desc": x["desc"],
           "events": len(x["events"])} for x in v]
         for v in bylabel.values() if len(v) > 1]

print(f"ports excluded from the audit (travel only): {len(travel_only)}")
for p in travel_only:
    ev = ", ".join(f"{e['detail'] or e['type']} — {e['who']}" for e in p["events"][:2])
    print(f"   {p['label']:16s} {ev}")
print()
print(f"confirmed by you (removed from the queue): {len(confirmed)}")
for q, c in confirmed.items():
    print(f"   {q:11s} {c['label']}")
print()
print(f"places with <{MAX_EVENTS} events: {len(thin)} of {len(places)}")
print(f"  flagged for a second look: {sum(1 for p in thin if p['flags'])}")
print(f"  possible duplicate QIDs   : {len(dupes)}")
for d in dupes[:6]:
    print("   " + "  ~  ".join(f"{x['qid']}={x['label']} ({x['events']}ev)" for x in d))

os.makedirs("out", exist_ok=True)
ports = sorted(
    ({"qid": p["qid"], "label": p["label"], "desc": p["desc"],
      "events": [{"type": e["type"], "detail": e["detail"], "date": e["date"],
                  "who": e["who"]} for e in p["events"]],
      "strings": [[n, s] for s, n in p["strings"].most_common()]}
     for p in travel_only),
    key=lambda p: -len(p["events"]))

json.dump({"thin": thin, "dupes": dupes, "ports": ports,
           "confirmed": len(confirmed),
           "total_places": len(places),
           "counts": {"1": sum(1 for p in thin if len(p["events"]) == 1),
                      "2": sum(1 for p in thin if len(p["events"]) == 2)}},
          open("out/review_data.json", "w"), default=str)
print("\nwrote out/review_data.json")

"""Build a prioritized work list of extendable dead-ends for record mining.

A "dead end" = a person with NO parents in the tree but WITH records attached.
Those records (censuses, birth/marriage registrations) typically name the very
parents that are missing -- so each row is a concrete, evidence-backed lead.

Emits out/hint_worklist.csv, sorted by how much evidence is already sitting there.
"""

import csv
import collections
import re

P = {r["id"]: r for r in csv.DictReader(open("out/csv/person.csv", encoding="utf-8"))}
EVT = {r["id"]: r for r in csv.DictReader(open("out/csv/event.csv", encoding="utf-8"))}
SRC = {r["id"]: r for r in csv.DictReader(open("out/csv/source.csv", encoding="utf-8"))}
PLC = {r["id"]: r for r in csv.DictReader(open("out/csv/place.csv", encoding="utf-8"))}

has_parent = set()
for r in csv.DictReader(open("out/csv/parent_of.csv", encoding="utf-8")):
    has_parent.add(r["to"])

# events per person, and the place/date of birth
pev = collections.defaultdict(list)
for r in csv.DictReader(open("out/csv/has_event_person.csv", encoding="utf-8")):
    pev[r["from"]].append(r["to"])
evplace = {r["from"]: r["to"] for r in csv.DictReader(open("out/csv/occurred_at.csv", encoding="utf-8"))}

# citations per person (record-level) and per event
cites = collections.defaultdict(list)
for r in csv.DictReader(open("out/csv/cites_person.csv", encoding="utf-8")):
    cites[r["from"]].append(r)
ev_owner = {}
for r in csv.DictReader(open("out/csv/has_event_person.csv", encoding="utf-8")):
    ev_owner[r["to"]] = r["from"]
for r in csv.DictReader(open("out/csv/cites_event.csv", encoding="utf-8")):
    owner = ev_owner.get(r["from"])
    if owner:
        cites[owner].append(r)

# Record types that actually name parents -- these are the high-value leads.
NAMES_PARENTS = re.compile(r"census|birth|baptis|christen|marriage|death|obitu", re.I)

rows = []
for pid, p in P.items():
    if pid in has_parent:
        continue
    cs = cites.get(pid, [])
    if not cs:
        continue

    # dedupe citations by source+page
    seen, uniq = set(), []
    for c in cs:
        k = (c["to"], c["page"][:80])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(c)

    birth = birthplace = ""
    for eid in pev.get(pid, []):
        e = EVT.get(eid, {})
        if e.get("type") == "BIRT":
            birth = e.get("date_raw", "")
            pl = evplace.get(eid)
            birthplace = PLC.get(pl, {}).get("name", "") if pl else ""

    # rank: does any attached record actually name parents?
    strong = [c for c in uniq
              if NAMES_PARENTS.search(SRC.get(c["to"], {}).get("title", "") + " " + c["page"])]

    recs = []
    for c in uniq:
        t = SRC.get(c["to"], {}).get("title", "?")
        u = c.get("url", "")
        recs.append(f"{t} :: {c['page'][:90]}" + (f" :: {u}" if u else ""))

    rows.append({
        "person_id": pid,
        "name": p["name"],
        "surname": p["surname"],
        "birth": birth,
        "birthplace": birthplace,
        "n_records": len(uniq),
        "n_parent_naming": len(strong),
        "apids": " ".join(sorted({c["apid"] for c in uniq if c["apid"]})),
        "records": " ||| ".join(recs),
    })

rows.sort(key=lambda r: (-r["n_parent_naming"], -r["n_records"]))

with open("out/hint_worklist.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["person_id", "name", "surname", "birth", "birthplace",
                                       "n_records", "n_parent_naming", "apids", "records"])
    w.writeheader()
    w.writerows(rows)

print(f"dead-ends with records: {len(rows)}")
print(f"  of which have parent-naming records (census/birth/marriage): "
      f"{sum(1 for r in rows if r['n_parent_naming'] > 0)}")
print(f"\nby surname (top 12):")
c = collections.Counter(r["surname"] for r in rows)
for s, n in c.most_common(12):
    print(f"  {n:3d}  {s}")
print("\n--- Burns rows ---")
for r in rows:
    if r["surname"] == "Burns":
        print(f"  {r['name']} (b.{r['birth']}) — {r['n_records']} records, "
              f"{r['n_parent_naming']} name parents")
        for rec in r["records"].split(" ||| "):
            print(f"      - {rec}")
print("\nwrote out/hint_worklist.csv")

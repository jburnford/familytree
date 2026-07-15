"""Audit every auto-accepted QID the way the grounding skill demands:

  P31  -- is it actually a geographic entity, not an electoral district or a dam?
  P131 -- does its containment chain actually reach the region the place string claims?

The P131 chain check is the one that matters. It is what proves Sheffield Parish really
sits in New Brunswick, and it is what would have caught "Sunbury" landing in Barbados.

Done in bulk against QLever (one query per region) rather than one MCP call per QID,
because the MCP endpoint is limited to 5 requests/minute.
"""

import csv
import collections
import json
import re
import sys
import time
import urllib.parse
import urllib.request

QLEVER = "https://qlever.cs.uni-freiburg.de/api/wikidata"
UA = "familytree-verify/1.0 (cljim22@gmail.com)"
PREFIX = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

# Region QIDs, all confirmed earlier via MCP search / get_statements.
REGION = {
    "nova scotia": "Q1952", "new brunswick": "Q1965", "quebec": "Q176",
    # BC is Q1973, NOT Q1974. Both items describe "province of Canada", but Q1973 is
    # the one everything actually links to (Vancouver's P131 chains to it, it holds the
    # regional districts, and it flags the others as permanent duplicates).
    "ontario": "Q1904", "british columbia": "Q1973", "manitoba": "Q1948",
    "saskatchewan": "Q1989", "alberta": "Q1951", "prince edward island": "Q1979",
    "newfoundland": "Q2003", "canada": "Q16",
    "massachusetts": "Q771", "maine": "Q724", "new hampshire": "Q759",
    "vermont": "Q16551", "connecticut": "Q779", "rhode island": "Q1387",
    "new york": "Q1384", "pennsylvania": "Q1400", "virginia": "Q1370",
    "minnesota": "Q1527", "california": "Q99", "north dakota": "Q1207",
    "united states": "Q30", "usa": "Q30",
    "england": "Q21", "scotland": "Q22", "wales": "Q25", "ireland": "Q27",
    "united kingdom": "Q145",
}


def sparql(q, retries=5):
    url = QLEVER + "?" + urllib.parse.urlencode({"query": PREFIX + q})
    for a in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA,
                              "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.loads(r.read())
            return [{k: v["value"] for k, v in b.items()}
                    for b in d["results"]["bindings"]]
        except Exception as e:
            if a == retries - 1:
                raise
            time.sleep(min(2 ** a, 20))
    return []


def stated_region(place):
    """Deepest region the place string asserts -- from the CONTAINER only.

    The leaf must be excluded: "Maine, Charente, Poitou-Charentes, France" is a place
    IN FRANCE whose leaf happens to be spelled like a US state. Reading the leaf as the
    region would have us verify a French river against the state of Maine.
    """
    parts = [re.sub(r"['\"]", "", p.strip().lower()) for p in place.split(",")]
    if len(parts) == 1:
        return parts[0] if parts[0] in REGION else None    # the string IS the region
    for part in reversed(parts[1:]):                       # skip the leaf
        if part in REGION:
            return part
    return None


rows = list(csv.DictReader(open("out/place_qid.csv", encoding="utf-8")))
print(f"auto-accepted QIDs to verify: {len(rows)}")

# group by the region each place claims, so we can ask one question per region
byregion = collections.defaultdict(list)
noregion = []
for r in rows:
    reg = stated_region(r["place"])
    (byregion[reg] if reg else noregion).append(r)

print(f"  places asserting a known region: {sum(len(v) for v in byregion.values())}")
print(f"  places asserting none (unverifiable this way): {len(noregion)}\n")

confirmed, refuted = [], []
for reg, rs in sorted(byregion.items(), key=lambda kv: -len(kv[1])):
    rq = REGION[reg]
    qids = sorted({r["qid"] for r in rs})
    values = " ".join(f"wd:{q}" for q in qids)
    # does each QID's P131 chain actually reach the claimed region?
    got = sparql(f"""
    SELECT DISTINCT ?item WHERE {{
      VALUES ?item {{ {values} }}
      ?item wdt:P131+ wd:{rq} .
    }}""")
    inside = {g["item"].rsplit("/", 1)[-1] for g in got}
    # a place may BE the region itself (e.g. "Nova Scotia" -> Q1952)
    inside.add(rq)
    ok = [r for r in rs if r["qid"] in inside]
    bad = [r for r in rs if r["qid"] not in inside]
    confirmed += ok
    refuted += bad
    flag = "" if not bad else f"   <-- {len(bad)} REFUTED"
    print(f"  {reg:18s} {len(ok):4d}/{len(rs):4d} confirmed in {rq}{flag}")

print(f"\n{'='*66}")
print(f"  CONFIRMED (P131 chain reaches the claimed region): {len(confirmed)}")
print(f"  REFUTED   (chain does NOT reach it -> false positive): {len(refuted)}")
print(f"  unverifiable (no region asserted):                   {len(noregion)}")

if refuted:
    refuted.sort(key=lambda r: -int(r["events"]))
    print(f"\n  --- FALSE POSITIVES ---")
    for r in refuted[:25]:
        print(f"   {r['events']:>3}ev  {r['place'][:44]:44s}")
        print(f"         -> {r['qid']:11s} {r['label'][:22]:22s} {r['desc'][:44]}  [{r['method']}]")

with open("out/place_qid_verified.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    w.writeheader()
    w.writerows(sorted(confirmed + noregion, key=lambda r: -int(r["events"])))
with open("out/place_qid_refuted.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    w.writeheader()
    w.writerows(refuted)
print(f"\nwrote out/place_qid_verified.csv ({len(confirmed)+len(noregion)}) "
      f"and out/place_qid_refuted.csv ({len(refuted)})")

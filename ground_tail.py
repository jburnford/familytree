"""Re-ground the TAIL: every place string not already in the verified set.

Everything settled stays settled -- human overrides, confirmations, rejections, and
the 474 verified strings are untouched. This pass exists because the review queue is
mostly four recurring collisions (leaf-equals-container, settlement-vs-parish,
current-vs-former, census phrasing), which apply_preferences() now breaks
deterministically, with every rule-decided row tagged for audit.

New auto-accepts are verified the same way the originals were: the QID's P131 chain
must actually reach the region the place string claims. Failures demote to review.
"""

import collections
import concurrent.futures as cf
import csv
import os
import re

import ground_places as g

VERIFIED = "out/place_qid_verified.csv"
COLS = ["place_id", "place", "events", "qid", "label", "desc", "lat", "lon",
        "container", "method", "rule"]

# Region QIDs for the P131 verification. All confirmed earlier via MCP/QLever output.
# BC is Q1973 (NOT Q1974 -- Wikidata carries duplicates; Q1973 is the one everything
# links to). A region wrongly listed here can only REFUTE, sending a place to review
# rather than silently accepting it -- the safe failure direction.
REGION = {
    "nova scotia": "Q1952", "new brunswick": "Q1965", "quebec": "Q176",
    "ontario": "Q1904", "british columbia": "Q1973", "manitoba": "Q1948",
    "saskatchewan": "Q1989", "alberta": "Q1951", "prince edward island": "Q1979",
    "newfoundland": "Q2003", "canada": "Q16",
    "massachusetts": "Q771", "maine": "Q724", "new hampshire": "Q759",
    "vermont": "Q16551", "connecticut": "Q779", "rhode island": "Q1387",
    "new york": "Q1384", "pennsylvania": "Q1400", "virginia": "Q1370",
    "minnesota": "Q1527", "california": "Q99", "north dakota": "Q1207",
    "united states": "Q30", "usa": "Q30",
    "england": "Q21", "scotland": "Q22", "united kingdom": "Q145",
}


def stated_region(place):
    parts = [re.sub(r"['\"]", "", p.strip().lower()) for p in place.split(",")]
    if len(parts) == 1:
        return parts[0] if parts[0] in REGION else None
    for part in reversed(parts[1:]):                  # container only, never the leaf
        if part in REGION:
            return part
    return None


def resolve_one(p, nev, overrides, rejected):
    """Full pipeline for one place string. Mirrors ground_places.main's do_place,
    including the unverified-walk-up and is_place gates."""
    name = p["name"]
    key = name.strip()

    if key in rejected:
        return "miss", {"place_id": p["id"], "place": name, "events": nev,
                        "container": "—", "method": "rejected",
                        "rule": "human-rejected"}

    ov = overrides.get(key)
    if ov:
        rows = g.sparql(f"SELECT ?c WHERE {{ wd:{ov['qid']} wdt:P625 ?c . }} LIMIT 1")
        m = re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", rows[0]["c"] if rows else "")
        return "auto", {"place_id": p["id"], "place": name, "events": nev,
                        "qid": ov["qid"], "label": ov["label"],
                        "desc": ov.get("note", "")[:80],
                        "lat": m.group(2) if m else "", "lon": m.group(1) if m else "",
                        "container": "—", "method": "human",
                        "rule": "override" + ("+PROVISIONAL" if ov.get("uncertain") else "")}

    raw = name
    if "," not in raw and ". " in raw:                # "White Rock. BC"
        head, _, tail = raw.rpartition(". ")
        t = tail.strip().lower()
        if t in g.ABBREV or t in g.SEEDS:
            raw = f"{head}, {tail}"
    parts = [x.strip(" '\"") for x in raw.split(",") if x.strip(" '\"")]
    if not parts:
        return "miss", {"place_id": p["id"], "place": name, "events": nev,
                        "container": "", "method": "", "rule": ""}
    leaf, chain = parts[0], parts[1:]

    cands, method, container = [], "", ""
    demoted = stripped = unverified = False
    cq = None

    if not chain:                                     # the string IS an admin unit
        cq, clabel, cdesc = g.resolve_container([leaf])
        if cq:
            cands = [{"qid": cq, "label": clabel, "desc": cdesc, "coord": ""}]
            method, container = "self", "—"

    for depth in range(len(chain)):
        if cands:
            break
        cq, clabel, cdesc = g.resolve_container(chain[depth:])
        if not cq:
            continue
        cands, stripped = g.lookup(cq, leaf, cdesc)
        container = clabel or ""
        if cands:
            if depth > 0:
                good = [c for c in cands if g.corroborated(c, chain[:depth])]
                if good:
                    cands = good
                else:
                    unverified = True
            cands, demoted = g.demote_statistical(cands)
            method = "containment" if depth == 0 else f"containment(+{depth} up)"
            break

    if not cands:
        vs = g.mcp_search(f"{name} (historical place, settlement)")
        cands = [c for c in vs
                 if c["label"].strip().lower() == leaf.strip().lower()
                 and not g.JUNK.search(c["desc"])
                 and g.keepable(c)
                 and g.corroborated(c, chain)]
        if cands:
            real = g.is_place([c["qid"] for c in cands])
            cands = [c for c in cands if c["qid"] in real]
        method = "vector"

    # the gate: it must exist on a map (kills trains, surnames, noblewomen)
    if cands:
        need = [c["qid"] for c in cands if not (c.get("coord") or "")]
        if need:
            real = g.is_place(need)
            cands = [c for c in cands if (c.get("coord") or "") or c["qid"] in real]

    pref = []
    if len(cands) > 1:
        cands, pref = g.apply_preferences(cands, leaf, cq, name)

    rules = [r for r, on in (("cdp-demoted", demoted), ("name-stripped", stripped),
                             ("UNVERIFIED", unverified)) if on] + pref
    row = {"place_id": p["id"], "place": name, "events": nev,
           "container": container, "method": method, "rule": "+".join(rules)}

    if unverified and cands:                          # widened + uncorroborated
        row["n"] = len(cands)
        row["candidates"] = " | ".join(
            f"{c['qid']}={c['label']} ({c['desc'][:58]})" for c in cands[:8])
        return "review", row

    if len(cands) == 1:
        c = cands[0]
        coord = c.get("coord") or ""
        if not coord:
            rows = g.sparql(f"SELECT ?c WHERE {{ wd:{c['qid']} wdt:P625 ?c . }} LIMIT 1")
            coord = rows[0]["c"] if rows else ""
        m = re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", coord)
        row.update({"qid": c["qid"], "label": c["label"], "desc": c["desc"],
                    "lat": m.group(2) if m else "", "lon": m.group(1) if m else ""})
        return "auto", row
    if cands:
        row["n"] = len(cands)
        row["candidates"] = " | ".join(
            f"{c['qid']}={c['label']} ({c['desc'][:58]})" for c in cands[:8])
        return "review", row
    return "miss", row


def verify_autos(autos):
    """New auto-accepts must prove their P131 chain reaches the claimed region.
    Human overrides are exempt (already verified when recorded)."""
    check = [a for a in autos if a["method"] != "human" and stated_region(a["place"])]
    byregion = collections.defaultdict(list)
    for a in check:
        byregion[stated_region(a["place"])].append(a)
    refuted_ids = set()
    for reg, rows in byregion.items():
        rq = REGION[reg]
        qids = sorted({r["qid"] for r in rows})
        values = " ".join(f"wd:{q}" for q in qids)
        got = g.sparql(f"""SELECT DISTINCT ?item WHERE {{
            VALUES ?item {{ {values} }} ?item wdt:P131+ wd:{rq} . }}""")
        inside = {r["item"].rsplit("/", 1)[-1] for r in got} | {rq}
        for r in rows:
            if r["qid"] not in inside:
                refuted_ids.add(r["place_id"])
    ok, demoted = [], []
    for a in autos:
        if a["place_id"] in refuted_ids:
            a["n"] = 1
            a["candidates"] = (f"{a['qid']}={a['label']} ({a.get('desc','')[:50]}) "
                               f"-- REFUTED: P131 chain does not reach "
                               f"{stated_region(a['place'])}")
            demoted.append(a)
        else:
            ok.append(a)
    return ok, demoted


def main():
    verified = list(csv.DictReader(open(VERIFIED, encoding="utf-8")))
    done_ids = {r["place_id"] for r in verified}

    places = list(csv.DictReader(open("out/csv/place.csv", encoding="utf-8")))
    ev = collections.Counter()
    for r in csv.DictReader(open("out/csv/occurred_at.csv", encoding="utf-8")):
        ev[r["to"]] += 1

    targets = sorted((p for p in places if p["id"] not in done_ids),
                     key=lambda p: -ev[p["id"]])
    tev = sum(ev[p["id"]] for p in targets)
    print(f"tail: {len(targets)} place strings, {tev} events "
          f"(verified set holds {len(verified)})", flush=True)

    overrides, rejected = {}, set()
    if os.path.exists("out/place_overrides.csv"):
        for o in csv.DictReader(open("out/place_overrides.csv", encoding="utf-8")):
            overrides[o["place"].strip()] = o
    if os.path.exists("out/place_rejected.csv"):
        for r in csv.DictReader(open("out/place_rejected.csv", encoding="utf-8")):
            rejected.add(r["place"].strip())
    g.load_established()
    print(f"overrides={len(overrides)} rejected={len(rejected)} "
          f"established-anchors={len(g.ESTABLISHED)}\n", flush=True)

    buckets = {"auto": [], "review": [], "miss": []}

    def safe(p):
        try:
            return resolve_one(p, ev[p["id"]], overrides, rejected)
        except g.QueryFailed as e:
            return "miss", {"place_id": p["id"], "place": p["name"],
                            "events": ev[p["id"]], "container": "",
                            "method": "", "rule": f"QUERY FAILED: {e}"}

    with cf.ThreadPoolExecutor(max_workers=g.WORKERS) as pool:
        futs = [pool.submit(safe, p) for p in targets]
        for n, f in enumerate(cf.as_completed(futs), 1):
            kind, row = f.result()
            buckets[kind].append(row)
            if n % 100 == 0:
                g.save_cache()
                print(f"  {n}/{len(targets)}  auto={len(buckets['auto'])} "
                      f"review={len(buckets['review'])} miss={len(buckets['miss'])}",
                      flush=True)
    g.save_cache()

    autos, demoted = verify_autos(buckets["auto"])
    buckets["review"] += demoted

    # merge: settled rows untouched, new autos appended
    merged = verified + [{c: a.get(c, "") for c in COLS} for a in autos]
    merged.sort(key=lambda r: -int(r["events"]))
    with open(VERIFIED, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(merged)

    with open("out/place_review.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "n",
                                           "candidates", "container", "method",
                                           "rule"], extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(buckets["review"], key=lambda r: -r["events"]))
    with open("out/place_unmatched.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events",
                                           "container", "method", "rule"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(buckets["miss"], key=lambda r: -r["events"]))

    aev = sum(a["events"] for a in autos)
    rulestats = collections.Counter()
    for a in autos:
        for r in (a.get("rule") or "").split("+"):
            if r:
                rulestats[r] += 1
    print(f"\n{'='*62}")
    print(f"  newly grounded   {len(autos):4d} strings  ({aev} events)")
    print(f"  P131-refuted     {len(demoted):4d}  -> demoted to review")
    print(f"  still in review  {len(buckets['review']):4d}  "
          f"({sum(r['events'] for r in buckets['review'])} events)")
    print(f"  still unmatched  {len(buckets['miss']):4d}  "
          f"({sum(r['events'] for r in buckets['miss'])} events)")
    print(f"  verified set     {len(verified)} -> {len(merged)} strings")
    if rulestats:
        print("  rule usage (auditable):")
        for k, v in rulestats.most_common():
            print(f"     {v:4d}  {k}")
    print("\n  top newly grounded:")
    for a in sorted(autos, key=lambda a: -a["events"])[:12]:
        print(f"   {a['events']:>3}ev  {a['place'][:44]:44s} -> {a['qid']} "
              f"{a['label'][:22]}" + (f"  [{a['rule']}]" if a.get("rule") else ""))


if __name__ == "__main__":
    main()

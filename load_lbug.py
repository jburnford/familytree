"""Stage 2: load the CSVs from ged2csv.py into a LadybugDB graph.

Typed schema, bulk COPY, then sanity queries that prove the pedigree traverses.
Rebuilds from scratch each run -- the .ged remains the only source of truth.
"""

import json
import os
import shutil
import sys

import ladybug as lb

CSV = os.path.abspath("out/csv")
DB = os.path.abspath("out/familytree.lbug")
CTX = os.path.abspath("context/era_context.json")

SCHEMA = [
    # ---- nodes
    """CREATE NODE TABLE Person(
         id STRING PRIMARY KEY, name STRING, given STRING, surname STRING, sex STRING)""",
    """CREATE NODE TABLE Family(
         id STRING PRIMARY KEY, husband STRING, wife STRING, n_children INT64)""",
    # date_start/date_end are real DATEs; date_raw preserves what the record actually said,
    # and precision says how much to trust it (day/year/about/before/between/...).
    # evclass separates the CLAIMS: VITAL (born/married/died here) vs RESIDENCE
    # (census) vs TRAVEL (a port on a passenger manifest -- Havana is where a 1912
    # voyage began, not where anyone lived).
    """CREATE NODE TABLE Event(
         id STRING PRIMARY KEY, type STRING, detail STRING, evclass STRING,
         date_raw STRING, date_start DATE, date_end DATE, precision STRING)""",
    # Place = the string as the GEDCOM wrote it. Kept verbatim, never merged, because
    # it is the provenance: it records what the record actually said.
    """CREATE NODE TABLE Place(
         id STRING PRIMARY KEY, name STRING, raw STRING, depth INT64, qid STRING)""",
    # WikidataPlace = the real-world place. Nine spellings of Rowley are ONE of these.
    # Aggregate here; keep Place for provenance.
    """CREATE NODE TABLE WikidataPlace(
         qid STRING PRIMARY KEY, label STRING, description STRING,
         lat DOUBLE, lon DOUBLE, n_variants INT64, verified BOOLEAN)""",
    """CREATE NODE TABLE Source(
         id STRING PRIMARY KEY, title STRING, author STRING, publication STRING, apid STRING)""",
    """CREATE NODE TABLE Repository(id STRING PRIMARY KEY, name STRING)""",
    """CREATE NODE TABLE Media(
         id STRING PRIMARY KEY, title STRING, format STRING, file STRING,
         width STRING, height STRING, created STRING)""",
    # ---- edges: GEDCOM-faithful layer
    "CREATE REL TABLE CHILD_IN(FROM Person TO Family)",
    "CREATE REL TABLE SPOUSE_IN(FROM Person TO Family)",
    "CREATE REL TABLE HAS_EVENT(FROM Person TO Event, FROM Family TO Event)",
    "CREATE REL TABLE OCCURRED_AT(FROM Event TO Place)",
    """CREATE REL TABLE CITES(FROM Person TO Source, FROM Event TO Source,
         FROM Family TO Source, page STRING, apid STRING, url STRING)""",
    "CREATE REL TABLE HAS_MEDIA(FROM Person TO Media)",
    "CREATE REL TABLE ARCHIVED_IN(FROM Source TO Repository)",
    # the crosswalk: many raw strings -> one real place
    "CREATE REL TABLE SAME_AS(FROM Place TO WikidataPlace)",
    # ---- edges: derived convenience layer (makes variable-length pedigree queries possible)
    "CREATE REL TABLE PARENT_OF(FROM Person TO Person)",
    "CREATE REL TABLE SPOUSE_OF(FROM Person TO Person)",
    # EraContext = historical context keyed to real places + a period. Source of
    # truth is context/era_context.json (survives rebuilds like the decision CSVs).
    """CREATE NODE TABLE EraContext(
         key STRING PRIMARY KEY, kind STRING, period STRING, people STRING,
         headline STRING, analysis STRING, status STRING, sources STRING)""",
    "CREATE REL TABLE CONTEXT_FOR(FROM EraContext TO WikidataPlace)",
]

# (table, csv, from_label, to_label) -- labels only needed for polymorphic tables
COPIES = [
    ("Person", "person", None, None),
    ("Family", "family", None, None),
    ("Event", "event", None, None),
    ("Place", "place", None, None),
    ("WikidataPlace", "wikidata_place", None, None),
    ("Source", "source", None, None),
    ("Repository", "repository", None, None),
    ("Media", "media", None, None),
    ("CHILD_IN", "child_in", None, None),
    ("SPOUSE_IN", "spouse_in", None, None),
    ("HAS_EVENT", "has_event_person", "Person", "Event"),
    ("HAS_EVENT", "has_event_family", "Family", "Event"),
    ("OCCURRED_AT", "occurred_at", None, None),
    ("CITES", "cites_person", "Person", "Source"),
    ("CITES", "cites_event", "Event", "Source"),
    ("CITES", "cites_family", "Family", "Source"),
    ("HAS_MEDIA", "has_media", None, None),
    ("ARCHIVED_IN", "archived_in", None, None),
    ("SAME_AS", "same_as", None, None),
    ("PARENT_OF", "parent_of", None, None),
    ("SPOUSE_OF", "spouse_of", None, None),
]


def rows_in(path):
    with open(path, encoding="utf-8") as fh:
        return max(sum(1 for _ in fh) - 1, 0)


def main():
    if os.path.isdir(DB):
        shutil.rmtree(DB)
    elif os.path.exists(DB):
        os.remove(DB)

    conn = lb.Connection(lb.Database(DB))

    print("schema:")
    for stmt in SCHEMA:
        conn.execute(stmt)
    print(f"  {len(SCHEMA)} tables created")

    print("\nload:")
    for table, name, frm, to in COPIES:
        path = f"{CSV}/{name}.csv"
        n = rows_in(path)
        if n == 0:
            print(f"  {name:18s} skipped (empty)")
            continue
        opts = "header=true"
        if frm:
            opts += f", from='{frm}', to='{to}'"
        conn.execute(f'COPY {table} FROM "{path}" ({opts})')
        print(f"  {name:18s} -> {table:12s} {n:6d}")

    # era-context layer: JSON rows -> EraContext nodes, linked to the real places
    ctx = json.load(open(CTX, encoding="utf-8")) if os.path.exists(CTX) else []
    have = {row[0] for row in conn.execute("MATCH (w:WikidataPlace) RETURN w.qid")}
    n_link = n_dangling = 0
    for c in ctx:
        conn.execute(
            "CREATE (:EraContext {key: $key, kind: $kind, period: $period, "
            "people: $people, headline: $headline, analysis: $analysis, "
            "status: $status, sources: $sources})",
            {"key": c["key"], "kind": c.get("kind", ""), "period": c.get("period", ""),
             "people": c.get("people", ""), "headline": c.get("headline", ""),
             "analysis": c.get("analysis", ""), "status": c.get("status", ""),
             "sources": " | ".join(c.get("sources", []))})
        for q in c.get("qids", []):
            if q not in have:
                n_dangling += 1
                continue
            conn.execute(
                "MATCH (e:EraContext {key: $key}), (w:WikidataPlace {qid: $q}) "
                "CREATE (e)-[:CONTEXT_FOR]->(w)", {"key": c["key"], "q": q})
            n_link += 1
    print(f"  era_context.json   -> EraContext    {len(ctx):6d}  "
          f"({n_link} CONTEXT_FOR links, {n_dangling} qids not in graph)")

    print("\nverify:")
    checks = [
        ("people", "MATCH (p:Person) RETURN count(p)"),
        ("events", "MATCH (e:Event) RETURN count(e)"),
        ("places", "MATCH (p:Place) RETURN count(p)"),
        ("sources", "MATCH (s:Source) RETURN count(s)"),
        ("PARENT_OF edges", "MATCH ()-[r:PARENT_OF]->() RETURN count(r)"),
        ("CITES edges", "MATCH ()-[r:CITES]->() RETURN count(r)"),
        ("events w/ real date", "MATCH (e:Event) WHERE e.date_start IS NOT NULL RETURN count(e)"),
    ]
    for label, q in checks:
        print(f"  {label:22s} {conn.execute(q).get_next()[0]}")

    print("\n--- deepest pedigree from Rodney William Clifford (b.1951) ---")
    q = """
    MATCH path = (p:Person {id:'I_719320990'})<-[:PARENT_OF*1..15]-(anc:Person)
    OPTIONAL MATCH (anc)-[:HAS_EVENT]->(b:Event {type:'BIRT'})
    RETURN length(path) AS gens, anc.name, b.date_raw
    ORDER BY gens DESC, anc.name LIMIT 12
    """
    for gens, name, born in conn.execute(q):
        print(f"  gen {gens:2d}  {name:<34s} b. {born or '?'}")

    print("\n--- best-sourced people (citation count) ---")
    q = """
    MATCH (p:Person)-[c:CITES]->(s:Source)
    RETURN p.name, count(c) AS n ORDER BY n DESC LIMIT 5
    """
    for name, n in conn.execute(q):
        print(f"  {n:3d}  {name}")

    print("\n--- top places by event count, DEDUPED via Wikidata QID ---")
    q = """
    MATCH (e:Event)-[:OCCURRED_AT]->(:Place)-[:SAME_AS]->(w:WikidataPlace)
    RETURN w.qid, w.label, w.n_variants, count(e) AS n
    ORDER BY n DESC LIMIT 8
    """
    for qid, label, nv, n in conn.execute(q):
        print(f"  {n:4d} events  {qid:11s} {label:22s} ({nv} spelling{'s' if nv > 1 else ''})")

    print("\n--- the same, BEFORE dedup (raw strings) ---")
    q = """
    MATCH (e:Event)-[:OCCURRED_AT]->(pl:Place)
    RETURN pl.name, count(e) AS n ORDER BY n DESC LIMIT 4
    """
    for name, n in conn.execute(q):
        print(f"  {n:4d} events  {name}")

    print("\n--- every spelling of Rowley, and its true total ---")
    q = """
    MATCH (e:Event)-[:OCCURRED_AT]->(pl:Place)-[:SAME_AS]->(w:WikidataPlace {qid:'Q2302509'})
    RETURN pl.name, count(e) AS n ORDER BY n DESC
    """
    tot = 0
    for name, n in conn.execute(q):
        tot += n
        print(f"  {n:4d}  {name}")
    print(f"  {tot:4d}  = TOTAL for Rowley, Massachusetts")

    print(f"\ndatabase: {DB}")


if __name__ == "__main__":
    main()

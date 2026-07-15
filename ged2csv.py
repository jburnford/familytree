"""Parse an Ancestry GEDCOM 5.5.1 export into typed CSVs for LadybugDB.

Stage 1 of the pipeline. Reads the .ged, emits one CSV per node/rel table into
out/csv/. Places are kept verbatim (place_raw) with an empty qid column for a
later Wikidata grounding pass.
"""

import csv
import os
import re
import sys
from collections import defaultdict

GED = sys.argv[1] if len(sys.argv) > 1 else "extracted/Family tree.ged"
OUT = "out/csv"

# ---------------------------------------------------------------- structural

class Node:
    __slots__ = ("tag", "value", "xref", "children")

    def __init__(self, tag, value="", xref=None):
        self.tag = tag
        self.value = value
        self.xref = xref
        self.children = []

    def kids(self, tag):
        return [c for c in self.children if c.tag == tag]

    def first(self, tag):
        for c in self.children:
            if c.tag == tag:
                return c
        return None

    def val(self, tag, default=""):
        c = self.first(tag)
        return c.value if c else default


LINE_RE = re.compile(r"^(\d+)\s+(?:(@[^@]+@)\s+)?(\w+)(?:\s(.*))?$")


def parse(path):
    """GEDCOM lines -> forest of records. CONC appends, CONT adds a newline."""
    records = []
    stack = []
    with open(path, encoding="utf-8-sig") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.rstrip("\r\n")
            if not line.strip():
                continue
            m = LINE_RE.match(line)
            if not m:
                print(f"  ! unparsed line {lineno}: {line[:60]!r}")
                continue
            level, xref, tag, value = int(m.group(1)), m.group(2), m.group(3), m.group(4) or ""

            # Continuations mutate the parent's value rather than becoming nodes.
            if tag in ("CONC", "CONT"):
                if not stack:
                    continue
                parent = stack[min(level, len(stack)) - 1]
                parent.value += ("\n" + value) if tag == "CONT" else value
                continue

            node = Node(tag, value, xref)
            del stack[level:]
            if level == 0:
                records.append(node)
            else:
                stack[level - 1].children.append(node)
            stack.append(node)
    return records


# ---------------------------------------------------------------- dates

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}

APPROX = {"ABT": "about", "ABOUT": "about", "CIR": "about", "CIRCA": "about",
          "EST": "estimated", "CAL": "calculated"}


def _one(tok):
    """A single GEDCOM date -> (iso_start, iso_end, granularity) or None."""
    t = tok.replace("/", " ").strip().upper()
    t = re.sub(r"\s+", " ", t)
    m = re.match(r"^(\d{1,2}) ([A-Z]{3,}) (\d{3,4})$", t)
    if m and m.group(2)[:3] in MONTHS:
        d, mo, y = int(m.group(1)), MONTHS[m.group(2)[:3]], int(m.group(3))
        iso = f"{y:04d}-{mo:02d}-{d:02d}"
        return iso, iso, "day"
    m = re.match(r"^([A-Z]{3,}) (\d{3,4})$", t)
    if m and m.group(1)[:3] in MONTHS:
        mo, y = MONTHS[m.group(1)[:3]], int(m.group(2))
        last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28,
                31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mo - 1]
        return f"{y:04d}-{mo:02d}-01", f"{y:04d}-{mo:02d}-{last:02d}", "month"
    m = re.match(r"^(\d{3,4})$", t)
    if m:
        y = int(m.group(1))
        return f"{y:04d}-01-01", f"{y:04d}-12-31", "year"
    m = re.search(r"\b(\d{4})\b", t)  # salvage a year from anything else
    if m:
        y = int(m.group(1))
        return f"{y:04d}-01-01", f"{y:04d}-12-31", "year"
    return None


def parse_date(raw):
    """-> (start, end, precision). Never silently upgrades a guess to a fact."""
    if not raw or not raw.strip():
        return "", "", ""
    t = re.sub(r"\s+", " ", raw.strip()).upper()

    m = re.match(r"^BET(?:WEEN)? (.+?) AND (.+)$", t)
    if m:
        a, b = _one(m.group(1)), _one(m.group(2))
        if a and b:
            return a[0], b[1], "between"
    m = re.match(r"^FROM (.+?) TO (.+)$", t)
    if m:
        a, b = _one(m.group(1)), _one(m.group(2))
        if a and b:
            return a[0], b[1], "range"
    m = re.match(r"^(BEF|BEFORE) (.+)$", t)
    if m:
        a = _one(m.group(2))
        if a:
            return "", a[1], "before"
    m = re.match(r"^(AFT|AFTER) (.+)$", t)
    if m:
        a = _one(m.group(2))
        if a:
            return a[0], "", "after"
    m = re.match(r"^(\w+)\.? (.+)$", t)
    if m and m.group(1) in APPROX:
        a = _one(m.group(2))
        if a:
            return a[0], a[1], APPROX[m.group(1)]
    a = _one(t)
    if a:
        return a[0], a[1], a[2]
    return "", "", "unparsed"


# ---------------------------------------------------------------- places

def norm_place(p):
    s = re.sub(r"\s+", " ", p.strip()).rstrip(" ,.")
    s = re.sub(r",\s*,", ",", s)
    parts = [x.strip() for x in s.split(",") if x.strip()]
    if parts and parts[-1].upper() in ("USA", "U.S.A.", "US", "UNITED STATES OF AMERICA"):
        parts[-1] = "United States"
    return ", ".join(parts)


# ---------------------------------------------------------------- extract

def xid(ref):
    return ref.strip("@") if ref else ""


EVENT_TAGS = {"BIRT", "DEAT", "BURI", "RESI", "MARR", "BAPM", "CHR", "CHRA", "NATU",
              "EVEN", "PROB", "WILL", "DIV", "ENGA", "IMMI", "EMIG", "CENS", "OCCU",
              "GRAD", "RETI", "_MILT", "CREM", "ADOP", "CONF"}

# A place someone LIVED is a different claim from a port they sailed through.
# Ancestry attaches passenger manifests as generic EVEN records tagged Arrival/Departure:
#   1 EVEN / 2 TYPE Departure / 2 PLAC Havana, Cuba
# Havana is not where this family lived -- it is where a 1912 voyage to Key West began.
# Conflating the two puts Cuba on a map of "where the family lived".
TRAVEL_TAGS = {"IMMI", "EMIG"}
TRAVEL_DETAIL = {"arrival", "departure", "port of departure", "port of arrival"}

# VITAL: the events that actually anchor a person to a place -- you are born, married,
#        and buried where you ARE. These are the load-bearing ones for a "where the
#        family was" map.
VITAL = {"BIRT", "CHR", "CHRA", "BAPM", "MARR", "DEAT", "BURI", "CREM"}
# RESIDENCE: mostly census returns. Real, but a different claim -- and noisy, since one
#        census generates a residence row for every household member.
RESIDENCE = {"RESI", "CENS"}
# LIFE_OTHER: occupation, probate, military, naturalisation. Weak locational evidence.
LIFE_OTHER = {"OCCU", "PROB", "WILL", "CONF", "GRAD", "RETI", "_MILT", "NATU",
              "ADOP", "DIV", "ENGA"}


def event_class(tag, detail):
    d = (detail or "").strip().lower()
    if tag in TRAVEL_TAGS or d in TRAVEL_DETAIL:
        return "TRAVEL"     # a port passed through, NOT a place lived in
    if tag in VITAL:
        return "VITAL"
    if tag in RESIDENCE:
        return "RESIDENCE"
    if tag in LIFE_OTHER:
        return "LIFE_OTHER"
    return "OTHER"          # EVEN with TYPE Vital / Web Address / Year / Civil


def main():
    print(f"Parsing {GED} ...")
    records = parse(GED)
    by_type = defaultdict(list)
    for r in records:
        by_type[r.tag].append(r)
    print("  records:", {k: len(v) for k, v in sorted(by_type.items())})

    places = {}       # normalized -> (id, raw_first_seen)
    place_rows = []

    def place_id(raw):
        n = norm_place(raw)
        if not n:
            return ""
        if n not in places:
            pid = f"P{len(places) + 1:05d}"
            places[n] = pid
            place_rows.append({"id": pid, "name": n, "raw": raw.strip(),
                               "depth": n.count(",") + 1, "qid": ""})
        return places[n]

    persons, familys, events, sources, medias, repos = [], [], [], [], [], []
    has_event, occurred_at, cites = [], [], []
    child_in, spouse_in, parent_of, spouse_of, has_media, archived_in = [], [], [], [], [], []
    ev_n = 0

    def citations(parent, from_id, from_label):
        """SOUR sub-structures hanging off any record or event."""
        for s in parent.kids("SOUR"):
            if not s.value.startswith("@"):
                continue  # inline source text, no xref
            url = ""
            data = s.first("DATA")
            if data:
                url = data.val("WWW")
            page = s.val("PAGE")
            if not url:
                m = re.search(r"URL:\s*(\S+)", page)
                if m:
                    url = m.group(1)
            cites.append({"from": from_id, "to": xid(s.value), "from_label": from_label,
                          "page": page.replace("\n", " ").strip(),
                          "apid": s.val("_APID"), "url": url})

    # ---- individuals
    for r in by_type["INDI"]:
        pid = xid(r.xref)
        nm = r.first("NAME")
        full = given = surn = ""
        if nm:
            full = nm.value.replace("/", " ").strip()
            full = re.sub(r"\s+", " ", full)
            given = nm.val("GIVN")
            surn = nm.val("SURN")
            if not surn:
                m = re.search(r"/(.*?)/", nm.value)
                if m:
                    surn = m.group(1).strip()
        persons.append({"id": pid, "name": full, "given": given, "surname": surn,
                        "sex": r.val("SEX")})
        citations(r, pid, "Person")
        for c in r.kids("FAMC"):
            child_in.append({"from": pid, "to": xid(c.value)})
        for c in r.kids("FAMS"):
            spouse_in.append({"from": pid, "to": xid(c.value)})
        for o in r.kids("OBJE"):
            if o.value.startswith("@"):
                has_media.append({"from": pid, "to": xid(o.value)})
        for e in r.children:
            if e.tag not in EVENT_TAGS:
                continue
            ev_n += 1
            eid = f"E{ev_n:06d}"
            draw = e.val("DATE")
            st, en, prec = parse_date(draw)
            detail = (e.val("TYPE") or e.value).strip()
            events.append({"id": eid, "type": e.tag, "detail": detail,
                           "evclass": event_class(e.tag, detail),
                           "date_raw": draw, "date_start": st, "date_end": en, "precision": prec})
            has_event.append({"from": pid, "to": eid, "from_label": "Person"})
            pl = e.val("PLAC")
            if pl.strip():
                occurred_at.append({"from": eid, "to": place_id(pl)})
            citations(e, eid, "Event")

    # ---- families
    for r in by_type["FAM"]:
        fid = xid(r.xref)
        husb = xid(r.val("HUSB"))
        wife = xid(r.val("WIFE"))
        kids = [xid(c.value) for c in r.kids("CHIL")]
        familys.append({"id": fid, "husband": husb, "wife": wife, "n_children": len(kids)})
        citations(r, fid, "Family")
        # derived edges: the whole point of using a graph db
        for k in kids:
            for par in (husb, wife):
                if par and k:
                    parent_of.append({"from": par, "to": k})
        if husb and wife:
            spouse_of.append({"from": husb, "to": wife})
            spouse_of.append({"from": wife, "to": husb})
        for e in r.children:
            if e.tag not in EVENT_TAGS:
                continue
            ev_n += 1
            eid = f"E{ev_n:06d}"
            draw = e.val("DATE")
            st, en, prec = parse_date(draw)
            detail = (e.val("TYPE") or e.value).strip()
            events.append({"id": eid, "type": e.tag, "detail": detail,
                           "evclass": event_class(e.tag, detail),
                           "date_raw": draw, "date_start": st, "date_end": en, "precision": prec})
            has_event.append({"from": fid, "to": eid, "from_label": "Family"})
            pl = e.val("PLAC")
            if pl.strip():
                occurred_at.append({"from": eid, "to": place_id(pl)})
            citations(e, eid, "Event")

    # ---- sources / repos / media
    for r in by_type["SOUR"]:
        sid = xid(r.xref)
        sources.append({"id": sid, "title": r.val("TITL").replace("\n", " ").strip(),
                        "author": r.val("AUTH").replace("\n", " ").strip(),
                        "publication": r.val("PUBL").replace("\n", " ").strip(),
                        "apid": r.val("_APID")})
        for rp in r.kids("REPO"):
            if rp.value.startswith("@"):
                archived_in.append({"from": sid, "to": xid(rp.value)})

    for r in by_type["REPO"]:
        repos.append({"id": xid(r.xref), "name": r.val("NAME")})

    for r in by_type["OBJE"]:
        f = r.first("FILE")
        form = f.first("FORM") if f else None
        medias.append({
            "id": xid(r.xref),
            "title": (f.val("TITL") if f else "") or "",
            "format": (form.value if form else ""),
            "file": (f.value if f else ""),          # empty in this export
            "width": (form.val("_WDTH") if form else "") or "",
            "height": (form.val("_HGHT") if form else "") or "",
            "created": r.val("_CREA"),
        })

    # dedupe derived + citation edges (GEDCOM repeats citations at record & event level)
    def dedupe(rows, keys):
        seen, out = set(), []
        for r in rows:
            k = tuple(r[x] for x in keys)
            if k in seen:
                continue
            seen.add(k)
            out.append(r)
        return out

    parent_of = dedupe(parent_of, ["from", "to"])
    spouse_of = dedupe(spouse_of, ["from", "to"])
    has_media = dedupe(has_media, ["from", "to"])
    cites_before = len(cites)
    cites = dedupe(cites, ["from", "to", "page", "apid"])

    # referential integrity: drop edges pointing at ids we never created
    pids = {p["id"] for p in persons}
    fids = {f["id"] for f in familys}
    sids = {s["id"] for s in sources}
    mids = {m["id"] for m in medias}
    rids = {r["id"] for r in repos}
    eids = {e["id"] for e in events}
    dropped = defaultdict(int)

    def keep(rows, okfrom, okto, label):
        out = []
        for r in rows:
            if r["from"] in okfrom and r["to"] in okto:
                out.append(r)
            else:
                dropped[label] += 1
        return out

    child_in = keep(child_in, pids, fids, "CHILD_IN")
    spouse_in = keep(spouse_in, pids, fids, "SPOUSE_IN")
    parent_of = keep(parent_of, pids, pids, "PARENT_OF")
    spouse_of = keep(spouse_of, pids, pids, "SPOUSE_OF")
    has_media = keep(has_media, pids, mids, "HAS_MEDIA")
    archived_in = keep(archived_in, sids, rids, "ARCHIVED_IN")
    occurred_at = keep(occurred_at, eids, set(places.values()), "OCCURRED_AT")
    cites_p = keep([c for c in cites if c["from_label"] == "Person"], pids, sids, "CITES(P)")
    cites_e = keep([c for c in cites if c["from_label"] == "Event"], eids, sids, "CITES(E)")
    cites_f = keep([c for c in cites if c["from_label"] == "Family"], fids, sids, "CITES(F)")
    he_p = keep([h for h in has_event if h["from_label"] == "Person"], pids, eids, "HAS_EVENT(P)")
    he_f = keep([h for h in has_event if h["from_label"] == "Family"], fids, eids, "HAS_EVENT(F)")

    os.makedirs(OUT, exist_ok=True)

    def write(name, rows, cols):
        path = f"{OUT}/{name}.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"  {name:16s} {len(rows):6d}")
        return len(rows)

    print("\nCSVs:")
    write("person", persons, ["id", "name", "given", "surname", "sex"])
    write("family", familys, ["id", "husband", "wife", "n_children"])
    write("event", events, ["id", "type", "detail", "evclass", "date_raw", "date_start", "date_end", "precision"])
    write("place", place_rows, ["id", "name", "raw", "depth", "qid"])
    write("source", sources, ["id", "title", "author", "publication", "apid"])
    write("repository", repos, ["id", "name"])
    write("media", medias, ["id", "title", "format", "file", "width", "height", "created"])
    write("child_in", child_in, ["from", "to"])
    write("spouse_in", spouse_in, ["from", "to"])
    write("parent_of", parent_of, ["from", "to"])
    write("spouse_of", spouse_of, ["from", "to"])
    write("has_event_person", he_p, ["from", "to"])
    write("has_event_family", he_f, ["from", "to"])
    write("occurred_at", occurred_at, ["from", "to"])
    write("cites_person", cites_p, ["from", "to", "page", "apid", "url"])
    write("cites_event", cites_e, ["from", "to", "page", "apid", "url"])
    write("cites_family", cites_f, ["from", "to", "page", "apid", "url"])
    write("has_media", has_media, ["from", "to"])
    write("archived_in", archived_in, ["from", "to"])

    print(f"\n  citation dedupe: {cites_before} -> {len(cites)}")
    if dropped:
        print("  dangling edges dropped:", dict(dropped))

    # date quality
    pq = defaultdict(int)
    for e in events:
        pq[e["precision"] or "(no date)"] += 1
    print("  date precision:", dict(sorted(pq.items(), key=lambda x: -x[1])))
    bad = [e for e in events if e["precision"] == "unparsed"]
    if bad:
        print("  unparsed dates:", [e["date_raw"] for e in bad][:10])


if __name__ == "__main__":
    main()

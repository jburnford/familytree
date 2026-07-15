"""Ground Place nodes to Wikidata QIDs by recursive containment. QLever-backed.

WHY CONTAINMENT, NOT SIMILARITY
  Place strings already encode their hierarchy: "Rowley, Essex, Massachusetts, United States".
  So resolve right-to-left and ask "what is INSIDE this container and named <leaf>?"
  Pure vector/string search mis-ranks badly here -- it returns Essex for Rowley,
  Kingdom of Scotland for Scotland, the University of New Brunswick for the province.

WHY BULK
  One query per place = 1206 round-trips. Instead we fetch EVERY descendant of a
  container in one query (all 1973 things inside Essex County: ~3s on QLever) and
  match leaves locally. ~50-100 queries total instead of 1206.

  Exception: country-level containers (England, Scotland, ...) are too big to bulk,
  so those fall back to a targeted per-leaf query -- still ~3s each on QLever.

Auto-accept ONLY on a unique candidate. Everything else -> review queue. Never guess.
"""

import csv
import collections
import concurrent.futures as cf
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request

QLEVER = "https://qlever.cs.uni-freiburg.de/api/wikidata"
MCP = "https://wd-mcp.wmcloud.org/tool/search_items"
UA = "familytree-grounding/1.0 (genealogy KG; cljim22@gmail.com)"
CACHE_PATH = "out/grounding_cache.json"

PREFIX = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX schema: <http://schema.org/>
"""

# Verified via MCP search + get_statements. Nothing here is from memory.
# (Q145 confirmed in MCP search output: "United Kingdom — island country in
# north-west Europe".)
SEEDS = {"united states": "Q30", "usa": "Q30", "canada": "Q16",
         "england": "Q21", "scotland": "Q22", "united kingdom": "Q145"}
COUNTRY_QIDS = set(SEEDS.values())          # too big to bulk-fetch

# Containers Wikidata models awkwardly, where the automatic pick is wrong.
# "London" resolves to Q23939248 -- "region of England containing the City of London
# and the rest of Greater London" -- which is a statistical region, not the city, and
# contains almost nothing. Every London place (Battersea, Fulham) was being resolved
# inside it. The city is Q84: a city since the 1st century, which is what a 1682 death
# in "London" actually means.
# NOTE the split. "London" as a PLACE is Q84, the city (see place_overrides.csv).
# But "London" as a CONTAINER must be Greater London (Q23306): Battersea and Fulham
# hang off the administrative county, not off the historic City. Pointing the container
# at Q84 finds Fulham nowhere at all. Same word, two different entities, two jobs.
CONTAINER_OVERRIDE = {
    ("london", "england"): "Q23306",
    ("london",): "Q23306",
    ("london", "london", "england"): "Q23306",
    ("london", "united kingdom"): "Q23306",
}

ABBREV = {"bc": "British Columbia", "b.c.": "British Columbia",
          "nb": "New Brunswick", "n.b.": "New Brunswick", "ns": "Nova Scotia",
          "n.s.": "Nova Scotia", "pei": "Prince Edward Island", "va": "Virginia",
          "ma": "Massachusetts", "ny": "New York", "mass": "Massachusetts",
          "qc": "Quebec", "ont": "Ontario",
          "sk": "Saskatchewan", "sask": "Saskatchewan", "man": "Manitoba",
          "alta": "Alberta", "que": "Quebec", "nfld": "Newfoundland",
          "pa": "Pennsylvania", "conn": "Connecticut", "ct": "Connecticut",
          "vt": "Vermont", "nh": "New Hampshire", "me": "Maine",
          "ri": "Rhode Island", "mn": "Minnesota", "minn": "Minnesota",
          "nd": "North Dakota", "ill": "Illinois", "cal": "California",
          "calif": "California", "wash": "Washington"}

JUNK = re.compile(r"wikimedia|category|template|disambiguation|list of|wikipedia", re.I)
CDP = re.compile(r"census-designated place|census designated place", re.I)
# Word boundaries are load-bearing: a bare `state` matches the "States" in
# "United States", which appears in EVERY American description -- so the
# prefer-the-admin-unit tiebreaker thought Barnstable-the-town was administrative
# and refused to choose between it and Barnstable County.
ADMINISH = re.compile(r"\bcount(y|ies)\b|\bprovince\b|\bstate\b|\bparish\b|\bregion\b|"
                      r"\bcouncil area\b|\bshire\b|\bconstituent country\b|"
                      r"\bterritory\b|\bdistrict\b", re.I)

# Things that share a placename but are NOT somewhere a person can be born, married,
# or buried. Wikidata files these under the same label: "Saint John" returns two federal
# electoral districts and a weather station; "Battersea" returns a parliamentary seat.
NOT_A_PLACE = re.compile(
    r"electoral district|constituency|riding\b|parliamentary|legislative|"
    r"weather|meteorolog|station for|school district|public schools|"
    r"metropolitan area|statistical area|census division|census tract|"
    r"federal district|provincial district|land district|"
    r"\bdiocese\b|\bdeanery\b|\bhundred\b|"
    r"railway|railroad|airport|hospital|university|college\b|"
    r"shipwreck|submerged|\breef\b|\bshoal\b|post office|"
    r"\bbuilding\b|\bchurch\b|\bcemetery\b|\bschool\b|\bhouse\b|"
    r"football|cricket|rugby|\bclub\b", re.I)


def admin_rank(desc):
    """A standalone root like "Ontario" matches BOTH the Canadian province and
    Ontario County, New York. A province outranks a county; take the higher."""
    head = re.split(r"\s+in\s+", desc or "", maxsplit=1)[0].lower()
    if re.search(r"\bprovince\b|\bstate\b|\bconstituent country\b|\bterritory\b", head):
        return 3
    if re.search(r"\bcount(y|ies)\b|\bshire\b|\bcouncil area\b", head):
        return 2
    if re.search(r"\bparish\b|\bregion\b|\bdistrict\b", head):
        return 1
    return 0


def is_adminish(desc):
    """Wikidata descriptions read TYPE in CONTAINER -- e.g. "village in County Durham".
    Only the TYPE half says what the thing IS. Matching the whole string means the
    parent's name leaks in: that "County" made a Durham village look administrative,
    which is exactly how the resolver lost track of Quebec."""
    return bool(ADMINISH.search(re.split(r"\s+in\s+", desc or "", maxsplit=1)[0]))

# Only bulk-index SMALL containers. Bulk-loading a whole state or country times out and
# then silently falls back to a country-wide search -- which is how "Rowley, Essex,
# Massachusetts" came back with candidates in Utah and Iowa.
BULKABLE = re.compile(r"\bcount(y|ies)\b|\bparish\b|\bdistrict\b|\bshire\b", re.I)

cache = json.load(open(CACHE_PATH)) if os.path.exists(CACHE_PATH) else {}
INDEX = {}                                   # container qid -> {name_lower: [cands]}
calls = collections.Counter()
LOCK = threading.Lock()                      # guards cache + INDEX
# 5 workers made QLever return 1062 HTTP 502s. Every failure yielded an empty result,
# so containment silently "found nothing" and the whole run degraded to garbage.
# Fewer workers + real backoff. A query must never fail quietly.
WORKERS = 2


def save_cache():
    """Snapshot under the lock: worker threads are writing to `cache` concurrently,
    and json.dump iterating a dict that's being mutated raises RuntimeError."""
    os.makedirs("out", exist_ok=True)
    with LOCK:
        snap = dict(cache)
    tmp = CACHE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(snap, fh)
    os.replace(tmp, CACHE_PATH)             # atomic: never leaves a torn cache file


class QueryFailed(Exception):
    """A query that ERRORED. Distinct from a query that legitimately returned nothing.

    Conflating the two is what destroyed the previous run: 1062 HTTP 502s each came
    back as [], containment concluded "no such place", and every one of them cascaded
    into a bogus vector-search fallback. A failure must never look like an answer.
    """


def sparql(q, retries=6, timeout=180):
    key = "q:" + q
    with LOCK:
        if key in cache:
            return cache[key]
    url = QLEVER + "?" + urllib.parse.urlencode({"query": PREFIX + q})
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA,
                              "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
            rows = [{k: v["value"] for k, v in b.items()}
                    for b in data["results"]["bindings"]]
            with LOCK:
                calls["sparql"] += 1
                cache[key] = rows            # only SUCCESSES are ever cached
            return rows
        except Exception as e:
            last = e
            with LOCK:
                calls["retry"] += 1
            time.sleep(min(2 ** attempt, 30) + 0.3 * attempt)
    with LOCK:
        calls["failed"] += 1
    raise QueryFailed(str(last)[:100])


def mcp_search(text):
    """Vector search -- the ONLY acceptable fallback. Never wbsearchentities.
    POST with the query as a URL param and an EMPTY body (a JSON body 422s)."""
    key = "mcp:" + text
    if key in cache:
        return cache[key]
    url = MCP + "?" + urllib.parse.urlencode({"query": text})
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, data=b"", headers={"User-Agent": UA},
                                         method="POST")
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read())
            calls["mcp"] += 1
            txt = data.get("result", "") if isinstance(data, dict) else str(data)
            out = []
            for line in txt.splitlines():
                m = re.match(r"(Q\d+):\s*(.*?)\s*—\s*(.*)", line)
                if m:
                    out.append({"qid": m.group(1), "label": m.group(2),
                                "desc": m.group(3), "coord": ""})
            cache[key] = out
            time.sleep(0.5)                  # server 429s well below the documented 5/s
            return out
        except urllib.error.HTTPError as e:
            if e.code == 429:                # backoff and retry, don't drop the place
                time.sleep(2 ** attempt)
                continue
            print(f"    ! mcp failed: {str(e)[:70]}", flush=True)
            return []
        except Exception as e:
            print(f"    ! mcp failed: {str(e)[:70]}", flush=True)
            return []
    return []


def qid_of(uri):
    return uri.rsplit("/", 1)[-1]


def keepable(c):
    blob = c["desc"] + " " + c["label"]
    return not JUNK.search(blob) and not NOT_A_PLACE.search(blob)


def is_place(qids):
    """Does this thing actually EXIST ON A MAP? Returns the subset that does.

    "Phila" was grounded to Q269964 -- Phila, daughter of Antipater, regent of Macedonia.
    A PERSON. Nothing in the pipeline ever asked whether a candidate was a place at all;
    it only asked whether the NAME matched. A description filter can never catch this,
    because "daughter of Antipater" contains no forbidden word.

    So ask Wikidata directly: does it have coordinates (P625), and is it NOT a human (Q5)?
    A person has no coordinates, because a person is not a location.
    """
    qids = [q for q in qids if q]
    if not qids:
        return set()
    values = " ".join(f"wd:{q}" for q in qids)
    rows = sparql(f"""
    SELECT DISTINCT ?item WHERE {{
      VALUES ?item {{ {values} }}
      ?item wdt:P625 ?coord .
      FILTER NOT EXISTS {{ ?item wdt:P31 wd:Q5 }}
    }}""")
    return {r["item"].rsplit("/", 1)[-1] for r in rows}


def clean(rows):
    """rows -> [{qid,label,desc,coord}] deduped, junk and non-places removed."""
    byq = {}
    for r in rows:
        q = qid_of(r["item"])
        d = byq.setdefault(q, {"qid": q, "label": "", "desc": "", "coord": ""})
        d["label"] = d["label"] or r.get("label", "") or r.get("name", "")
        d["desc"] = d["desc"] or r.get("desc", "")
        d["coord"] = d["coord"] or r.get("coord", "")
    return [v for v in byq.values() if keepable(v)]


def lookup_direct(cqid, name):
    """One hop: what is named `name` and sits DIRECTLY inside cqid?
    Used to resolve containers (Essex -> Essex County). Tiny and exact --
    bulk-loading a whole state to answer this is what broke the first run."""
    values = " ".join(f'"{v}"@en' for v in
                      {name, f"{name} County", f"{name} Parish", f"{name} District"})
    rows = sparql(f"""
    SELECT ?item ?label ?desc ?coord WHERE {{
      VALUES ?nm {{ {values} }}
      {{ ?item rdfs:label ?nm }} UNION {{ ?item skos:altLabel ?nm }}
      ?item wdt:P131 wd:{cqid} .
      OPTIONAL {{ ?item wdt:P625 ?coord }}
      OPTIONAL {{ ?item rdfs:label ?label . FILTER(lang(?label) = "en") }}
      OPTIONAL {{ ?item schema:description ?desc . FILTER(lang(?desc) = "en") }}
    }}""")
    return clean(rows)


def container_index(cqid):
    """EVERY descendant of cqid, keyed by lowercase label/alias. One query, cached."""
    with LOCK:
        if cqid in INDEX:
            return INDEX[cqid]
    rows = sparql(f"""
    SELECT ?item ?name ?desc ?coord WHERE {{
      ?item wdt:P131+ wd:{cqid} .
      {{ ?item rdfs:label ?name }} UNION {{ ?item skos:altLabel ?name }}
      FILTER(lang(?name) = "en")
      OPTIONAL {{ ?item wdt:P625 ?coord }}
      OPTIONAL {{ ?item schema:description ?desc . FILTER(lang(?desc) = "en") }}
    }}""")
    idx = collections.defaultdict(dict)
    for r in rows:
        q = qid_of(r["item"])
        nm = r["name"].strip().lower()
        d = idx[nm].setdefault(q, {"qid": q, "label": r["name"], "desc": "", "coord": ""})
        d["desc"] = d["desc"] or r.get("desc", "")
        d["coord"] = d["coord"] or r.get("coord", "")
    idx = {k: [v for v in vs.values() if keepable(v)] for k, vs in idx.items()}
    with LOCK:
        INDEX[cqid] = idx
    return idx


def saint_forms(n):
    """Wikidata labels these "Saint Andrews"; the GEDCOM says "St Andrews". That
    mismatch is what made the New Brunswick lookup come back empty -- which then
    triggered the walk-up that grounded it to a St Andrews in Nova Scotia."""
    out = {n}
    a = re.sub(r"^st\.?\s+", "Saint ", n, flags=re.I)
    b = re.sub(r"^ste\.?\s+", "Sainte ", n, flags=re.I)
    c = re.sub(r"^saint\s+", "St ", n, flags=re.I)
    d = re.sub(r"^saint\s+", "St. ", n, flags=re.I)
    out.update({a, b, c, d})
    return {x for x in out if x}


def name_variants(name):
    out = set()
    for n in saint_forms(name.strip()):
        out.update({n.lower(), f"{n} county".lower(), f"{n} parish".lower(),
                    f"{n} township".lower(), f"county of {n}".lower(),
                    f"city of {n}".lower(), f"town of {n}".lower()})
    return out


# Census/registry phrasing that isn't part of the actual placename:
#   "Saint John City"  -> Saint John        "Maitland Village" -> Maitland
# Tried ONLY as a fallback after the verbatim name finds nothing, so "Quebec City"
# still resolves to Quebec City and never collapses into the province of Quebec.
NOISE_SUFFIX = re.compile(r"\s+(city|town|village|municipality|borough|twp|township)$", re.I)
NOISE_PREFIX = re.compile(r"^(municipality|city|town|village|parish)\s+(of\s+)?", re.I)


def strip_noise(name):
    n = re.sub(r"\s*\(.*?\)\s*", " ", name)      # drop "(City/Cité)" style annotations
    # census subdivision phrasing: "Saint John City Queen's Ward" / "Philadelphia Ward 9"
    n = re.sub(r"\s+[\w'’]+\s+wards?\b.*$", "", n, flags=re.I)
    n = re.sub(r"\s+wards?\s*\d*\b.*$", "", n, flags=re.I)
    n = NOISE_PREFIX.sub("", n)
    n = NOISE_SUFFIX.sub("", n)
    n = re.sub(r"\s+", " ", n).strip(" ,.")
    return n


def lookup_transitive(cqid, name):
    """What is named `name` anywhere inside cqid (at any depth)? Targeted query."""
    values = " ".join(f'"{v}"@en' for v in
                      {name, f"{name} County", f"{name} Parish", f"{name} Township"})
    rows = sparql(f"""
    SELECT ?item ?label ?desc ?coord WHERE {{
      VALUES ?nm {{ {values} }}
      {{ ?item rdfs:label ?nm }} UNION {{ ?item skos:altLabel ?nm }}
      ?item wdt:P131+ wd:{cqid} .
      OPTIONAL {{ ?item wdt:P625 ?coord }}
      OPTIONAL {{ ?item rdfs:label ?label . FILTER(lang(?label) = "en") }}
      OPTIONAL {{ ?item schema:description ?desc . FILTER(lang(?desc) = "en") }}
    }}""")
    return clean(rows)


def _lookup_one(cqid, name, cdesc):
    if cqid not in COUNTRY_QIDS and BULKABLE.search(cdesc or ""):
        idx = container_index(cqid)
        out, seen = [], set()
        for v in name_variants(name):
            for c in idx.get(v, []):
                if c["qid"] not in seen:
                    seen.add(c["qid"])
                    out.append(c)
        return out
    return lookup_transitive(cqid, name)


def lookup(cqid, name, cdesc=""):
    """Leaf lookup. Verbatim name first; only if that finds nothing do we retry with
    census phrasing stripped ("Saint John City" -> "Saint John"). Order matters."""
    hits = _lookup_one(cqid, name, cdesc)
    if hits:
        return hits, False
    alt = strip_noise(name)
    if alt and alt.lower() != name.strip().lower():
        hits = _lookup_one(cqid, alt, cdesc)
        if hits:
            return hits, True
    return [], False


# Words that carry NO regional identity on their own. A bare "south" must never
# corroborate anything: "Lyden, SOUTH Holland, Netherlands" was matched to a settlement
# in "SOUTH Africa" purely because both strings contain the word "south".
STOP = {"the", "of", "and", "county", "city", "town", "village", "parish", "co",
        "canada", "usa", "united", "states", "america",
        "north", "south", "east", "west", "central", "upper", "lower",
        "great", "little", "old", "new", "saint", "st", "ste"}


HISTORIC_EQUIV = {
    "lancashire": ["merseyside", "greater manchester"],
    "lanarkshire": ["glasgow", "north lanarkshire", "south lanarkshire"],
    "wigtownshire": ["dumfries and galloway"],
    "middlesex": ["london"],
    "staffordshire": ["west midlands"],
}


def chain_tokens(chain):
    """Region names the place string asserts -- only DISTINCTIVE ones.

    A WHOLE part is always a token, however short: "Ayr" is 3 characters and is a real
    Scottish county town. Requiring 4+ chars meant "Dunbarton, Ayr" produced NO tokens
    at all, corroboration had nothing to test, and a Scottish birth was accepted as
    Dunbarton, NEW HAMPSHIRE.

    Individual words split out of a multi-word part still need 4+ chars and must not be
    directional -- otherwise bare "south" corroborates South Africa against South Holland.
    """
    toks = set()
    for part in chain:
        clean_part = re.sub(r"\s*\(.*?\)\s*", " ", part).strip().lower()
        clean_part = re.sub(r"\s+", " ", clean_part)
        if len(clean_part) >= 3 and clean_part not in STOP:
            toks.add(clean_part)                      # "ayr", "south holland"
        for w in re.split(r"[^\w'-]+", part.replace("(", " ").replace(")", " ")):
            w = w.strip().lower()
            if len(w) >= 4 and w not in STOP:
                toks.add(w)
    # Historic UK counties corroborate their modern successors -- but ONLY when the
    # chain is actually British, else "Middlesex, Massachusetts" would corroborate
    # a London candidate via the equivalence.
    blob = " ".join(chain).lower()
    if any(x in blob for x in ("england", "scotland", "wales", "united kingdom",
                               "britain", "uk")) or (
            len(chain) == 1 and chain[0].strip().lower() in HISTORIC_EQUIV):
        for t in list(toks):
            for eq in HISTORIC_EQUIV.get(t, []):
                toks.add(eq)
    return toks


def corroborated(cand, chain):
    """Does the candidate agree with the region the place string claims?

    Matches on WORD BOUNDARIES, not substrings: "ayr" must match Ayrshire but not
    Bayreuth. And if the chain asserts a region we cannot turn into any token, we
    return False -- unverifiable is not the same as verified, and treating it as a
    pass is what let New Hampshire stand in for Ayr.
    """
    toks = chain_tokens(chain)
    if not chain:
        return True                          # nothing asserted -> nothing to contradict
    if not toks:
        return False                         # asserted something we cannot check -> no
    # Prefix match anchored at a word start: "ayr" must match AYRshire (the county the
    # town of Ayr names) but NOT bAYReuth. A closed \b...\b would reject Ayrshire; a bare
    # substring would accept Bayreuth. The word-start anchor is the one that does both.
    blob = (cand.get("desc", "") + " " + cand.get("label", "")).lower()
    return any(re.search(r"\b" + re.escape(t), blob) for t in toks)


def demote_statistical(cands):
    """A census-designated place is a modern US statistical artifact -- it cannot be
    the birthplace of someone in 1650, and Wikidata carries BOTH a town and a CDP of
    the same name for most Massachusetts towns. Drop the CDP when a real one exists."""
    if len(cands) < 2:
        return cands, False
    real = [c for c in cands if not CDP.search(c["desc"])]
    if real and len(real) < len(cands):
        return real, True
    return cands, False


ESTABLISHED = {}


def load_established(path="out/place_qid_verified.csv"):
    """QIDs the family's records already resolve to, with event weight."""
    global ESTABLISHED
    ESTABLISHED = {}
    if os.path.exists(path):
        for r in csv.DictReader(open(path, encoding="utf-8")):
            if r.get("qid"):
                ESTABLISHED[r["qid"]] = (ESTABLISHED.get(r["qid"], 0)
                                         + int(r.get("events") or 0))


SETTLEMENTISH = re.compile(
    r"^(city|town|village|hamlet|suburb|community|human settlement|area|"
    r"neighbou?rhood|settlement|district of|unincorporated community|seacoast town|"
    r"market town|small market town|county seat|capital)", re.I)


def apply_preferences(cands, leaf, container_qid, place_string):
    """Deterministic tie-breaks for the four systematic collisions in this data.
    Each fires only when it actually narrows the field, and each is tagged in the
    output row so every rule-decided grounding can be audited.

    1. not-own-container      "Saint John, Saint John County": the leaf is never
                              the very container it sits inside.
    2. matches-established    if exactly one candidate is a QID this family's
                              records already use, prefer it -- otherwise Sheffield
                              forks into a parish (59 events) AND a settlement (0),
                              and the dedup we built gets quietly undone.
    3. prefer-current         drop "former metropolitan borough of X" when the
                              living entity of the same name exists.
    4. settlement-over-admin  "Kirkoswald" without the word Parish means the
                              village; records write "X Parish" when they mean
                              the parish.
    """
    rules = []
    if len(cands) > 1 and container_qid:
        kept = [c for c in cands if c["qid"] != container_qid]
        if kept and len(kept) < len(cands):
            cands = kept
            rules.append("not-own-container")
    if len(cands) > 1 and ESTABLISHED:
        known = [c for c in cands if ESTABLISHED.get(c["qid"], 0) > 0]
        if len(known) == 1:
            cands = known
            rules.append("matches-established-entity")
    if len(cands) > 1:
        current = [c for c in cands
                   if not re.search(r"\bformer\b", c.get("desc") or "", re.I)]
        if current and len(current) < len(cands):
            cands = current
            rules.append("prefer-current")
    if len(cands) > 1 and not re.search(
            r"\b(county|parish|district|township|ward)\b", leaf, re.I):
        def head(c):
            return re.split(r"\s+in\s+", c.get("desc") or "", maxsplit=1)[0]
        settle = [c for c in cands if SETTLEMENTISH.search(head(c))]
        admin = [c for c in cands if is_adminish(c.get("desc") or "")]
        if len(settle) == 1 and admin and len(settle) + len(admin) >= len(cands):
            cands = settle
            rules.append("settlement-over-admin")
    return cands, rules


def resolve_container(parts):
    """['Essex','Massachusetts','United States'] -> (qid, label, desc) of the most specific.

    Resolves right-to-left with a DIRECT one-hop query at each step, because the whole
    admin chain is direct P131: Rowley -> Essex County -> Massachusetts -> United States.
    """
    if not parts:
        return None, None, ""
    key = "cont2:" + "|".join(parts)
    with LOCK:
        if key in cache:
            v = cache[key]
            return (v["qid"], v["label"], v.get("desc", "")) if v else (None, None, "")

    head, rest = parts[0], parts[1:]
    head_n = re.sub(r"\s+", " ", head.strip().rstrip(".")).strip()
    head_n = ABBREV.get(head_n.lower(), head_n)
    head_n = re.sub(r"\s+Co\.?$", " County", head_n, flags=re.I)  # "Sunbury Co." etc.
    low = head_n.lower()

    ovkey = tuple(x.strip().lower() for x in parts)
    if ovkey in CONTAINER_OVERRIDE:
        qid = CONTAINER_OVERRIDE[ovkey]
        rows = sparql(f"""SELECT ?l ?d WHERE {{
            wd:{qid} rdfs:label ?l . FILTER(lang(?l)="en")
            OPTIONAL {{ wd:{qid} schema:description ?d . FILTER(lang(?d)="en") }} }} LIMIT 1""")
        lab = rows[0]["l"] if rows else head_n
        dsc = rows[0].get("d", "") if rows else ""
        result = {"qid": qid, "label": lab, "desc": dsc}
        with LOCK:
            cache[key] = result
        return qid, lab, dsc

    result = None
    if low in SEEDS:
        result = {"qid": SEEDS[low], "label": head_n, "desc": "country"}
    else:
        parent_qid, _, _ = resolve_container(rest) if rest else (None, None, "")
        pool = []
        if parent_qid:
            pool = lookup_direct(parent_qid, head_n)
            if not pool:
                # e.g. historic counties: Ayrshire is not a direct P131 child of Scotland
                pool = lookup_transitive(parent_qid, head_n)
            if not pool:
                alt = strip_noise(head_n)
                if alt and alt.lower() != head_n.lower():
                    pool = (lookup_direct(parent_qid, alt)
                            or lookup_transitive(parent_qid, alt))
        else:
            # standalone root ("Minnesota", "Lancashire"): try each seed country,
            # accept only if exactly ONE country yields exactly ONE match
            hits = []
            for cq in sorted(COUNTRY_QIDS):
                c = lookup_direct(cq, head_n) or lookup_transitive(cq, head_n)
                # A standalone root ("Quebec", "Lancashire") must BE an admin unit --
                # otherwise a shipwreck named Quebec competes with the province.
                admin = [x for x in c if is_adminish(x["desc"])]
                if len(admin) == 1:
                    hits.append(admin[0])
            uniq = list({h["qid"]: h for h in hits}.values())
            if len(uniq) > 1 and ESTABLISHED:
                # A bare name means the place this family already uses. Without this,
                # bare "Truro" went to a civil parish in CORNWALL because a parish
                # outranks a town -- while the family's Truro (Nova Scotia, 3 events)
                # was sitting right there in the candidate list.
                known = [h for h in uniq if ESTABLISHED.get(h["qid"], 0) > 0]
                if len(known) == 1:
                    uniq = known
            if len(uniq) > 1:                     # province beats county
                top = max(admin_rank(h["desc"]) for h in uniq)
                uniq = [h for h in uniq if admin_rank(h["desc"]) == top]
            pool = uniq if len(uniq) == 1 else []

        if len(pool) > 1:
            admin = [c for c in pool if is_adminish(c["desc"])]
            if admin:
                pool = admin
        if len(pool) == 1:
            result = {"qid": pool[0]["qid"], "label": pool[0]["label"],
                      "desc": pool[0]["desc"]}

    with LOCK:
        cache[key] = result
    return ((result["qid"], result["label"], result["desc"]) if result
            else (None, None, ""))


def write_outputs(auto, review, misses):
    # copy first: workers append to these lists while we sort/write
    auto, review, misses = list(auto), list(review), list(misses)
    os.makedirs("out", exist_ok=True)
    with open("out/place_qid.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "qid", "label",
                                           "desc", "lat", "lon", "container", "method",
                                           "rule"], extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(auto, key=lambda r: -r["events"]))
    with open("out/place_review.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "n",
                                           "candidates", "container", "method", "rule"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(review, key=lambda r: -r["events"]))
    with open("out/place_unmatched.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "container",
                                           "method"], extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(misses, key=lambda r: -r["events"]))


def main():
    places = list(csv.DictReader(open("out/csv/place.csv", encoding="utf-8")))
    ev = collections.Counter()
    for r in csv.DictReader(open("out/csv/occurred_at.csv", encoding="utf-8")):
        ev[r["to"]] += 1

    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(places)
    places = sorted(places, key=lambda p: -ev[p["id"]])[:limit]

    # Pre-resolve every distinct container ONCE, and bulk-load its index.
    chains = collections.Counter()
    for p in places:
        parts = [x.strip(" '\"") for x in p["name"].split(",") if x.strip(" '\"")]
        if len(parts) > 1:
            chains[tuple(parts[1:])] += 1
    print(f"distinct containers: {len(chains)}", flush=True)
    t0 = time.time()

    def do_container(chain):
        cq, lab, cdesc = resolve_container(list(chain))
        if cq and cq not in COUNTRY_QIDS and BULKABLE.search(cdesc or ""):
            container_index(cq)              # bulk-load small containers only
        return cq

    done = [0]
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs = {pool.submit(do_container, ch): ch for ch, _ in chains.most_common()}
        for f in cf.as_completed(futs):
            done[0] += 1
            if done[0] % 40 == 0:
                save_cache()
                print(f"  containers {done[0]}/{len(chains)}  "
                      f"({time.time()-t0:.0f}s, {calls['sparql']} queries)", flush=True)
    save_cache()
    print(f"containers resolved in {time.time()-t0:.0f}s "
          f"({calls['sparql']} queries)\n", flush=True)

    # Human decisions win over anything the machine concludes. This is where a
    # historian's judgement lands: "Lyden" is Leiden, and no amount of string
    # matching was ever going to tell us that.
    overrides = {}
    if os.path.exists("out/place_overrides.csv"):
        for o in csv.DictReader(open("out/place_overrides.csv", encoding="utf-8")):
            overrides[o["place"].strip()] = o
        print(f"human overrides loaded: {len(overrides)}", flush=True)

    rejected = set()
    if os.path.exists("out/place_rejected.csv"):
        for r in csv.DictReader(open("out/place_rejected.csv", encoding="utf-8")):
            rejected.add(r["place"].strip())
        print(f"human rejections loaded: {len(rejected)}", flush=True)

    load_established()
    print(f"established entities (dedup anchors): {len(ESTABLISHED)}", flush=True)

    def do_place(p):
        if p["name"].strip() in rejected:      # the historian said no. Write nothing.
            return "miss", {"place_id": p["id"], "place": p["name"], "events": ev[p["id"]],
                            "container": "—", "method": "rejected", "rule": "human-rejected"}
        ov = overrides.get(p["name"].strip())
        if ov:
            coord = ""
            rows = sparql(f"""SELECT ?coord WHERE {{
                wd:{ov['qid']} wdt:P625 ?coord . }} LIMIT 1""")
            if rows:
                coord = rows[0]["coord"]
            m = re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", coord)
            return "auto", {
                "place_id": p["id"], "place": p["name"], "events": ev[p["id"]],
                "qid": ov["qid"], "label": ov["label"],
                "desc": ov.get("note", "")[:90],
                "lat": m.group(2) if m else "", "lon": m.group(1) if m else "",
                "container": "—", "method": "human", "rule": "override",
            }
        raw = p["name"]
        # Hand-typed entries sometimes use a period ("White Rock. BC"). Only re-split
        # when the trailing token is a known region -- else this wrecks "St. John".
        if "," not in raw and ". " in raw:
            head, _, tail = raw.rpartition(". ")
            t = tail.strip().lower()
            if t in ABBREV or t in SEEDS:
                raw = f"{head}, {tail}"
        parts = [x.strip(" '\"") for x in raw.split(",") if x.strip(" '\"")]
        leaf, chain = parts[0], parts[1:]

        cands, method, container = [], "", ""
        demoted = stripped = unverified = False

        # The whole string may BE an admin unit ("Nova Scotia", "United States").
        # These have no parent to search inside -- they resolve to themselves.
        if not chain:
            cq, clabel, cdesc = resolve_container([leaf])
            if cq:
                cands = [{"qid": cq, "label": clabel, "desc": cdesc, "coord": ""}]
                method = "self"
                container = "—"

        for depth in range(len(chain)):
            if cands:
                break
            cq, clabel, cdesc = resolve_container(chain[depth:])
            if not cq:
                continue
            cands, stripped = lookup(cq, leaf, cdesc)
            container = clabel or ""
            if cands:
                # depth 0 is proven by the containment query itself. A walk-up is NOT:
                # it searched a WIDER container, so it must be corroborated against the
                # chain elements it SKIPPED (chain[:depth]). Checking the whole chain is
                # too weak -- "Canada" is satisfied by a St Andrews in Nova Scotia.
                if depth > 0:
                    good = [c for c in cands if corroborated(c, chain[:depth])]
                    if good:
                        cands = good
                    else:
                        unverified = True    # never auto-accept; hand it to the human
                cands, demoted = demote_statistical(cands)
                method = "containment" if depth == 0 else f"containment(+{depth} up)"
                break

        if not cands:
            vs = mcp_search(f"{p['name']} (historical place, settlement)")
            cands = [c for c in vs
                     if c["label"].strip().lower() == leaf.strip().lower()
                     and not JUNK.search(c["desc"])
                     and keepable(c)
                     and corroborated(c, chain)]   # <- kills the Barbados Sunbury
            # Vector search is unconstrained: it will happily return a PERSON ("Phila,
            # daughter of Antipater") or a SURNAME ("Rounds, family name") because the
            # name matches. Containment results are places by construction; these are not.
            # So demand that they exist on a map.
            if cands:
                real = is_place([c["qid"] for c in cands])
                cands = [c for c in cands if c["qid"] in real]
            method = "vector"

        # THE GATE: whatever survived, it must exist on a map.
        # A candidate WITH coordinates is a place by construction. A candidate WITHOUT
        # them is guilty until proven innocent -- every single coordinate-less grounding
        # in this dataset turned out to be a false positive: two Amtrak/Via Rail TRAINS,
        # two Watsonian vice-counties (botanical recording grids), a Macedonian
        # noblewoman, and a surname. Containment produced the trains, so this cannot
        # live in the vector branch alone.
        if cands:
            need = [c["qid"] for c in cands if not (c.get("coord") or "")]
            if need:
                real = is_place(need)
                cands = [c for c in cands
                         if (c.get("coord") or "") or c["qid"] in real]

        # historian-consistent tie-breaking, each rule tagged for audit
        pref = []
        if len(cands) > 1:
            cands, pref = apply_preferences(cands, leaf, cq, p["name"])

        rules = [r for r, on in (("cdp-demoted", demoted), ("name-stripped", stripped),
                                 ("UNVERIFIED", unverified)) if on] + pref
        row = {"place_id": p["id"], "place": p["name"], "events": ev[p["id"]],
               "container": container, "method": method, "rule": "+".join(rules)}

        # A widened search that contradicts the skipped region is never auto-accepted,
        # even when it returns exactly one hit. Uniqueness is not evidence.
        if unverified and cands:
            row["n"] = len(cands)
            row["candidates"] = " | ".join(
                f"{c['qid']}={c['label']} ({c['desc'][:58]})" for c in cands[:8])
            return "review", row

        if len(cands) == 1:
            lat = lon = ""
            coord = cands[0].get("coord") or ""
            if not coord:                    # self-resolved admin units carry no coord yet
                rows = sparql(f"""SELECT ?coord WHERE {{
                    wd:{cands[0]['qid']} wdt:P625 ?coord . }} LIMIT 1""")
                coord = rows[0]["coord"] if rows else ""
            m = re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", coord)
            if m:
                lon, lat = m.group(1), m.group(2)
            row.update({"qid": cands[0]["qid"], "label": cands[0]["label"],
                        "desc": cands[0]["desc"], "lat": lat, "lon": lon})
            return "auto", row
        if len(cands) > 1:
            row["n"] = len(cands)
            row["candidates"] = " | ".join(
                f"{c['qid']}={c['label']} ({c['desc'][:58]})" for c in cands[:8])
            return "review", row
        return "miss", row

    def safe_place(p):
        try:
            return do_place(p)
        except QueryFailed as e:
            # NOT a miss. We simply do not know -- and saying so is the point.
            return "error", {"place_id": p["id"], "place": p["name"],
                             "events": ev[p["id"]], "container": "", "method": "",
                             "rule": f"QUERY FAILED: {e}"}

    auto, review, misses, errors = [], [], [], []
    bucket = {"auto": auto, "review": review, "miss": misses, "error": errors}
    t1 = time.time()
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs = [pool.submit(safe_place, p) for p in places]
        for n, f in enumerate(cf.as_completed(futs), 1):
            kind, row = f.result()
            bucket[kind].append(row)
            if n % 150 == 0:
                save_cache()
                write_outputs(auto, review, misses)
                print(f"  places {n}/{len(places)}  auto={len(auto)} "
                      f"review={len(review)} miss={len(misses)} ERR={len(errors)}"
                      f"  [retries={calls['retry']} hard-fails={calls['failed']}]"
                      f"  ({time.time()-t1:.0f}s)", flush=True)

    save_cache()
    write_outputs(auto, review, misses)
    if errors:
        with open("out/place_errors.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["place_id", "place", "events", "rule"],
                               extrasaction="ignore")
            w.writeheader()
            w.writerows(errors)

    tot = len(places)
    tev = sum(ev[p["id"]] for p in places)
    ae = sum(r["events"] for r in auto)
    print(f"\n{'='*64}")
    print(f"  auto-accepted  {len(auto):5d} / {tot}  ({len(auto)/tot*100:.0f}%)   "
          f"{ae}/{tev} events ({ae/tev*100:.0f}%)")
    print(f"  needs review   {len(review):5d}          "
          f"{sum(r['events'] for r in review)} events")
    print(f"  unmatched      {len(misses):5d}          "
          f"{sum(r['events'] for r in misses)} events")
    print(f"  QUERY ERRORS   {len(errors):5d}          "
          f"{sum(r['events'] for r in errors)} events  <- NOT misses; unknown")
    print(f"  cdp-demoted    {sum(1 for r in auto if 'cdp-demoted' in r['rule']):5d}"
          f"          (auditable rule)")
    print(f"  with coords    {sum(1 for r in auto if r['lat']):5d}")
    print(f"  queries: sparql={calls['sparql']} mcp={calls['mcp']} "
          f"retries={calls['retry']} hard-fails={calls['failed']}")
    print(f"  elapsed={time.time()-t0:.0f}s")
    if calls["failed"]:
        print(f"\n  !! {calls['failed']} queries failed outright. Results are INCOMPLETE.")


if __name__ == "__main__":
    main()

"""Fetch English Wikipedia articles for every grounded birthplace QID.

Feeds the era-context store (context/era_context.json): for each distinct
birthplace QID in the extracted ancestry, resolve its enwiki sitelink
(Wikidata wbgetentities — a known-QID lookup, NOT disambiguation) and pull
the article's plain text with section headings preserved.

Everything is cached under mined/wiki/ — reruns only fetch what's missing.
Output worklist: context/wiki_worklist.csv, sorted by people-count.
"""

import csv
import json
import pathlib
import time
import urllib.parse
import urllib.request

ANC = "out/ancestry_cameron_clark_clifford_burns.json"
CACHE = pathlib.Path("mined/wiki")
UA = {"User-Agent": "familytree-era-context/1.0 (cljim22@gmail.com) python-urllib"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    d = json.load(open(ANC, encoding="utf-8"))

    stats = {}
    for p in d["people"]:
        b = p.get("birth")
        if not (b and b.get("qid")):
            continue
        e = stats.setdefault(b["qid"], {"label": b.get("label", ""), "people": 0,
                                        "years": [], "branches": set()})
        e["people"] += 1
        if b.get("year"):
            e["years"].append(b["year"])
        e["branches"] |= set(p.get("branches") or [])
    print(f"{len(stats)} distinct birthplace QIDs")

    # 1) sitelinks, batched 50 per call, cached as one file
    sl_path = CACHE / "sitelinks.json"
    sitelinks = json.load(open(sl_path)) if sl_path.exists() else {}
    todo = [q for q in stats if q not in sitelinks]
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        u = ("https://www.wikidata.org/w/api.php?action=wbgetentities&format=json"
             "&props=sitelinks&sitefilter=enwiki&ids=" + "|".join(batch))
        for qid, ent in get(u).get("entities", {}).items():
            t = ent.get("sitelinks", {}).get("enwiki", {}).get("title")
            sitelinks[qid] = t or ""
        time.sleep(0.2)
    json.dump(sitelinks, open(sl_path, "w"), indent=0)
    print(f"sitelinks: {sum(1 for v in sitelinks.values() if v)} with enwiki article, "
          f"{sum(1 for v in sitelinks.values() if not v)} without")

    # 2) plain-text extracts with == section == headings, one per QID
    fetched = skipped = failed = 0
    for qid, e in stats.items():
        out = CACHE / f"{qid}.json"
        if out.exists():
            skipped += 1
            continue
        title = sitelinks.get(qid)
        if not title:
            continue
        u = ("https://en.wikipedia.org/w/api.php?action=query&format=json"
             "&prop=extracts&explaintext=1&exsectionformat=wiki&redirects=1"
             "&titles=" + urllib.parse.quote(title))
        try:
            pages = get(u)["query"]["pages"]
            text = next(iter(pages.values())).get("extract", "")
        except Exception as ex:                       # noqa: BLE001
            print(f"  ! {qid} {title}: {ex}")
            failed += 1
            continue
        json.dump({"qid": qid, "label": e["label"], "title": title,
                   "url": "https://en.wikipedia.org/wiki/" +
                          title.replace(" ", "_"),
                   "people": e["people"],
                   "years": sorted(e["years"]),
                   "branches": sorted(e["branches"]),
                   "text": text},
                  open(out, "w", encoding="utf-8"), ensure_ascii=False)
        fetched += 1
        time.sleep(0.15)
    print(f"articles: {fetched} fetched, {skipped} cached, {failed} failed")

    # 2b) French articles where frwiki is richer (New France / French places)
    fr_path = CACHE / "sitelinks_fr.json"
    fr_links = json.load(open(fr_path)) if fr_path.exists() else {}
    todo = [q for q in stats if q not in fr_links]
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        u = ("https://www.wikidata.org/w/api.php?action=wbgetentities&format=json"
             "&props=sitelinks&sitefilter=frwiki&ids=" + "|".join(batch))
        for qid, ent in get(u).get("entities", {}).items():
            t = ent.get("sitelinks", {}).get("frwiki", {}).get("title")
            fr_links[qid] = t or ""
        time.sleep(0.2)
    json.dump(fr_links, open(fr_path, "w"), indent=0)

    def page_lengths(wiki, titles):
        """Batched wikitext byte lengths, title -> length."""
        out = {}
        for i in range(0, len(titles), 50):
            u = (f"https://{wiki}.wikipedia.org/w/api.php?action=query&format=json"
                 "&prop=info&redirects=1&titles=" +
                 urllib.parse.quote("|".join(titles[i:i + 50])))
            r = get(u)["query"]
            redir = {x["from"]: x["to"] for x in r.get("redirects", [])}
            bytitle = {p["title"]: p.get("length", 0)
                       for p in r["pages"].values() if "title" in p}
            for t in titles[i:i + 50]:
                out[t] = bytitle.get(redir.get(t, t), 0)
            time.sleep(0.2)
        return out

    fr_titles = sorted({t for t in fr_links.values() if t})
    en_titles = sorted({t for t in sitelinks.values() if t})
    len_fr = page_lengths("fr", fr_titles)
    len_en = page_lengths("en", en_titles)

    fr_fetched = 0
    for qid in stats:
        ft = fr_links.get(qid)
        if not ft:
            continue
        richer = len_fr.get(ft, 0) > len_en.get(sitelinks.get(qid, ""), 0)
        if not (richer or not sitelinks.get(qid)):
            continue
        out = CACHE / f"{qid}.json"
        doc = (json.load(open(out, encoding="utf-8")) if out.exists() else
               {"qid": qid, "label": stats[qid]["label"], "title": "",
                "url": "", "people": stats[qid]["people"],
                "years": sorted(stats[qid]["years"]),
                "branches": sorted(stats[qid]["branches"]), "text": ""})
        if doc.get("text_fr"):
            continue
        u = ("https://fr.wikipedia.org/w/api.php?action=query&format=json"
             "&prop=extracts&explaintext=1&exsectionformat=wiki&redirects=1"
             "&titles=" + urllib.parse.quote(ft))
        try:
            pages = get(u)["query"]["pages"]
            doc["text_fr"] = next(iter(pages.values())).get("extract", "")
            doc["title_fr"] = ft
            doc["url_fr"] = ("https://fr.wikipedia.org/wiki/" +
                             ft.replace(" ", "_"))
        except Exception as ex:                       # noqa: BLE001
            print(f"  ! fr {qid} {ft}: {ex}")
            continue
        json.dump(doc, open(out, "w", encoding="utf-8"), ensure_ascii=False)
        fr_fetched += 1
        time.sleep(0.15)
    print(f"french articles fetched (frwiki richer or only): {fr_fetched}")

    # 3) worklist, most-people first
    rows = []
    for qid, e in stats.items():
        f = CACHE / f"{qid}.json"
        chars = hist = 0
        if f.exists():
            t = json.load(open(f, encoding="utf-8"))["text"]
            chars = len(t)
            hist = int("= History =" in t or "= history =" in t.lower())
        ys = e["years"]
        rows.append({"qid": qid, "label": e["label"], "people": e["people"],
                     "y_min": min(ys) if ys else "", "y_max": max(ys) if ys else "",
                     "branches": ",".join(sorted(e["branches"])),
                     "title": sitelinks.get(qid, ""), "chars": chars,
                     "has_history": hist})
    rows.sort(key=lambda r: -r["people"])
    with open("context/wiki_worklist.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote context/wiki_worklist.csv ({len(rows)} rows)")


if __name__ == "__main__":
    main()

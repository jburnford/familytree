"""Generational migration map for one person's full ancestry.

    python3 make_genmap.py out/ancestry_cameron_clark_clifford_burns.json

Design (locked with the historian + dataviz method):
  * an ARC is one generation's move: parent's birthplace -> child's birthplace
  * a DOT grows with each generation that stayed put -- four Burns generations in
    Maitland beat a one-generation stop in Scotsguard (dot area ~ births revealed)
  * four categorical branch colours = the four grandparent lines, fixed slot order,
    validated with the dataviz palette script on these exact surfaces
    (light WARN on slots 2-3 -> relief: legend + generation panel + direct labels)
  * a generation stepper accumulates arcs outward from the root; play = slow reveal
  * gaps (unknown/ungrounded birthplaces) are counted and listed, never hidden
Self-contained: coastline + data inlined; no external requests.
"""

import json
import os
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "out/ancestry_cameron_desmond_clifford_burns.json"
data = json.load(open(SRC, encoding="utf-8"))
world = json.load(open("assets/world.geojson", encoding="utf-8"))

# who is NOT linked by any arc or stay, and why -- the map must show this itself
def _mappable(e):
    f, t = e.get("from"), e.get("to")
    if f and t:                               # an arc: both ends need coordinates
        return all(x.get("lat") not in (None, "") for x in (f, t))
    return e.get("lat") not in (None, "")     # a stay: its one place does
linked = set()
for e in data["arcs"] + data["stays"]:
    if _mappable(e):                          # a coordless edge cannot draw, so it
        linked.add(e["parent"]); linked.add(e["child"])   # must not count as linked
unlinked = []
for p in data["people"]:
    if p["gen"] == 0 or p["id"] in linked:
        continue
    b = p.get("birth") or {}
    reason = ("no birth event in the records" if not b else
              "birth has no place recorded" if not b.get("place_raw") else
              f"birthplace \u2018{b['place_raw'][:38]}\u2019 not grounded yet" if not b.get("qid")
              else "own birthplace fine \u2014 no parent or child is mappable yet")
    unlinked.append({"id": p["id"], "name": p["name"], "gen": p["gen"],
                     "branches": p.get("branches") or [], "reason": reason})
unlinked.sort(key=lambda u: (u["gen"], u["name"]))
data["unlinked"] = unlinked

# ---------- historical context layer: era_context.json joined by place QID ----------
import re

CTX_PATH = "context/era_context.json"
ctx_raw = json.load(open(CTX_PATH, encoding="utf-8")) if os.path.exists(CTX_PATH) else []

def _tier(r):
    """Map a row's free-text status onto the five evidence marks."""
    s = (r.get("status") or "").lower()
    if r.get("key") == "era-education-contrast":
        return "context"          # the family's own framing; the card says whose
    if s.startswith(("documented", "confirmed", "biography sourced",
                     "descent documented")):
        return "documented"
    if s.startswith("hypothesis"):
        return "hypothesis"
    if s.startswith(("family-confirmed", "pending")):
        return "memory"
    return "context"              # wiki-mined / sourced / framing / partial

data["context"] = [{
    "key": r["key"], "kind": r["kind"], "tier": _tier(r),
    "period": r.get("period", ""), "qids": r.get("qids") or [],
    # display cleanup: internal person ids and worklist shorthand stay out
    # of the published cards (tier is computed from the raw status above)
    "people": re.sub(r"\s*\(I_?\d+\)", "", r.get("people", "")),
    "pids": re.findall(r"I_?\d+", r.get("people", "")),
    "headline": r.get("headline", ""),
    # public_analysis, when present, is the published text; the full analysis
    # (open questions, research leads) stays in the knowledge graph only
    "analysis": r.get("public_analysis") or r.get("analysis", ""),
    "status": r.get("status", "").replace("wiki-mined", "sourced"),
    "sources": r.get("sources") or [],
} for r in ctx_raw
  if not r.get("status", "").startswith("superseded") and r.get("public", True)]

# ---------- chapters: authored entry points that drive the map ----------
# Inline evidence marks for chapter prose. Prose states only what the context
# rows or the tree state; each claim wears the mark of its actual evidence.
DOC = "<i class='ib doc'>▣ documented</i>"
REC = "<i class='ib rec'>▨ tree record</i>"
MEM = "<i class='ib mem'>◈ family memory</i>"
CTXB = "<i class='ib ctx'>▢ context</i>"
HYP = "<i class='ib hyp'>△ hypothesis</i>"

data["chapters"] = [
 {"title": "The emptied coast", "period": "1620–1700", "steps": [
  {"title": "Twenty thousand in twenty years", "gen": 13,
   "qids": ["Q2037687", "Q845619", "Q326295", "Q2302509"], "iso": None,
   "cards": ["era-great-migration"],
   "html": f"Between 1620 and 1640 roughly 20,000 English Puritans crossed to New "
           f"England, most in family groups; the flow nearly stopped when Parliament "
           f"reconvened in 1640. {CTXB} Every English-born ancestor in the Hart and "
           f"Clifford lines who reappears in Massachusetts crossed inside that one "
           f"twenty-year window. {REC}"},
  {"title": "Plymouth stood on Patuxet", "gen": 13,
   "qids": ["Q326295", "Q808535"], "iso": None,
   "cards": ["place-plymouth-colony", "indigenous-new-england"],
   "html": f"Plymouth was established in December 1620 on the site of Patuxet, a "
           f"Wampanoag town emptied by the epidemics of 1614–1617, which killed "
           f"90–95% of the coastal population. The settlers occupied its cleared "
           f"fields. {CTXB} Seven ancestors were born at Plymouth between 1629 and "
           f"1691, arriving from five separate English counties. {REC}"},
  {"title": "Rogers’ Yorkshire company", "gen": 13,
   "qids": ["Q2302509", "Q2302285", "Q376786"], "iso": "Q2302509",
   "cards": ["place-rowley-ma", "place-newbury-ma"],
   "html": f"Rowley was planted in 1638 by Rev. Ezekiel Rogers and about twenty "
           f"Yorkshire families. Twenty-three ancestors were born there — the "
           f"densest colonial town in the tree. {REC} The land formality came long "
           f"after the fact: Masconomet’s heirs were paid nine pounds for the "
           f"Rowley quitclaim in 1700, sixty-two years after settlement. {CTXB}"},
  {"title": "Scituate, twice", "gen": 12,
   "qids": ["Q2415936"], "iso": "Q2415936",
   "cards": ["place-scituate", "arc-whitcomb-immigrant"],
   "html": f"Both sides of the family passed through one town: the Cliffords via the "
           f"Whitcomb line, the Harts via Planter families that later left the same "
           f"towns for New Brunswick. Ten ancestors were born at Scituate, "
           f"1637–1697 {REC}; King Philip’s War destroyed twelve homes and a "
           f"sawmill there in 1676, inside the window of seven of those births. {CTXB} "
           f"John Whetcombe farmed 108 acres at the North River mouth from 1640 — "
           f"constable, Conihasset Partner — per the 1904 family genealogy. {DOC}"},
 ]},
 {"title": "Descent, not proximity", "period": "1596–1746", "steps": [
  {"title": "Matoaka", "gen": 14,
   "qids": ["Q7915910", "Q337348", "Q55584051"], "iso": "Q7915910",
   "cards": ["indigenous-powhatan-descent"],
   "html": f"This chapter is not about living near a nation. The tree descends from "
           f"Matoaka — Amonute, called Pocahontas, baptized Rebecca — a "
           f"Powhatan woman, daughter of Wahunsenacawh, paramount chief of "
           f"Tsenacommacah. The sourced record is harder than the romance: captured "
           f"and held for ransom in 1613, converted, married to John Rolfe in 1614, "
           f"dead at Gravesend in 1617, about twenty-one. {CTXB} The descent runs "
           f"Matoaka → Thomas Rolfe (b. 1615) → Jane Rolfe "
           f"(b. 1650) → John Bolling (b. 1676), and on to the "
           f"present. {REC}"},
  {"title": "The article names the tree", "gen": 14,
   "qids": ["Q7915910", "Q337348"], "iso": None,
   "cards": ["place-virginia-rolfe"],
   "html": f"Wikipedia’s Varina Farms article states the plantation was "
           f"‘ultimately owned by the great-grandson of John Rolfe, Col. John "
           f"Bolling (1676–1729), the son of Jane Rolfe and Colonel Robert "
           f"Bolling.’ Jane Rolfe, born at Varina in 1650, and John Bolling, born "
           f"in Charles City County in 1676, are both in this tree with matching "
           f"dates. An outside source independently naming the tree’s own people "
           f"is the strongest corroboration this line has. {DOC}"},
  {"title": "Descent is not identity", "gen": 14,
   "qids": ["Q7915910"], "iso": None,
   "cards": ["indigenous-powhatan-descent", "indigenous-framing"],
   "html": f"This family’s case is common. Settler families with deep North "
           f"American roots very often carry one or two Indigenous ancestors "
           f"from the 1600s — in the tidewater, on the St. Lawrence, in New "
           f"England — and online genealogy has made them easy to find. Some "
           f"settlers have built identities on exactly such ancestors, claiming "
           f"to be Indigenous or ‘Métis’ on the strength of a single "
           f"seventeenth-century line — a practice researchers call "
           f"race-shifting, which Indigenous nations have condemned as harmful: "
           f"it diverts recognition, resources and political voice from actual "
           f"nations. Métis, in particular, names a distinct people born of the "
           f"Red River and the fur trade, with its own history, communities and "
           f"citizenship — not a word for mixed ancestry. {CTXB} So the boundary "
           f"is stated plainly: one Powhatan ancestor at the far edge of these "
           f"fourteen generations makes no one in this family Indigenous or "
           f"Métis. The descent is recorded as fact; nothing is claimed from "
           f"it."},
 ]},
 {"title": "Both sides of one war", "period": "1730–1804", "steps": [
  {"title": "Inside the colony", "gen": 12,
   "qids": ["Q3477842", "Q25080132", "Q142092"], "iso": None,
   "cards": ["place-lotbiniere", "place-portneuf", "channels-1748-1755"],
   "html": f"By the 1750s the tree’s French lines had been on the St. Lawrence "
           f"for three or four generations — censitaire families on the "
           f"seigneuries of Lotbinière, Portneuf and La Prairie. {REC} "
           f"Immigration from France had nearly stopped: a few hundred arrivals a "
           f"year, most of whom returned. {CTXB}"},
  {"title": "Arrivals on the eve", "gen": 12,
   "qids": ["Q142092", "Q3477842"], "iso": None,
   "cards": ["arc-chalon-laprairie", "arc-languedoc-lotbiniere",
             "channels-1748-1755"],
   "html": f"Not everyone was deep-rooted, though: the tree also holds people "
           f"who arrived with the war almost on the water. A documented marriage "
           f"places the Barault family — Burgundians, rare birds in this "
           f"migration — at La Prairie on 13 January 1755, the last winter "
           f"before the fighting reached the colony; Marie Magdelaine Barault "
           f"married into the long-established Leriger dit Laplante family "
           f"there. {DOC} And Jean Baptiste Cajolet, recorded only as "
           f"‘Languedoc, France’, surfaced at Lotbinière in the war’s own "
           f"decade — perhaps a regular of the Régiment de Languedoc whose "
           f"regiment became a ‘birthplace’ in later records, perhaps a marine "
           f"recruit from before the war; the record does not yet say. {HYP} "
           f"Either way, the last French arrivals in this tree came in just "
           f"ahead of the conquest — and stayed through it."},
  {"title": "Private Colin McKay", "gen": 9,
   "qids": ["Q1845392", "Q523335"], "iso": "Q1845392",
   "cards": ["service-colin-mackay-quebec-1759"],
   "html": f"Colin McKay, born 1730 in Strathnaver, carries a three-rung evidence "
           f"ladder, each rung about a century older than the last. Family "
           f"word-of-mouth (2026): he was at the Battle of Quebec. {MEM} Patterson’s "
           f"history of Pictou County (1877): ‘Served in the Fraser Highlanders "
           f"at the taking of Louisburg and Quebec.’ {DOC} The National "
           f"Archives’ subsistence roll T.1/422: Private Colin McKay, the "
           f"Colonel’s Company, discharged at Quebec in August 1763 — the "
           f"only Colin McKay in the regiment’s transcribed rolls. {DOC} Online "
           f"copies that promote him to sergeant are refuted by that roll."},
  {"title": "Fifty kilometres apart", "gen": 12,
   "qids": ["Q3477842", "Q25080132", "Q142092"], "iso": None,
   "cards": ["place-laprairie"],
   "html": f"In September 1759 the tree’s Scottish line was in the army outside "
           f"Quebec, and its French lines were inside the colony under siege — "
           f"the era’s recorded births sit at Sainte-Foy, beside what became the "
           f"battlefield, and at Lotbinière, some fifty kilometres upriver. {REC} "
           f"Worth saying plainly: the only documented combatant of this war in "
           f"the whole tree wears a British uniform. Canadian men of military age "
           f"carried militia obligations, and one late arrival may have come as a "
           f"soldier, but no muster, parish act or family paper shows any of the "
           f"French ancestors fighting. {CTXB} No record puts any of them in sight "
           f"of each other; the proximity is arithmetic, not a scene."},
 ]},
 {"title": "The Hector", "period": "1773", "steps": [
  {"title": "Eleven weeks", "gen": 8,
   "qids": ["Q1845392", "Q523335", "Q1018711"], "iso": "Q1018711",
   "cards": ["era-hector-voyage", "place-pictou"],
   "html": f"Patterson’s annotated passenger list marks ‘Colin McKay and "
           f"Family’ aboard the Hector {DOC}; the tree adds the infant Colin II, "
           f"born at Beauly in 1772. {REC} The crossing, as Patterson recorded it: an "
           f"old Dutch ship whose passengers ‘could with their hands pick the "
           f"rotten wood out of her sides’; a gale off Newfoundland that cost a "
           f"fortnight; smallpox and dysentery that killed eighteen, most of them "
           f"children, buried at sea; rationed water and mouldy oatcake at the end. "
           f"She anchored at Pictou on 15 September 1773. {DOC}"},
  {"title": "Piktuk", "gen": 8,
   "qids": ["Q1018711"], "iso": None,
   "cards": ["indigenous-mikmaki-wabanaki"],
   "html": f"The shore was not empty. Pictou is Piktuk, in the Mi’kma’ki "
           f"district of Epekwitk aq Piktuk. The Peace and Friendship Treaties that "
           f"governed the region — including the Halifax Treaties of "
           f"1760–61 — were negotiated agreements that ceded no land, a "
           f"legal frame fundamentally different from New England’s. {CTXB}"},
 ]},
 {"title": "The Dakota doorstep", "period": "1851–1870", "steps": [
  {"title": "The corridor", "gen": 8,
   "qids": ["Q3571458", "Q142092", "Q5388344", "Q20707870"], "iso": None,
   "cards": ["place-erie-township"],
   "html": f"The Lemarey line moved from the St. Lawrence — Yamaska and "
           f"La Prairie — to Erie Township, Michigan, a settlement started in "
           f"1790 by Métis people moving south from Monroe. {CTXB} The tree "
           f"confirms the family at Erie for most of a century: two generations "
           f"born there, from Mary Henriette De Laplant in 1804 to her daughter "
           f"Helene Lemarey in 1844; the household in the 1850 and 1860 censuses; "
           f"Helene’s parents’ deaths at Erie in 1869 and 1886. {REC} The "
           f"same 1850 census holds the Browns, Alsatian immigrants to the same "
           f"county — Helene married Phillipe Brown, and the young family went "
           f"west to Nicollet County, Minnesota. {REC}"},
  {"title": "Treaty at the doorstep", "gen": 6,
   "qids": ["Q20707870"], "iso": "Q20707870",
   "cards": ["indigenous-dakota-minnesota"],
   "html": f"The Treaty of Traverse des Sioux was signed on 23 July 1851 at what "
           f"became the family’s doorstep near St. Peter. The Sisseton and "
           f"Wahpeton Dakota ceded 21 million acres — most of southern "
           f"Minnesota — for $1,665,000, after Governor Ramsey’s opening "
           f"offer of under three cents an acre, and much of the payment never "
           f"reached them: it was diverted to traders’ claimed debts. The Dakota "
           f"were left two strips of reservation along the upper Minnesota "
           f"River. {CTXB} Nineteen years later, the Browns’ farm at Oshawa "
           f"Township lay on that ceded land. {REC}"},
  {"title": "The war in the valley", "gen": 6,
   "qids": ["Q20707870", "Q5388344"], "iso": None,
   "cards": ["indigenous-dakota-minnesota"],
   "html": f"Eleven years later, with annuity payments late and their people "
           f"hungry, the Dakota went to war, and the U.S.–Dakota War of 1862 ran "
           f"up this same river valley. Its aftermath was staggering: thirty-eight "
           f"Dakota men hanged at Mankato on 26 December 1862, the largest "
           f"one-day mass execution in United States history; the Dakota and "
           f"Ho-Chunk reservations abolished by Congress; in May 1863 the eastern "
           f"Dakota exiled from Minnesota altogether, the state confiscating and "
           f"selling their remaining land. Ramsey had called for the Dakota to "
           f"‘be exterminated or driven forever beyond the borders of the "
           f"state.’ {CTXB} The family arrived into that emptied valley: the "
           f"1870 census shows Phillipe and Helene Brown farming at Oshawa "
           f"Township, with Annie Marie born that March — eight years after "
           f"the exile — and the household is there again in the 1880 census, "
           f"with births at Oshawa and St. Peter through 1882. {REC} Their farms "
           f"were possible because of it. {CTXB}"},
 ]},
 {"title": "After the clearing", "period": "1874–now", "steps": [
  {"title": "Treaty 4, Treaty 6", "gen": 4,
   "qids": ["Q2123", "Q4683624", "Q10566"], "iso": None,
   "cards": ["indigenous-prairies-treaties", "place-saskatoon"],
   "html": f"Regina and Admiral sit in Treaty 4 territory, signed in 1874 with Cree "
           f"and Saulteaux nations after Rupert’s Land was sold to Canada without "
           f"the peoples whose territories were sold. Saskatoon is Treaty 6 territory "
           f"(1876), whose medicine-chest and famine clauses were negotiated by chiefs "
           f"facing starvation after the bison collapse and the smallpox of "
           f"1870–74. {CTXB} The Hart line reached Regina from Ayrshire a "
           f"generation after the treaty; Gerard Clifford was born at Admiral in "
           f"1921. {REC}"},
  {"title": "The school six kilometres away", "gen": 4,
   "qids": ["Q2123", "Q10566"], "iso": None,
   "cards": ["indigenous-residential-schools"],
   "html": f"Across about 160 years, around 150,000 First Nations, Métis and "
           f"Inuit children were taken into residential schools. The Truth and "
           f"Reconciliation Commission (2015) named the system a cultural genocide; "
           f"the last school closed in 1996. {CTXB} The Regina Indian Industrial "
           f"School stood six kilometres from where Alexander Hendry Hart was born "
           f"in 1916 — closed six years earlier, though the Qu’Appelle school, "
           f"seventy-two kilometres off, was still operating; the Shubenacadie "
           f"school stood twenty-six kilometres from the Burns farms, in operation "
           f"throughout their residence. {CTXB} What happened inside those schools is for "
           f"the survivors’ accounts and the TRC’s record to tell; the map "
           f"can only show how close it all was."},
  {"title": "White Rock beside the Semiahmoo", "gen": 3,
   "qids": ["Q629056"], "iso": "Q629056",
   "cards": ["indigenous-semiahmoo"],
   "html": f"White Rock’s waterfront was Semiahmoo home ground, with permanent "
           f"encampments at both ends of the present city’s shore into the "
           f"1850s. The documented population line: about 300 people in 1790; 38 "
           f"members in 1909; 28 in 1963. {CTXB} The Clifford household lived in White "
           f"Rock through the very decades the nation was at its smallest. {REC} "
           f"Semiahmoo children were taken to St. Mary’s at Mission, some forty "
           f"kilometres up the Fraser; by the 1960s — a generation before St. "
           f"Mary’s finally closed — Semiahmoo children were in White Rock’s own "
           f"classrooms, beside Rod. {MEM} The removal era ended earlier here than "
           f"in much of the country, where the schools ran into the 1990s. {CTXB}"},
 ]},
 {"title": "Uniforms", "period": "1776–1945", "steps": [
  {"title": "A revolution, then a drummer boy", "gen": 9,
   "qids": ["Q1118954"], "iso": None,
   "cards": ["service-robert-whitcomb-revolution", "service-william-whitcomb-drummer"],
   "html": f"Robert Whitcomb (b. 1741, Rochester, Massachusetts) enlisted on 2 "
           f"February 1776 and served again as a sergeant in Waterbury’s regiment "
           f"from March 1781, on the roll at Sharon, Connecticut — confirmed in "
           f"the 1904 Whitcomb genealogy, whose pedigree and dates match the tree "
           f"exactly. {DOC} Three generations on, William Rasellas Whitcomb enlisted "
           f"at fifteen in Company I, 11th Illinois Cavalry. {DOC} Family memory calls "
           f"him a drummer boy {MEM}; a boy that age in a cavalry company was "
           f"typically its musician, so the accounts are compatible."},
  {"title": "1914", "gen": 5,
   "qids": ["Q203403", "Q2138"], "iso": None,
   "cards": ["service-colin-mackay-ww1", "service-jeanette-bridges-nurse",
             "service-reay-mackay-kia"],
   "html": f"Colin Mackay served in the artillery {MEM}; the tree’s service "
           f"record of 20 March 1915 carries the place St. Lucia, where Saint John "
           f"artillery detachments stood garrison. {REC} Jeanette Drysdale Bridges, "
           f"whom he married, served as a nurse from 1914 to 1920, and two of her "
           f"brothers also served. {MEM} Reay MacKay, youngest of the five Mackay "
           f"brothers, died in France on 27 August 1918 and is buried at Vimy. {REC} "
           f"Family memory said he died at Vimy; the date places his death in the "
           f"Second Battle of Arras, and Vimy is his cemetery, not his battle. The "
           f"record sharpened the memory without contradicting it."},
  {"title": "Juno, twice", "gen": 4,
   "qids": ["Q72259", "Q629056", "Q4683624"], "iso": None,
   "cards": ["service-colin-b-mackay-navy", "service-gerard-clifford-dday",
             "service-phyllis-clarke-navy", "service-janet-mackay-navy",
             "service-alexander-hart-staff"],
   "html": f"On the morning of 6 June 1944, two men of this family were at Juno "
           f"Beach: Colin B. Mackay commanded a landing craft — his published "
           f"biography says so {DOC} — and Gerard Clifford, twenty-three, landed "
           f"with the Canadian Scottish Regiment. {MEM} Phyllis Clarke was serving in "
           f"the navy at Portsmouth {MEM}; she married Gerard, and the map’s "
           f"Portsmouth → White Rock arc is her crossing as a war bride. {REC} "
           f"Janet Mackay served in the navy; Alexander Hart, whom she married in "
           f"1948, served six years with the Royal Canadian Artillery — "
           f"Newfoundland, Britain, North-West Europe — mustering out a "
           f"major. {DOC}"},
 ]},
 {"title": "Two systems called school", "period": "1870s–now", "steps": [
  {"title": "The ladder", "gen": 7,
   "qids": ["Q7492719", "Q203403", "Q2138"], "iso": "Q7492719",
   "cards": ["person-henry-bridges", "era-education-contrast",
             "place-sheffield-parish-nb"],
   "html": f"Henry Seabury Bridges left the family farm at Sheffield for UNB in "
           f"1866 and took his B.A. in 1869, not yet nineteen, with the Alumni "
           f"Gold Medal — then a postgraduate course in classics at "
           f"Oxford. {DOC} Professor of "
           f"Classics at UNB from 1881 to 1896 — his daughter Jeanette was "
           f"born on the campus — he then ran Saint John’s schools for "
           f"thirty years. In 1943 UNB set his memory in a Memorial Hall "
           f"window: Aristotle, teaching. {DOC} His grandson Colin B. Mackay "
           f"took his B.A. at UNB in 1942 and his law degree at UBC, and became "
           f"UNB’s president at thirty-three. {DOC}"},
  {"title": "A carpenter’s son takes silk", "gen": 3,
   "qids": ["Q2123"], "iso": None,
   "cards": ["service-alexander-hart-staff", "era-education-contrast"],
   "html": f"Alexander Hendry Hart, born in Regina in 1916, was the son of a "
           f"Scottish immigrant carpenter — a skilled tradesman all his "
           f"working life, never a university man. {MEM} The son went to "
           f"Dalhousie; served six years with the Royal Canadian Artillery in "
           f"Newfoundland, Britain and North-West Europe, out as a major; came "
           f"back to Dalhousie for law, met Janet Mackay, and married her in "
           f"1948. A quarter-century at CN carried him from the legal "
           f"department to Senior Vice President, and he finished as British "
           f"Columbia’s Agent General in London, 1981–87. {DOC} "
           f"University, war, a law degree: the whole climb in one "
           f"generation. {DOC} By the next it was simply the path: Cameron "
           f"and Desmond’s grandparents — Rod, Mary and Judy — all went "
           f"to university, and the boys’ parents both hold graduate "
           f"degrees. {MEM}"},
  {"title": "The parallel institution", "gen": 4,
   "qids": ["Q2123", "Q10566"], "iso": None,
   "cards": ["indigenous-residential-schools", "indigenous-framing"],
   "html": f"The same decades that built the family’s ladder were the decades "
           f"of the residential school system. While Henry Bridges ran Saint "
           f"John’s schools, the Regina Indian Industrial School was taking "
           f"children six kilometres from the spot where Alexander Hendry Hart "
           f"would be born; while Colin B. Mackay presided over UNB, Shubenacadie "
           f"— twenty-six kilometres from the Burns farms — was still taking "
           f"Mi’kmaw children. {CTXB} Shubenacadie opened in 1929, forty-nine "
           f"kilometres from the Dartmouth streets where Alexander Hart was a "
           f"schoolboy of thirteen; it operated through his Dalhousie degrees, his "
           f"war, and his Halifax law years, closing only in 1967. {CTXB} Same "
           f"country, same years, same word ‘school’: for this family a "
           f"ladder; for the nations beside them, an instrument of removal. {CTXB}"},
 ]},
 {"title": "Always moving", "period": "1620–2016", "steps": [
  {"title": "Two of every three", "gen": 13,
   "qids": ["Q326295", "Q203403", "Q2123", "Q629056"], "iso": None,
   "cards": ["era-constant-motion"],
   "html": f"Count every traceable parent-to-child step in the Clifford and Hart "
           f"lines — 323 of them — and seven of every ten children were born "
           f"somewhere other than a parent’s birthplace. Exactly one half-century "
           f"sits still: 1700–1749, in the settled New England towns and the "
           f"seigneuries. In every other era at least six of ten children were born "
           f"away, and among the ancestors born 1850–1899 whose lives the censuses "
           f"can follow, every single one moved at least twice — a move roughly "
           f"every twelve years. {REC} Historians who counted found this churn all "
           f"across settler North America: in a typical nineteenth-century town, "
           f"about half the families present at one census were gone by the next. "
           f"An extreme case, then, of a common pattern — not an exception to a "
           f"settled norm. {CTXB}"},
  {"title": "Arriving early", "gen": 13,
   "qids": ["Q326295", "Q2302509", "Q631196", "Q4683624"], "iso": None,
   "cards": ["era-constant-motion"],
   "html": f"The distances mattered less than the timing. Again and again the "
           f"family arrived while the destination was new: Plymouth three years "
           f"after the Mayflower, Rowley one year after its planting, Pictou aboard "
           f"the Hector itself, Crary four years after the railway siding, "
           f"Admiral ten years after the hamlet appeared. Sixty documented arrivals "
           f"came within twenty-five years of the destination’s founding, across "
           f"four centuries. {REC} The places that did hold sit behind the "
           f"frontier, not on it: the North River towns of Plymouth County held "
           f"eight straight generations, 1630 to 1872; Saint John and Rothesay six "
           f"generations, 1792 to 1973; the Planter farms at Sheffield over a "
           f"century. West of the Great Lakes, nothing held past about fifty years "
           f"until the Pacific coast. {REC} Being early — onto land newly "
           f"surveyed, newly treatied, newly emptied — was the pattern "
           f"itself. {CTXB}"},
  {"title": "Arriving with the century", "gen": 4,
   "qids": ["Q631196", "Q4683624", "Q2123", "Q6415798"], "iso": None,
   "cards": ["era-last-best-west"],
   "html": f"The early twentieth century brought both lines to Saskatchewan at "
           f"once, inside the biggest immigration boom in Canadian history — the "
           f"‘Last Best West’ years, when free homesteads drew close to a million "
           f"Americans north over the line and Scottish emigration ran at its "
           f"peak. {CTXB} The Cliffords arrived as the Americans: James Raymond, "
           f"Minnesota-born and already three states deep into the U.S. frontier, "
           f"married at Crary, North Dakota in 1913, and Gerard was born at Admiral "
           f"in 1921. The Harts arrived as the Scots: the Davidsons left Ayrshire — "
           f"the parents carrying on to Vancouver, their daughter Mary marrying "
           f"Alexander Hart of Lanarkshire, their son born at Regina in 1916. {REC} "
           f"The Harts left the prairie almost at once, though: shortly after the "
           f"boy was born the family moved east, and he grew up at Dartmouth. {MEM} "
           f"Treaty 4 had cleared that ground one generation earlier. {CTXB}"},
  {"title": "Leaving the dust", "gen": 3,
   "qids": ["Q4683624", "Q7435800", "Q876122", "Q629056"], "iso": None,
   "cards": ["era-dustbowl-exodus"],
   "html": f"Admiral sits in the dry southwest of the Palliser Triangle, and the "
           f"family’s exit tracks the region’s: Saskatchewan lost roughly a quarter "
           f"of a million people to out-migration in the Depression decade, the "
           f"driest districts losing most. {CTXB} James Raymond died at Admiral in "
           f"1933 {REC}; about three years later his widow Florence brought their "
           f"four children out to the Lower Mainland — a Depression widow’s "
           f"migration, made in the middle of the dust years. {MEM} Gerard went to "
           f"the war from the coast, not the farm, and came back to it; Scotsguard, "
           f"where Joseph died in 1949, is close to a ghost town today. {REC} The "
           f"line’s Saskatchewan chapter opened and closed within a single working "
           f"lifetime."},
  {"title": "Out of Montreal", "gen": 3,
   "qids": ["Q340", "Q24639", "Q2123", "Q629056"], "iso": None,
   "cards": ["era-montreal-exodus"],
   "html": f"The Hart side made one more of the century’s signature moves — and "
           f"it was a return. The Davidsons had reached Vancouver before the First "
           f"World War ended; Mary left the coast when she married, and raised her "
           f"family in Dartmouth. {MEM} Two generations later, Alexander Hendry "
           f"Hart’s quarter-century with CN at the Montreal head office ended with "
           f"the family moving back west in the late 1960s — early in the English "
           f"drift out of Montreal that became a full exodus after 1976, when the "
           f"head offices followed. {MEM} He finished the climb on the Pacific: "
           f"president of the Vancouver Board of Trade, then British Columbia’s "
           f"Agent General in London. {DOC} Rod and Mary married in Vancouver in "
           f"1978, both lines now on the same coast. {REC}"},
  {"title": "It hasn’t stopped", "gen": 2,
   "qids": ["Q629056", "Q10566", "Q24639"], "iso": None,
   "cards": ["era-constant-motion", "place-saskatoon"],
   "html": f"White Rock looks like the pattern finally breaking: the family "
           f"settled there before the city legally existed — it incorporated in "
           f"1957 — and it has been home from birth to Rod, to James, and to the "
           f"boys’ cousins. {MEM} But the oldest habit in this tree outlasted even "
           f"that hold. Cameron and Desmond were born in Saskatoon, in a province "
           f"where neither of their parents was born. {REC} Fourteen generations "
           f"after Plymouth, the children are still arriving somewhere new."},
 ]},
]

roots = data.get("roots") or [data["root"]]
first = " & ".join(r["name"].split()[0] for r in roots)
n_anc = len(data["people"]) - len(roots)
n_grounded = sum(1 for p in data["people"] if (p.get("birth") or {}).get("qid"))
years = [p["birth"]["year"] for p in data["people"]
         if p.get("birth") and p["birth"].get("year")]

HTML = """<title>__FIRST__’s __GENS__ generations</title>
<style>
  /* palette.md tokens + map surfaces; series slots validated on THESE surfaces */
  :root{
    --surface:#fcfcfb; --page:#f9f9f7; --ink:#0b0b0b; --ink2:#52514e;
    --muted:#898781; --grid:#e1e0d9; --line:#c3c2b7;
    --sea:#eef2f4; --land:#e5dfd6; --coast:#c9c0b4; --halo:#fcfcfb;
    --s1:#2a78d6; --s2:#1baf7a; --s3:#eda100; --s4:#e34948;
  }
  @media (prefers-color-scheme: dark){
    :root{ --surface:#1a1a19; --page:#0d0d0d; --ink:#ffffff; --ink2:#c3c2b7;
      --muted:#898781; --grid:#2c2c2a; --line:#383835;
      --sea:#12171a; --land:#2b2620; --coast:#4a4239; --halo:#12171a;
      --s1:#3987e5; --s2:#199e70; --s3:#c98500; --s4:#e66767; }
  }
  :root[data-theme="dark"]{ --surface:#1a1a19; --page:#0d0d0d; --ink:#ffffff;
    --ink2:#c3c2b7; --muted:#898781; --grid:#2c2c2a; --line:#383835;
    --sea:#12171a; --land:#2b2620; --coast:#4a4239; --halo:#12171a;
    --s1:#3987e5; --s2:#199e70; --s3:#c98500; --s4:#e66767; }
  :root[data-theme="light"]{ --surface:#fcfcfb; --page:#f9f9f7; --ink:#0b0b0b;
    --ink2:#52514e; --muted:#898781; --grid:#e1e0d9; --line:#c3c2b7;
    --sea:#eef2f4; --land:#e5dfd6; --coast:#c9c0b4; --halo:#fcfcfb;
    --s1:#2a78d6; --s2:#1baf7a; --s3:#eda100; --s4:#e34948; }

  *{box-sizing:border-box}
  body{margin:0;background:var(--page);color:var(--ink);
    font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
  .wrap{max-width:1180px;margin:0 auto;padding:22px 20px 48px}
  h1{font-size:1.35rem;margin:0 0 2px;font-weight:650;letter-spacing:-.01em}
  .sub{color:var(--ink2);font-size:.85rem;margin:0 0 14px}

  .bar{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:0 0 10px}
  .step{display:flex;gap:6px;align-items:center;background:var(--surface);
    border:1px solid var(--grid);border-radius:9px;padding:5px 8px}
  .step button{background:none;border:1px solid var(--line);color:var(--ink);
    border-radius:6px;min-width:30px;height:28px;cursor:pointer;font-size:14px}
  .step button:hover{border-color:var(--ink2)}
  .step button:disabled{opacity:.35;cursor:default}
  .step .lbl{font-variant-numeric:tabular-nums;font-size:.85rem;
    color:var(--ink2);min-width:112px;text-align:center}
  .legend{display:flex;gap:6px;flex-wrap:wrap}
  .chip{display:flex;gap:7px;align-items:center;background:var(--surface);
    border:1px solid var(--grid);border-radius:16px;padding:4px 12px;
    cursor:pointer;font-size:.82rem;color:var(--ink)}
  .chip .sw{width:10px;height:10px;border-radius:50%}
  .chip.dim{opacity:.38}
  .chip:hover{border-color:var(--ink2)}

  .mapbox{position:relative;background:var(--sea);border:1px solid var(--grid);
    border-radius:10px;overflow:hidden}
  svg{display:block;width:100%;height:auto;touch-action:none}
  .land{fill:var(--land);stroke:var(--coast);stroke-width:.35;
    vector-effect:non-scaling-stroke}
  .arc{fill:none;stroke-width:2;vector-effect:non-scaling-stroke;
    stroke-linecap:round;transition:stroke-opacity .35s}
  .arc.new{stroke-width:3.5}
  .arcHit{fill:none;stroke:transparent;stroke-width:12;
    vector-effect:non-scaling-stroke;cursor:pointer}
  .dot.isoseed{stroke:var(--ink);stroke-width:3}
  .dot{stroke:var(--halo);stroke-width:2;vector-effect:non-scaling-stroke;
    cursor:pointer;transition:opacity .35s}
  .plbl{font-size:10.5px;fill:var(--ink2);paint-order:stroke;stroke:var(--halo);
    stroke-width:3px;pointer-events:none}
  .hint{position:absolute;bottom:8px;right:12px;color:var(--muted);font-size:11px}
  .ctl{position:absolute;top:10px;right:10px;display:flex;gap:6px}
  .ctl button{background:var(--surface);color:var(--ink);border:1px solid var(--grid);
    width:30px;height:30px;border-radius:6px;font-size:15px;cursor:pointer}

  .panel{margin-top:14px;background:var(--surface);border:1px solid var(--grid);
    border-radius:10px;padding:14px 16px}
  .panel h2{margin:0 0 8px;font-size:.95rem;font-weight:650}
  .glist{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));
    gap:4px 18px;font-size:.83rem}
  .prow{display:flex;gap:8px;align-items:baseline;padding:2px 0}
  .prow .sw{width:9px;height:9px;border-radius:50%;flex:none;position:relative;top:1px}
  .prow .nm{color:var(--ink)}
  .prow .meta{color:var(--muted);font-size:.76rem;white-space:nowrap;
    overflow:hidden;text-overflow:ellipsis}
  .prow.gap .nm{color:var(--muted)}
  .unl{font-size:.65rem;padding:1px 6px;border-radius:8px;background:rgba(180,83,9,.16);color:var(--warn);font-weight:600}
  .gapnote{margin-top:10px;color:var(--muted);font-size:.78rem}

  #tip{position:fixed;pointer-events:none;opacity:0;transition:opacity .1s;z-index:9;
    background:var(--surface);border:1px solid var(--grid);border-radius:8px;
    padding:9px 12px;max-width:300px;box-shadow:0 6px 22px rgba(0,0,0,.18);
    font-size:.8rem;color:var(--ink2)}
  #tip b{color:var(--ink)}
  #tip .sw{display:inline-block;width:9px;height:9px;border-radius:50%;
    margin-right:5px;position:relative;top:1px}

  /* ---------- evidence marks, context rail, chapters ---------- */
  :root{ --warn:#a3560a; --serif:Georgia,'Iowan Old Style',Palatino,
    'Times New Roman',serif }
  @media (prefers-color-scheme: dark){ :root{ --warn:#e0a248 } }
  :root[data-theme="dark"]{ --warn:#e0a248 }
  :root[data-theme="light"]{ --warn:#a3560a }

  .sub2{display:flex;flex-wrap:wrap;gap:5px;align-items:center;
    font-size:.8rem;color:var(--ink2);margin:0 0 12px}

  /* the five marks: visual solidity encodes evidentiary weight */
  .ib{display:inline-block;font:600 .64rem/1.6 system-ui,sans-serif;
    letter-spacing:.05em;text-transform:uppercase;border-radius:4px;
    padding:1px 7px;white-space:nowrap;font-style:normal}
  .ib.doc{background:var(--ink);color:var(--page)}
  .ib.rec{border:1.5px solid var(--ink2);color:var(--ink)}
  .ib.mem{border:1.5px dashed var(--muted);color:var(--ink2)}
  .ib.ctx{background:var(--grid);color:var(--ink2)}
  .ib.hyp{border:1.5px dashed var(--warn);color:var(--warn)}

  .chapbar{display:flex;flex-wrap:wrap;gap:8px;padding:2px 0 10px}
  @media (max-width:980px){ .chapbar{flex-wrap:nowrap;overflow-x:auto;
    scrollbar-width:thin} }
  .chapbtn{flex:none;display:flex;flex-direction:column;gap:1px;
    align-items:flex-start;background:var(--surface);border:1px solid var(--grid);
    border-radius:9px;padding:7px 12px;cursor:pointer;color:var(--ink);
    text-align:left}
  .chapbtn:hover{border-color:var(--ink2)}
  .chapbtn.on{border-color:var(--ink);box-shadow:inset 0 0 0 1px var(--ink)}
  .chapbtn .cper{font-size:.66rem;color:var(--muted);
    font-variant-numeric:tabular-nums;letter-spacing:.04em}
  .chapbtn .ctt{font-size:.83rem;font-weight:650;font-family:var(--serif)}

  .stage{display:grid;grid-template-columns:minmax(0,1fr) 350px;gap:12px;
    align-items:start}
  @media (max-width:980px){ .stage{grid-template-columns:1fr} }
  .rail{background:var(--surface);border:1px solid var(--grid);border-radius:10px;
    display:flex;flex-direction:column;max-height:604px;overflow:hidden}
  @media (max-width:980px){ .rail{max-height:460px} }
  .railhead{padding:10px 14px;border-bottom:1px solid var(--grid);display:flex;
    gap:8px;align-items:center;justify-content:space-between;flex:none}
  .railhead b{font-size:.9rem}
  .railhead .rctl{display:flex;gap:4px;align-items:center;flex:none}
  .railhead .rctl button{background:none;border:1px solid var(--line);
    color:var(--ink);border-radius:6px;min-width:26px;height:24px;cursor:pointer;
    font-size:12px}
  .railhead .rctl button:disabled{opacity:.35;cursor:default}
  .railhead .rctl .cnt{font-size:.75rem;color:var(--muted);padding:0 4px;
    font-variant-numeric:tabular-nums}
  .railbody{padding:12px 14px;overflow-y:auto}
  .railbody h3{margin:0 0 6px;font-size:.92rem;font-weight:650}
  .prose{font:.9rem/1.6 var(--serif);color:var(--ink)}
  .prose .ib{position:relative;top:-1px}
  .rp{font:.84rem/1.55 var(--serif);color:var(--ink2);margin:0 0 10px}
  .tl{display:grid;grid-template-columns:auto 1fr;gap:5px 9px;font-size:.78rem;
    color:var(--ink2);margin:0 0 12px;align-items:start}
  .tl .ib{margin-top:1px}

  .card{border:1px solid var(--grid);border-radius:9px;padding:10px 12px;
    margin:10px 0;background:var(--page)}
  .card .ct{display:flex;gap:8px;align-items:center;
    justify-content:space-between;margin-bottom:5px}
  .card .per{font-size:.72rem;color:var(--muted);font-variant-numeric:tabular-nums}
  .card h3{margin:0 0 5px;font-size:.86rem;font-weight:650;line-height:1.35}
  .card .an{margin:0;font:.82rem/1.55 var(--serif);color:var(--ink2);
    display:-webkit-box;-webkit-line-clamp:7;-webkit-box-orient:vertical;
    overflow:hidden}
  .card.open .an{display:block;-webkit-line-clamp:unset}
  .card .more{background:none;border:none;color:var(--ink2);
    text-decoration:underline;cursor:pointer;font-size:.74rem;padding:2px 0;
    margin-top:2px}
  .card .who{margin:7px 0 0;font-size:.72rem;color:var(--muted);line-height:1.5}
  .card .src{margin:7px 0 0;padding-top:6px;border-top:1px dashed var(--grid);
    font-size:.7rem;color:var(--muted);line-height:1.5;overflow-wrap:anywhere}
  .card .src a{color:var(--ink2)}
</style>

<div class="wrap">
  <h1>__FIRST__’s __GENS__ generations</h1>
  <p class="sub">Each arc is one generation’s move — from where a parent was born to
    where their child was born. Dots grow for every generation that stayed.
    __NANC__ ancestors, __Y0__–__Y1__; __NGROUND__ grounded birthplaces; <b>__NUNL__ not yet linked</b> (listed below).</p>
  <p class="sub2">Notes are marked by evidence —
    <i class="ib doc">▣ documented</i> <i class="ib rec">▨ tree record</i>
    <i class="ib mem">◈ family memory</i> <i class="ib ctx">▢ context</i>
    <i class="ib hyp">△ hypothesis</i> — the more solid the mark, the harder
    the evidence.</p>

  <div class="bar">
    <div class="step">
      <button id="prev" title="Back one generation">◀</button>
      <span class="lbl" id="genlbl"></span>
      <button id="next" title="Out one generation">▶</button>
      <button id="play" title="Play" style="min-width:52px">▶ play</button>
    </div>
    <div class="legend" id="legend"></div>
  </div>

  <div class="chapbar" id="chapbar"></div>

  <div class="stage">
  <div class="mapbox">
    <svg id="map" viewBox="0 0 1000 520" preserveAspectRatio="xMidYMid meet"></svg>
    <div class="ctl">
      <button id="zin">+</button><button id="zout">−</button>
      <button id="zrst" style="width:auto;padding:0 8px;font-size:11px">fit</button>
    </div>
    <div class="hint">click a circle: lineage + place notes · click water to release · scroll to zoom · drag to pan</div>
    <div id="isoinfo" style="display:none;position:absolute;top:10px;left:10px;
      background:var(--surface);border:1px solid var(--grid);border-radius:7px;
      padding:5px 11px;font-size:.78rem;color:var(--ink2)"></div>
  </div>
  <aside class="rail">
    <div class="railhead" id="railhead"></div>
    <div class="railbody" id="railbody"></div>
  </aside>
  </div>

  <div class="panel">
    <details id="unlbox">
      <summary style="cursor:pointer;font-weight:650">Not yet linked: __NUNL__ ancestors — every one, with the reason</summary>
      <div class="glist" id="unllist" style="margin-top:8px"></div>
    </details>
    <hr style="border:none;border-top:1px solid var(--grid);margin:12px 0">
    <h2 id="ptitle"></h2>
    <div class="glist" id="glist"></div>
    <div class="gapnote" id="gapnote"></div>
  </div>
</div>
<div id="tip"></div>

<script>
const DATA = __DATA__, WORLD = __WORLD__;
const UNLINKED_IDS = new Set((DATA.unlinked||[]).map(u=>u.id));
const BR = DATA.branches;                       // fixed slot order = grandparent order
const COL = i => `var(--s${(i % 4) + 1})`;
const colOf = names => {
  const b = (names && names[0]) || null;
  const i = BR.indexOf(b);
  return i >= 0 ? COL(i) : "var(--muted)";      // root + parents: neutral ink
};

// ---------- projection: equirectangular, fit to the used coordinates ----------
const pts = [];
DATA.people.forEach(p => { const b = p.birth;
  if (b && b.qid && b.lat != null) pts.push([+b.lon, +b.lat]); });
const W = 1000, H = 520, pad = 5;
let x0 = Math.min(...pts.map(p => p[0])) - pad, x1 = Math.max(...pts.map(p => p[0])) + pad;
let y0 = Math.min(...pts.map(p => p[1])) - pad, y1 = Math.max(...pts.map(p => p[1])) + pad;
{ const t = W / H, w = x1 - x0, h = y1 - y0;
  if (w / h < t) { const a = (h * t - w) / 2; x0 -= a; x1 += a; }
  else           { const a = (w / t - h) / 2; y0 -= a; y1 += a; } }
const px = lo => (lo - x0) / (x1 - x0) * W;
const py = la => (y1 - la) / (y1 - y0) * H;

const svg = document.getElementById('map'), NS = 'http://www.w3.org/2000/svg';
const gLand = document.createElementNS(NS,'g'), gArc = document.createElementNS(NS,'g'),
      gDot  = document.createElementNS(NS,'g'), gLbl = document.createElementNS(NS,'g');
svg.append(gLand, gArc, gDot, gLbl);
const poly = rr => rr.map(r => 'M' + r.map(c => px(c[0]).toFixed(1) + ',' +
                py(c[1]).toFixed(1)).join('L') + 'Z').join('');
for (const f of WORLD.features){
  const g = f.geometry; let d = '';
  if (g.type === 'Polygon') d = poly(g.coordinates);
  else if (g.type === 'MultiPolygon') d = g.coordinates.map(poly).join('');
  if (!d) continue;
  const p = document.createElementNS(NS,'path');
  p.setAttribute('d', d); p.setAttribute('class','land'); gLand.appendChild(p);
}

// ---------- state ----------
const MAXG = DATA.max_gen;
let gen = 1;                                    // generations revealed (1 = parents)
let focus = null;                               // branch isolate, or null
let playing = null;

const tip = document.getElementById('tip');
function showTip(ev, html){
  tip.innerHTML = html; tip.style.opacity = 1;
  tip.style.left = Math.min(ev.clientX + 14, innerWidth - 316) + 'px';
  tip.style.top  = (ev.clientY + 14) + 'px';
}
const hideTip = () => tip.style.opacity = 0;

const fmt = y => y == null ? '?' : y;
const visBranch = brs => focus == null ||
  (brs && brs.length ? brs.includes(focus) : true);  // neutral gens always visible

// ---------- arcs (one path + one fat invisible hit path each) ----------
function arcPath(a){
  const ax = px(+a.from.lon), ay = py(+a.from.lat);
  const bx = px(+a.to.lon),   by = py(+a.to.lat);
  const dx = bx - ax, dy = by - ay, d = Math.hypot(dx, dy) || 1;
  const k = Math.min(0.22 * d, 46);             // gentle great-circle-ish bulge
  const mx = (ax + bx) / 2 - dy / d * k, my = (ay + by) / 2 + dx / d * k;
  return `M${ax.toFixed(1)},${ay.toFixed(1)} Q${mx.toFixed(1)},${my.toFixed(1)} ` +
         `${bx.toFixed(1)},${by.toFixed(1)}`;
}
// an arc needs BOTH endpoints on the map; +null is 0 in JS and would silently
// plot a phantom migration to 0°,0° in the Gulf of Guinea
const ARCS = DATA.arcs.filter(a =>
  a.from.lat != null && a.to.lat != null &&
  a.from.lat !== "" && a.to.lat !== "");
// full parent->child graph for lineage tracing: arcs + stays + gaps, so the chain
// survives even where a step has no mappable move
const EDGES = DATA.arcs.map(e => ({...e, kind:'arc'}))
  .concat(DATA.stays.map(e => ({...e, kind:'stay'})),
          DATA.gaps.map(e => ({...e, kind:'gap'})));
const childEdges = new Map(), parentEdges = new Map();
const _push = (m,k,e) => { const a=m.get(k); if (a) a.push(e); else m.set(k,[e]); };
for (const e of EDGES){ _push(childEdges, e.parent, e); _push(parentEdges, e.child, e); }
const PEOPLE_BY_ID = new Map(DATA.people.map(p => [p.id, p]));

let iso = null;    // {people:Set, edges:Set, label, seedQid, seedCount}
let CUR_DOTS = [];  // dots of the current render, for central click routing
function collectChain(seedIds){
  const P = new Set(seedIds), E = new Set();
  let stack = [...seedIds];                 // descend: how they connect to the root
  while (stack.length){
    const id = stack.pop();
    for (const e of (childEdges.get(id) || []))
      if (!E.has(e)){ E.add(e); if (!P.has(e.child)){ P.add(e.child); stack.push(e.child); } }
  }
  stack = [...seedIds];                     // ascend: where their line came from
  while (stack.length){
    const id = stack.pop();
    for (const e of (parentEdges.get(id) || []))
      if (!E.has(e)){ E.add(e); if (!P.has(e.parent)){ P.add(e.parent); stack.push(e.parent); } }
  }
  return { people: P, edges: E,
           edgeKeys: new Set([...E].map(e => e.parent + '|' + e.child)) };
}
function isolateAt(d){
  const seeds = d.people.map(p => p.id);
  const ch = collectChain(seeds);
  iso = { ...ch, label: d.label, seedQid: d.qid, seedCount: seeds.length };
  focus = null;
  [...document.getElementById('legend').children].forEach(c => c.classList.remove('dim'));
  document.getElementById('isoinfo').style.display = '';
  document.getElementById('isoinfo').textContent =
    `isolating the ${d.label} lineage — click water or press Esc to release`;
  render();
}
function clearIso(){
  if (!iso) return;
  iso = null;
  document.getElementById('isoinfo').style.display = 'none';
  render();
}
addEventListener('keydown', e => { if (e.key !== 'Escape') return;
  if (CH.ci >= 0) chapExit(); else { clearIso(); railIntro(); } });

const arcEls = ARCS.map(a => {
  const path = document.createElementNS(NS,'path');
  path.setAttribute('d', arcPath(a)); path.setAttribute('class','arc');
  path.style.stroke = colOf(a.branches);
  const hit = document.createElementNS(NS,'path');
  hit.setAttribute('d', arcPath(a)); hit.setAttribute('class','arcHit');
  const html = `<span class="sw" style="background:${colOf(a.branches)}"></span>` +
    `<b>${a.parent_name}</b> b.${fmt(a.y_parent)} ${a.from.label}<br>` +
    `→ <b>${a.child_name}</b> b.${fmt(a.y_child)} ${a.to.label}` +
    `<br>${(a.branches || []).join(' + ') || '—'} line · generation ${a.gen}`;
  hit.addEventListener('mousemove', ev => showTip(ev, html));
  hit.addEventListener('mouseleave', hideTip);
  gArc.append(path, hit);
  return { a, path, hit };
});

// ---------- dots: births per place among revealed generations ----------
const dotIndex = new Map();                     // qid -> {el, lblEl, place}
function dotData(){
  const m = new Map();
  for (const p of DATA.people){
    const b = p.birth;
    if (!b || !b.qid || b.lat == null) continue;
    const inChain = iso && iso.people.has(p.id);
    if (!inChain && (p.gen > gen || !visBranch(p.branches))) continue;
    if (iso && !inChain && p.gen > gen) continue;
    const d = m.get(b.qid) || { qid: b.qid, label: b.label, lat: +b.lat, lon: +b.lon,
                                n: 0, people: [], brs: {}, lastGen: 0, chain: false };
    d.n += 1; d.people.push(p); d.lastGen = Math.max(d.lastGen, p.gen);
    if (inChain) d.chain = true;
    (p.branches && p.branches.length ? p.branches.slice(0,1) : ['—'])
      .forEach(x => d.brs[x] = (d.brs[x] || 0) + 1);
    m.set(b.qid, d);
  }
  return m;
}

// ---------- view (zoom/pan) ----------
const view = { k: 1, cx: W/2, cy: H/2 };
function apply(){
  const w = W/view.k, h = H/view.k;
  view.cx = Math.max(w/2, Math.min(W - w/2, view.cx));
  view.cy = Math.max(h/2, Math.min(H - h/2, view.cy));
  svg.setAttribute('viewBox', `${view.cx - w/2} ${view.cy - h/2} ${w} ${h}`);
  render();
}

let lastNew = new Set();
function render(){
  hideTip();   // dots are about to be rebuilt — a hovered dot's mouseleave never fires
  // arcs: revealed + branch-visible; opacity fades with age (recent bold, deep faint)
  for (const {a, path, hit} of arcEls){
    if (iso){
      // isolation trumps the stepper: the chain shows whole, the rest is a ghost
      const inChain = iso.edgeKeys.has(a.parent + '|' + a.child);
      path.style.display = ''; hit.style.display = inChain ? '' : 'none';
      // stroke-opacity, not opacity: element opacity + non-scaling-stroke makes
      // Chromium saturate heavy dim-arc overlaps to solid black in dark mode
      path.style.strokeOpacity = inChain ? 0.95 : 0.04;
      path.classList.remove('new');
      continue;
    }
    // reveal with the PARENT's generation (a.gen+1): the arc is that generation's
    // move, and drawing it earlier leaks a generation you haven't stepped to yet
    const on = a.gen + 1 <= gen && visBranch(a.branches);
    path.style.display = hit.style.display = on ? '' : 'none';
    if (!on) continue;
    // fade follows the frontier: the just-revealed generation is bold, arcs from
    // earlier steps recede so the map stays readable at 14 generations deep
    const age = gen - (a.gen + 1);
    path.style.strokeOpacity = Math.max(0.14, 0.9 * Math.pow(0.76, age)).toFixed(2);
    path.classList.toggle('new', lastNew.has(a));
  }
  // dots sized by births revealed: area ~ n  (Maitland grows past Scotsguard)
  gDot.innerHTML = ''; gLbl.innerHTML = ''; CUR_DOTS = []; dotIndex.clear();
  const dots = [...dotData().values()].sort((a,b) => b.n - a.n);
  const rOf = n => (3.2 + 4.6 * Math.sqrt(n)) / view.k;   // constant screen size
  for (const d of dots){
    const major = Object.entries(d.brs).sort((a,b) => b[1] - a[1])[0][0];
    const c = document.createElementNS(NS,'circle');
    c.setAttribute('cx', px(d.lon)); c.setAttribute('cy', py(d.lat));
    c.setAttribute('r', rOf(d.n)); c.setAttribute('class','dot');
    c.style.fill = colOf([major]);
    if (iso){
      c.style.fillOpacity = d.chain ? 0.95 : 0.07;
      if (d.qid === iso.seedQid) c.classList.add('isoseed');
    } else {
      const dage = gen - d.lastGen;
      c.style.fillOpacity = Math.max(0.35, 0.9 * Math.pow(0.86, dage)).toFixed(2);
    }
    c.dataset.di = String(CUR_DOTS.length);
    CUR_DOTS.push(d);
    const who = d.people.slice(0, 6).map(p =>
      `${p.name} b.${fmt((p.birth||{}).year)}`).join('<br>');
    const brs = Object.entries(d.brs).map(([k,v]) => `${k} ${v}`).join(' · ');
    const nnotes = (CTX_BY_QID.get(d.qid) || []).length;
    c.addEventListener('mousemove', ev => showTip(ev,
      `<b>${d.label}</b> — ${d.n} birth${d.n>1?'s':''} through generation ${gen}` +
      `<br>${brs}<br>${who}${d.people.length>6 ? '<br>…' : ''}` +
      (nnotes ? `<br><b>${nnotes} historical note${nnotes>1?'s':''}</b> — click the circle` : '')));
    c.addEventListener('mouseleave', hideTip);
    gDot.appendChild(c);

  }
  renderPanel();
  document.getElementById('genlbl').textContent =
    `generation ${gen} of ${MAXG}`;
  document.getElementById('prev').disabled = gen <= 1;
  document.getElementById('next').disabled = gen >= MAXG;
}

// ---------- generation panel (the table view / relief labels) ----------
const REL = ["", "parents", "grandparents", "great-grandparents"];
function relName(g){
  if (g < REL.length) return REL[g];
  return "great×" + (g - 2) + "-grandparents";
}
function renderPanel(){
  if (iso){
    const ppl = [...iso.people].map(id => PEOPLE_BY_ID.get(id)).filter(Boolean)
      .sort((a,b) => b.gen - a.gen || (a.branches[0]||'').localeCompare(b.branches[0]||''));
    document.getElementById('ptitle').textContent =
      `The ${iso.label} lineage — ${iso.seedCount} born there, ${ppl.length} in the connected line`;
    document.getElementById('glist').innerHTML = ppl.map(p => {
      const b = p.birth || {};
      const ok = b.qid; const yr = b.year ? `b.${b.year}` : '';
      const where = ok ? b.label
        : (b.place_raw ? `“${b.place_raw.slice(0,28)}” ungrounded` : 'birthplace unknown');
      return `<div class="prow ${ok?'':'gap'}">
        <span class="sw" style="background:${colOf(p.branches)}"></span>
        <span class="nm">${p.name}${p.collapse ? ' ⧉' : ''}</span>
        <span class="meta">gen ${p.gen} · ${yr} ${where}</span></div>`;
    }).join('');
    const broken = [...iso.edges].filter(e => e.kind === 'gap').length;
    document.getElementById('gapnote').textContent = broken
      ? `${broken} step${broken>1?'s':''} in this lineage cannot draw (missing or ungrounded birthplace) — the list above is complete even where the map is not.`
      : 'every step of this lineage is on the map.';
    return;
  }
  const ppl = DATA.people.filter(p => p.gen === gen)
    .sort((a,b) => (BR.indexOf((a.branches||[])[0]) - BR.indexOf((b.branches||[])[0]))
                   || ((a.birth||{}).year||9999) - ((b.birth||{}).year||9999));
  document.getElementById('ptitle').textContent =
    `Generation ${gen} — ${relName(gen)} (${ppl.length} known)`;
  const gl = document.getElementById('glist');
  gl.innerHTML = ppl.map(p => {
    const b = p.birth || {};
    const ok = b.qid; const yr = b.year ? `b.${b.year}` : '';
    const where = ok ? b.label
      : (b.place_raw ? `“${b.place_raw.slice(0,28)}” ungrounded` : 'birthplace unknown');
    const unl = UNLINKED_IDS.has(p.id) ? ' <span class="unl">not linked</span>' : '';
    return `<div class="prow ${ok?'':'gap'}">
      <span class="sw" style="background:${colOf(p.branches)}"></span>
      <span class="nm">${p.name}${p.collapse ? ' ⧉' : ''}</span>
      <span class="meta">${yr} ${where}${unl}</span></div>`;
  }).join('') || '<div class="prow gap"><span class="nm">none known</span></div>';
  const g1 = DATA.gaps.filter(x => x.gen <= gen).length;
  document.getElementById('gapnote').textContent =
    `${g1} parent→child steps up to this generation have no mappable move ` +
    `(missing or ungrounded birthplace) — absence of an arc is missing data, ` +
    `not proof the family stayed. ⧉ = appears in more than one branch (cousin marriage).`;
}

// ---------- legend ----------
const lg = document.getElementById('legend');
BR.forEach((b, i) => {
  const chip = document.createElement('div');
  chip.className = 'chip';
  chip.innerHTML = `<span class="sw" style="background:${COL(i)}"></span>${b} line`;
  chip.addEventListener('click', () => {
    focus = (focus === b) ? null : b;
    [...lg.children].forEach((c, j) =>
      c.classList.toggle('dim', focus !== null && BR[j] !== focus));
    render();
  });
  lg.appendChild(chip);
});

// ---------- stepper + play ----------
function setGen(g, highlight){
  const prev = gen;
  gen = Math.max(1, Math.min(MAXG, g));
  lastNew = new Set(highlight && gen > prev
    ? ARCS.filter(a => a.gen + 1 > prev && a.gen + 1 <= gen) : []);
  render();
  // during play (or until the user takes the wheel) the camera follows the story
  if (playing || !userTouched) fitVisible();
  if (lastNew.size) setTimeout(() => { lastNew = new Set(); render(); }, 1100);
}
document.getElementById('prev').onclick = () => setGen(gen - 1);
document.getElementById('next').onclick = () => setGen(gen + 1, true);
const playBtn = document.getElementById('play');
playBtn.onclick = () => {
  if (playing){ clearInterval(playing); playing = null;
    playBtn.textContent = '▶ play'; return; }
  if (gen >= MAXG) setGen(1);
  playBtn.textContent = '❚❚';
  userTouched = false;                   // play retakes the camera
  playing = setInterval(() => {
    if (gen >= MAXG){ clearInterval(playing); playing = null;
      playBtn.textContent = '▶ play'; return; }
    setGen(gen + 1, true);
  }, 1400);
};

// ---------- zoom / pan ----------
let userTouched = false;                 // manual view survives steps; play auto-fits
function zoomAt(clientX, clientY, factor){
  // anchored on the cursor: the map point under the pointer stays under it
  const rect = svg.getBoundingClientRect();
  const fx = (clientX - rect.left) / rect.width, fy = (clientY - rect.top) / rect.height;
  const w = W / view.k, h = H / view.k;
  const mx = view.cx - w/2 + fx*w, my = view.cy - h/2 + fy*h;
  view.k = Math.max(1, Math.min(60, view.k * factor));
  const w2 = W / view.k, h2 = H / view.k;
  view.cx = mx + (0.5 - fx) * w2;  view.cy = my + (0.5 - fy) * h2;
  apply();
}
function fitVisible(){
  // frame what is actually on stage: revealed dots + revealed arc endpoints
  const pts = [];
  for (const d of dotData().values()) pts.push([px(d.lon), py(d.lat)]);
  for (const {a} of arcEls)
    if (a.gen + 1 <= gen && visBranch(a.branches)){
      pts.push([px(+a.from.lon), py(+a.from.lat)], [px(+a.to.lon), py(+a.to.lat)]);
    }
  if (!pts.length){ view.k = 1; view.cx = W/2; view.cy = H/2; apply(); return; }
  const xs = pts.map(p=>p[0]), ys = pts.map(p=>p[1]);
  const bw = Math.max(...xs) - Math.min(...xs) + 40, bh = Math.max(...ys) - Math.min(...ys) + 40;
  view.k = Math.max(1, Math.min(60, Math.min(W/bw, H/bh) * 0.92));
  view.cx = (Math.max(...xs) + Math.min(...xs)) / 2;
  view.cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  apply();
}
svg.addEventListener('wheel', e => { e.preventDefault(); userTouched = true;
  zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1.25 : 0.8); }, { passive: false });
svg.addEventListener('dblclick', e => { e.preventDefault(); userTouched = true;
  zoomAt(e.clientX, e.clientY, 1.8); });
let drag = null, dragDist = 0;
svg.addEventListener('pointerdown', e => {
  dragDist = 0;
  drag = { x: e.clientX, y: e.clientY, cx: view.cx, cy: view.cy };
  svg.setPointerCapture(e.pointerId); });
svg.addEventListener('click', e => {
  // pointer capture retargets clicks here regardless of what was under the cursor,
  // so route by hit-testing the point: circle isolates, land or sea releases
  if (dragDist > 4) return;
  const el = document.elementFromPoint(e.clientX, e.clientY);
  if (el && el.dataset && el.dataset.di !== undefined){
    const d = CUR_DOTS[+el.dataset.di];
    if (d){ if (CH.ci >= 0){ CH.ci = -1; markBar(); } isolateAt(d); railPlace(d); return; }
  }
  if (el === svg || (el && el.classList && el.classList.contains('land'))){
    if (CH.ci >= 0) chapExit(); else { clearIso(); railIntro(); }
  }
});
svg.addEventListener('pointermove', e => {
  if (!drag) return;
  dragDist = Math.max(dragDist, Math.hypot(e.clientX - drag.x, e.clientY - drag.y));
  userTouched = true;
  const sc = (W / view.k) / svg.getBoundingClientRect().width;
  view.cx = drag.cx - (e.clientX - drag.x) * sc;
  view.cy = drag.cy - (e.clientY - drag.y) * sc; apply(); });
addEventListener('pointerup', () => drag = null);
document.getElementById('zin').onclick  = () => { userTouched = true; view.k = Math.min(60, view.k*1.5); apply(); };
document.getElementById('zout').onclick = () => { userTouched = true; view.k = Math.max(1,  view.k/1.5); apply(); };
document.getElementById('zrst').onclick = () => { userTouched = false; fitVisible(); };

// the not-yet-linked list is static: populate it once. (This line was originally
// added with an unanchored replace that silently failed -- the box shipped empty.)
document.getElementById('unllist').innerHTML = (DATA.unlinked||[]).map(u => `
  <div class="prow gap">
    <span class="sw" style="background:${colOf(u.branches)}"></span>
    <span class="nm">${u.name} <span class="meta">gen ${u.gen}</span></span>
    <span class="meta">${u.reason}</span></div>`).join('')
  || '<div class="prow gap"><span class="nm">everyone is linked</span></div>';

// ---------- evidence rail: intro / place dossiers / chapters ----------
const esc2 = s => String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;')
  .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const CTX = DATA.context || [];
const CTX_BY_KEY = new Map(CTX.map(r => [r.key, r]));
const CTX_BY_QID = new Map();
for (const r of CTX) for (const q of r.qids) _push(CTX_BY_QID, q, r);
const QC = new Map();                            // qid -> [lon, lat] on this map
for (const p of DATA.people){ const b = p.birth;
  if (b && b.qid && b.lat != null && b.lat !== '') QC.set(b.qid, [+b.lon, +b.lat]); }

const TIER = {
  documented: {c:'doc', g:'▣', t:'documented',
    d:'a primary or published source names this person'},
  record:     {c:'rec', g:'▨', t:'tree record',
    d:'in the family tree; not independently verified'},
  memory:     {c:'mem', g:'◈', t:'family memory',
    d:'recollection, no record attached'},
  context:    {c:'ctx', g:'▢', t:'context',
    d:'about the place and era, not these individuals'},
  hypothesis: {c:'hyp', g:'△', t:'hypothesis',
    d:'plausible reading, flagged provisional, with a stated test'},
};
const badge = t => { const x = TIER[t] || TIER.context;
  return `<i class="ib ${x.c}" title="${esc2(x.d)}">${x.g} ${x.t}</i>`; };

function srcLine(r){
  return (r.sources || []).map(s => {
    if (/^https?:/.test(s)){
      let h = s; try{ h = new URL(s).hostname.replace(/^www\\./,''); }catch(e){}
      return `<a href="${esc2(s)}" target="_blank" rel="noopener">${esc2(h)}</a>`;
    }
    return esc2(s);
  }).join(' · ');
}
function card(r){
  const long = (r.analysis || '').length > 420;
  return `<article class="card">
    <div class="ct">${badge(r.tier)}<span class="per">${esc2(r.period)}</span></div>
    <h3>${esc2(r.headline)}</h3>
    <p class="an">${esc2(r.analysis)}</p>
    ${long ? '<button class="more">full note</button>' : ''}
    ${r.people ? `<p class="who">${esc2(r.people)}</p>` : ''}
    <p class="src">${esc2(r.status)}${r.sources.length ? ' — ' + srcLine(r) : ''}</p>
  </article>`;
}

const railhead = document.getElementById('railhead');
const railbody = document.getElementById('railbody');
railbody.addEventListener('click', e => {         // expand/collapse long notes
  if (e.target.classList && e.target.classList.contains('more')){
    const c = e.target.closest('.card'); c.classList.toggle('open');
    e.target.textContent = c.classList.contains('open') ? 'collapse' : 'full note';
  }
});

const N_NOTED = [...CTX_BY_QID.keys()].filter(q => QC.has(q)).length;
function railIntro(){
  railhead.innerHTML = '<b>How to read the evidence</b>';
  railbody.innerHTML = `
  <p class="rp">Everything drawn on the map — every birth, place and move —
  comes from one family's tree, exported from Ancestry and resolved to real
  places. A tree entry records what the family's research says; it is not
  automatically true. Notes on places and people carry one of five marks, and
  the more solid the mark, the harder the evidence.</p>
  <div class="tl">${Object.keys(TIER).map(t =>
    `${badge(t)}<span>${esc2(TIER[t].d)}</span>`).join('')}</div>
  <p class="rp">The notes include what settlement displaced as well as what it
  built. On Indigenous history they keep to documented events, numbers and
  distances — that history is the nations' own to tell, and their
  accounts are the place to read it.</p>
  <p class="rp"><b>Explore:</b> step the generations with ◀ ▶, click any
  circle for its lineage and its place's notes, or open a chapter above the
  map.</p>
  <p class="rp" style="border-top:1px dashed var(--grid);padding-top:8px">
  <b>How this page was made:</b> every note was drafted with an AI research
  assistant from three inputs — the family's tree, Wikidata, and cited
  public sources (Wikipedia, archive.org books, transcribed muster
  rolls) — then checked and corrected by the family. Every note names its
  sources, or says it has none. ${CTX.length} notes cover ${N_NOTED} of the
  map's places.</p>`;
}
function railPlace(d){
  const rows = CTX_BY_QID.get(d.qid) || [];
  railhead.innerHTML = `<b>${esc2(d.label)}</b>
    <div class="rctl"><button id="rback" title="back to how-to">✕</button></div>`;
  document.getElementById('rback').onclick = () => { clearIso(); railIntro(); };
  railbody.innerHTML =
    `<p class="rp">${d.n} birth${d.n>1?'s':''} in the tree at
     ${esc2(d.label)} ${badge('record')}</p>` +
    (rows.length ? rows.map(card).join('') :
     `<p class="rp">No notes on this place yet — the research just
      hasn't reached it.</p>`);
  railbody.scrollTop = 0;
}

// ---------- chapters: authored entry points that drive the map ----------
const CH = { list: DATA.chapters || [], ci: -1, si: 0 };
const cb = document.getElementById('chapbar');
CH.list.forEach((c, i) => {
  const b = document.createElement('button');
  b.className = 'chapbtn';
  b.innerHTML = `<span class="cper">${esc2(c.period)}</span>
                 <span class="ctt">${esc2(c.title)}</span>`;
  b.addEventListener('click', () => CH.ci === i ? chapExit() : chapEnter(i));
  cb.appendChild(b);
});
function markBar(){
  [...cb.children].forEach((b, i) => b.classList.toggle('on', i === CH.ci));
}
function fitQids(qids){
  const P = [];
  for (const q of qids || []){ const c = QC.get(q);
    if (c) P.push([px(c[0]), py(c[1])]); }
  if (!P.length){ fitVisible(); return; }
  const xs = P.map(p => p[0]), ys = P.map(p => p[1]);
  const bw = Math.max(...xs) - Math.min(...xs) + 170,
        bh = Math.max(...ys) - Math.min(...ys) + 170;
  view.k = Math.max(1, Math.min(14, Math.min(W/bw, H/bh) * 0.92));
  view.cx = (Math.max(...xs) + Math.min(...xs)) / 2;
  view.cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  apply();
}
function chapEnter(i){ CH.ci = i; markBar(); chapStep(0); }
function chapStep(si){
  const c = CH.list[CH.ci];
  CH.si = Math.max(0, Math.min(c.steps.length - 1, si));
  const st = c.steps[CH.si];
  if (playing){ clearInterval(playing); playing = null;
    playBtn.textContent = '▶ play'; }
  userTouched = true;                    // the chapter drives the camera, not play
  setGen(st.gen, false);
  if (st.iso){ const dd = dotData().get(st.iso);
    if (dd) isolateAt(dd); else clearIso(); }
  else clearIso();
  fitQids(st.qids);
  railChapter();
}
function chapExit(){
  if (CH.ci < 0) return;
  CH.ci = -1; markBar(); clearIso(); railIntro();
}
function railChapter(){
  const c = CH.list[CH.ci], st = c.steps[CH.si], n = c.steps.length;
  railhead.innerHTML = `<b>${esc2(c.title)}</b>
    <div class="rctl">
      <button id="cprev" ${CH.si <= 0 ? 'disabled' : ''} title="previous">‹</button>
      <span class="cnt">${CH.si + 1}/${n}</span>
      <button id="cnext" ${CH.si >= n-1 ? 'disabled' : ''} title="next">›</button>
      <button id="cexit" title="leave chapter">✕</button>
    </div>`;
  document.getElementById('cprev').onclick = () => chapStep(CH.si - 1);
  document.getElementById('cnext').onclick = () => chapStep(CH.si + 1);
  document.getElementById('cexit').onclick = () => chapExit();
  railbody.innerHTML = `<h3>${esc2(st.title)}</h3>
    <div class="prose">${st.html}</div>` +
    (st.cards || []).map(k => { const r = CTX_BY_KEY.get(k);
      return r ? card(r) : ''; }).join('');
  railbody.scrollTop = 0;
}

railIntro();
setGen(2, false);                               // open at the grandparents
apply();
</script>
"""

html = (HTML
        .replace("__DATA__", json.dumps(data, separators=(",", ":"), default=str))
        .replace("__WORLD__", json.dumps(world, separators=(",", ":")))
        .replace("__FIRST__", first)
        .replace("__GENS__", str(data["max_gen"]))
        .replace("__NANC__", str(n_anc))
        .replace("__NGROUND__", str(n_grounded))
        .replace("__NUNL__", str(len(unlinked)))
        .replace("__Y0__", str(min(years)))
        .replace("__Y1__", str(max(years))))

os.makedirs("out", exist_ok=True)
open("out/genmap.html", "w", encoding="utf-8").write(html)
print(f"wrote out/genmap.html ({os.path.getsize('out/genmap.html')//1024} KB)")
print(f"  {len(data['arcs'])} arcs, {len(data['stays'])} stays, "
      f"{len(data['gaps'])} gaps, {data['max_gen']} generations")

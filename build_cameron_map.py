#!/usr/bin/env python3
"""Build a compact, self-contained data file for the map on Cameron's website.

Reads the grounded ancestry JSON (people + migration arcs) and the light world
outline, clips both to the North-Atlantic region the family actually occupies,
projects everything to flat x/y, and writes one small JSON the web page embeds.

Output: /home/jic823/cameronYXE/familytree.json
"""
import json, math, pathlib

SRC   = pathlib.Path("/home/jic823/familytree")
OUT   = pathlib.Path("/home/jic823/cameronYXE/familytree.json")
LAT0  = 46.0                      # standard parallel: kills horizontal stretch
KX    = math.cos(math.radians(LAT0))

# The window we actually draw (lon/lat), with a little breathing room.
LON_MIN, LON_MAX = -128.0, 14.0
LAT_MIN, LAT_MAX =   30.0, 62.0

def project(lon, lat):
    """lon/lat degrees -> flat x/y. y grows downward for SVG."""
    return (lon * KX, -lat)

# Corners of the view, projected, so the page knows its own viewBox.
X0, Y0 = project(LON_MIN, LAT_MAX)   # top-left
X1, Y1 = project(LON_MAX, LAT_MIN)   # bottom-right

def in_view(lon, lat, pad=8):
    return (LON_MIN - pad <= lon <= LON_MAX + pad and
            LAT_MIN - pad <= lat <= LAT_MAX + pad)

# --- land outlines --------------------------------------------------------
world = json.load(open(SRC / "assets" / "world_light.geojson"))
land_paths = []
for feat in world["features"]:
    geom = feat["geometry"]
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    for poly in polys:
        ring = poly[0]                                   # exterior ring only
        if not any(in_view(lon, lat) for lon, lat in ring):
            continue                                     # ring wholly off-screen
        pts, last = [], None
        for lon, lat in ring:
            x, y = project(lon, lat)
            r = (round(x, 1), round(y, 1))
            if r != last:                                # drop repeated points
                pts.append(r); last = r
        if len(pts) < 3:
            continue
        d = "M" + " ".join(f"{x},{y}" for x, y in pts) + "Z"
        land_paths.append(d)

# --- people + migration arcs ---------------------------------------------
anc = json.load(open(SRC / "out" / "ancestry_cameron_clark_clifford_burns.json"))

def branch_of(p):
    return (p["branches"][0] if p.get("branches") else "")

people = []
for p in anc["people"]:
    b = p.get("birth") or {}
    if not b.get("lat"):
        continue
    x, y = project(b["lon"], b["lat"])
    people.append({
        "n": p["name"],
        "g": p["gen"],
        "b": branch_of(p),
        "x": round(x, 1), "y": round(y, 1),
        "yr": b.get("year"),
        "pl": b.get("label") or b.get("place_raw") or "",
    })

# arcs = a parent and child born in different places (a move happened)
arcs = []
for e in anc["arcs"]:
    fr, to = e.get("from"), e.get("to")
    if not (fr and to and fr.get("lat") and to.get("lat")):
        continue
    x1, y1 = project(fr["lon"], fr["lat"])
    x2, y2 = project(to["lon"], to["lat"])
    if abs(x1 - x2) < 0.05 and abs(y1 - y2) < 0.05:
        continue
    arcs.append({
        "g": e["gen"],
        "b": (e["branches"][0] if e.get("branches") else ""),
        "x1": round(x1, 1), "y1": round(y1, 1),
        "x2": round(x2, 1), "y2": round(y2, 1),
    })

data = {
    "view": {"x": round(X0, 1), "y": round(Y0, 1),
             "w": round(X1 - X0, 1), "h": round(Y1 - Y0, 1)},
    "maxGen": anc["max_gen"],
    "branches": anc["branches"],
    "land": land_paths,
    "people": people,
    "arcs": arcs,
}
OUT.write_text(json.dumps(data, separators=(",", ":")))
kb = OUT.stat().st_size / 1024
print(f"wrote {OUT}  ({kb:.0f} KB)")
print(f"  land rings: {len(land_paths)}   people: {len(people)}   arcs: {len(arcs)}")
print(f"  viewBox: {data['view']}")

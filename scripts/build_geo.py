"""Build site/localities.json: every Virginia county and independent city with
its map outline (pre-drawn SVG path), a forecast point and a closing threshold.

Run once (or whenever thresholds change):  python3 scripts/build_geo.py
Source outlines: us-atlas counties-10m (US Census cartographic boundaries).
"""
import json, math, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
topo = json.load(open(os.path.join(ROOT, "data", "counties-10m.json")))
sc, tr = topo["transform"]["scale"], topo["transform"]["translate"]

# Decode quantized, delta-encoded arcs to lon/lat.
arcs = []
for arc in topo["arcs"]:
    x = y = 0
    pts = []
    for dx, dy in arc:
        x += dx; y += dy
        pts.append((x * sc[0] + tr[0], y * sc[1] + tr[1]))
    arcs.append(pts)

def ring(idx):
    out = []
    for i in idx:
        pts = arcs[i] if i >= 0 else arcs[~i][::-1]
        out.extend(pts if not out else pts[1:])
    return out

# ---------------------------------------------------------------------------
# Closing thresholds.  T50 = inches of "effective" snow at which we estimate a
# 50% chance the division closes.  GUESSES informed by: Barkhorn/Vox (2015)
# map (about 0.5-1" southeast, 1" central, 3" north/mountains), Craft et al.
# (Univ. of Richmond, 2017: about 0.87 closures per winter day with >=0.5" of
# snow across 93 VA districts), and how often each area's districts close in
# news reports.  Rural mountain districts in the far southwest close often
# because of steep secondary bus routes, so they are not given a high bar.
# ---------------------------------------------------------------------------
REGIONS = {
    "Northern Virginia": (2.5, ["Arlington", "Alexandria", "Fairfax County", "Fairfax city",
        "Falls Church", "Loudoun", "Prince William", "Manassas", "Manassas Park"]),
    "Northern Piedmont": (2.0, ["Fauquier", "Stafford", "Fredericksburg", "Spotsylvania",
        "King George", "Culpeper", "Rappahannock", "Madison", "Orange", "Greene"]),
    "Shenandoah Valley & Highlands": (2.5, ["Frederick", "Winchester", "Clarke", "Warren",
        "Shenandoah", "Page", "Rockingham", "Harrisonburg", "Augusta", "Staunton",
        "Waynesboro", "Highland", "Bath", "Rockbridge", "Lexington", "Buena Vista",
        "Alleghany", "Covington"]),
    "Southwest Virginia": (2.0, ["Lee", "Scott", "Wise", "Norton", "Dickenson", "Buchanan",
        "Russell", "Tazewell", "Washington", "Bristol", "Smyth", "Grayson", "Wythe", "Bland",
        "Giles", "Pulaski", "Carroll", "Galax", "Floyd", "Montgomery", "Radford", "Craig"]),
    "Roanoke & Southern Blue Ridge": (1.75, ["Roanoke County", "Roanoke city", "Salem",
        "Botetourt", "Bedford", "Franklin County", "Patrick", "Henry", "Martinsville",
        "Lynchburg", "Amherst", "Campbell", "Nelson", "Albemarle", "Charlottesville"]),
    "Hampton Roads & Eastern Shore": (1.0, ["Virginia Beach", "Norfolk", "Chesapeake",
        "Portsmouth", "Suffolk", "Hampton", "Newport News", "Poquoson", "York",
        "Williamsburg", "James City", "Isle of Wight", "Franklin city", "Southampton",
        "Surry", "Gloucester", "Mathews", "Accomack", "Northampton"]),
    "Southside": (1.25, ["Pittsylvania", "Danville", "Halifax", "Mecklenburg", "Brunswick",
        "Greensville", "Emporia", "Lunenburg", "Charlotte", "Sussex", "Dinwiddie",
        "Prince Edward", "Nottoway", "Appomattox", "Buckingham", "Cumberland", "Amelia",
        "Petersburg", "Prince George", "Hopewell", "Colonial Heights"]),
    "Northern Neck & Middle Peninsula": (1.25, ["Westmoreland", "Northumberland",
        "Lancaster", "Richmond County", "Essex", "Middlesex", "King and Queen",
        "King William"]),
    "Richmond & Central": (1.5, ["Richmond city", "Henrico", "Chesterfield", "Hanover",
        "Goochland", "Powhatan", "New Kent", "Charles City", "Caroline", "Louisa",
        "Fluvanna"]),
}
# Localities whose students attend another division's schools.
SHARED = {
    "Fairfax City": "Students attend Fairfax County Public Schools.",
    "Williamsburg": "Shares Williamsburg-James City County Public Schools.",
    "James City County": "Shares Williamsburg-James City County Public Schools.",
    "Emporia": "Shares Greensville County Public Schools.",
}
CITY_BONUS = 1.15  # cities clear a compact road grid faster than rural counties (guess)

def key(name, fips):
    city = int(fips) >= 51500
    if name in ("Fairfax", "Franklin", "Richmond", "Roanoke"):
        return name + (" city" if city else " County")
    return name

lookup = {}
for region, (t50, names) in REGIONS.items():
    for n in names:
        lookup[n] = (region, t50)

geoms = [g for g in topo["objects"]["counties"]["geometries"] if g["id"].startswith("51")]
LAT0 = 37.9
kx = math.cos(math.radians(LAT0))
allpts = []
recs = []
for g in geoms:
    polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
    rings = [[ring(r) for r in poly] for poly in polys]
    recs.append((g, rings))
    for poly in rings:
        for r in poly:
            allpts.extend(r)

minx = min(p[0] for p in allpts) * kx; maxx = max(p[0] for p in allpts) * kx
miny = min(p[1] for p in allpts); maxy = max(p[1] for p in allpts)
W = 1000.0
s = W / (maxx - minx)
H = round((maxy - miny) * s)

def proj(p):
    return ((p[0] * kx - minx) * s, (maxy - p[1]) * s)

out = []
missing = []
for g, rings in recs:
    fips, name = g["id"], g["properties"]["name"]
    k = key(name, fips)
    if k not in lookup:
        missing.append(k); continue
    region, t50 = lookup[k]
    city = int(fips) >= 51500
    if city:
        t50 = round(t50 * CITY_BONUS, 2)
    d = []
    # area-weighted centroid of the largest polygon (forecast point)
    best = None
    for poly in rings:
        for j, r in enumerate(poly):
            xy = [proj(p) for p in r]
            d.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in xy) + "Z")
        r = poly[0]
        a = cx = cy = 0.0
        for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]):
            c = x1 * y2 - x2 * y1
            a += c; cx += (x1 + x2) * c; cy += (y1 + y2) * c
        if a and (best is None or abs(a) > abs(best[0])):
            best = (a, cx / (3 * a), cy / (3 * a))
    if best is None:  # degenerate outline: fall back to the mean of its points
        r = rings[0][0]
        best = (0, sum(p[0] for p in r) / len(r), sum(p[1] for p in r) / len(r))
    if k.endswith(" city"):
        label = k[:-5] + " City"
    elif not city and not k.endswith(" County"):
        label = k + " County"
    else:
        label = k
    out.append({"fips": fips, "name": label, "city": city, "region": region,
                "t50": t50, "note": SHARED.get(label, ""), "lat": round(best[2], 3), "lon": round(best[1], 3),
                "path": "".join(d)})

assert not missing, missing
out.sort(key=lambda r: r["name"].lower())
json.dump({"w": W, "h": H, "localities": out},
          open(os.path.join(ROOT, "site", "localities.json"), "w"), separators=(",", ":"))
print(len(out), "localities; map", W, "x", H)

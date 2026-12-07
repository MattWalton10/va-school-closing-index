"""Keep a short history of how each day's index changed from update to update,
so the page can show the trend for one county or city and one day.

    python3 scripts/trend.py update      # add the current site/data.json run
    python3 scripts/trend.py backfill    # rebuild from git history of site/data.json

site/trend.json:
  {"runs": ["2026-12-06T19:54-05:00", ...],
   "f": {fips: {"2026-12-08": {"s": first_run_index, "i": "0012", "d": "0100"}}}}
  "i" and "d" hold one character per run from "s" on: 0-9, "a" for 10, "." if missing.
Only school days from yesterday on, and runs from the last 10 days, are kept.
"""
import json, os, subprocess, sys
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "site", "data.json")
OUT = os.path.join(ROOT, "site", "trend.json")
KEEP_DAYS = 10


def empty():
    return {"runs": [], "f": {}}


def add_run(trend, data):
    if data.get("sample") or not data.get("generated"):
        return False
    gen = data["generated"]
    if gen in trend["runs"]:
        return False
    trend["runs"].append(gen)
    k = len(trend["runs"]) - 1
    for fips, cells in data.get("index", {}).items():
        per = trend["f"].setdefault(fips, {})
        for d, c in zip(data["days"], cells):
            if c is None:
                continue
            per.setdefault(d["date"], []).append([k, c.get("i", 0), c.get("d", 0)])
    return True


def prune(trend, today):
    """Drop old runs and past days, then renumber run indexes."""
    cut_run = (datetime.fromisoformat(trend["runs"][-1]) - timedelta(days=KEEP_DAYS)) if trend["runs"] else None
    order = sorted(range(len(trend["runs"])), key=lambda k: trend["runs"][k])
    keep = [k for k in order if cut_run is None or datetime.fromisoformat(trend["runs"][k]) >= cut_run]
    remap = {old: new for new, old in enumerate(keep)}
    first_day = (today - timedelta(days=1)).isoformat()
    out = {"runs": [trend["runs"][k] for k in keep], "f": {}}
    for fips, per in trend["f"].items():
        for day, pts in per.items():
            if day < first_day:
                continue
            pts = sorted(([remap[p[0]], p[1], p[2]] for p in pts if p[0] in remap), key=lambda p: p[0])
            if pts:
                out["f"].setdefault(fips, {})[day] = pts
    return out


def load():
    if os.path.exists(OUT):
        try:
            t = json.load(open(OUT))
            t["f"] = {f: {d: decode(c) for d, c in per.items()} for f, per in t["f"].items()}
            return t
        except Exception:
            pass
    return empty()


CH = "0123456789a"

def encode(pts):
    s, e = pts[0][0], pts[-1][0]
    by = {p[0]: p for p in pts}
    i = "".join(CH[by[k][1]] if k in by else "." for k in range(s, e + 1))
    d = "".join(CH[by[k][2]] if k in by else "." for k in range(s, e + 1))
    return {"s": s, "i": i, "d": d}

def decode(cell):
    out = []
    for n, (a, b) in enumerate(zip(cell["i"], cell["d"])):
        if a != ".":
            out.append([cell["s"] + n, CH.index(a), CH.index(b)])
    return out

def save(trend):
    packed = {"runs": trend["runs"], "f": {f: {d: encode(p) for d, p in per.items()} for f, per in trend["f"].items()}}
    json.dump(packed, open(OUT, "w"), separators=(",", ":"))


def today_ny():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/New_York")).date()


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "update"
    if cmd == "update":
        trend = load()
        add_run(trend, json.load(open(DATA)))
    elif cmd == "backfill":
        trend = empty()
        shas = subprocess.check_output(["git", "-C", ROOT, "log", "--reverse", "--format=%H", "--", "site/data.json"],
                                       text=True).split()
        for sha in shas:
            try:
                blob = subprocess.check_output(["git", "-C", ROOT, "show", f"{sha}:site/data.json"], text=True)
                add_run(trend, json.loads(blob))
            except Exception as e:
                print("skip", sha[:7], e, file=sys.stderr)
        add_run(trend, json.load(open(DATA)))
    else:
        sys.exit("usage: trend.py update|backfill")
    trend = prune(trend, today_ny())
    save(trend)
    print(f"trend.json: {len(trend['runs'])} runs, {len(trend['f'])} localities, {os.path.getsize(OUT)//1024} KB")


if __name__ == "__main__":
    main()

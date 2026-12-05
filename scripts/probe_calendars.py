"""One-off: guess aggregator pages for divisions not yet found."""
import urllib.request, re, json, time
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30)
    return r.read().decode("utf-8", "replace")
names = [l.strip() for l in open("probe/missing.txt") if l.strip()]
out = {}
for n in names:
    base = re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")
    short = re.sub(r"-(public-)?schools?$", "", base)
    variants = {base, short + "-public-schools", short + "-schools", short.replace("-county", "") + "-county-public-schools",
                short.replace("-city", "") + "-city-public-schools", short.replace("-city", "") + "-public-schools", short.replace("-city", "") + "-city-schools"}
    got = {}
    for v in sorted(variants):
        for u in (f"https://agendahero.com/page/va-{v}-2026-27", f"https://calendarstates.com/virginia/{v}/calendar.ics"):
            try:
                t = get(u)
                if "agendahero" in u and "<time" not in t: continue
                got[u] = t[:80000]
            except Exception:
                pass
            time.sleep(0.7)
    out[n] = got
    print(n, list(got))
json.dump(out, open("probe/guess.json", "w"))

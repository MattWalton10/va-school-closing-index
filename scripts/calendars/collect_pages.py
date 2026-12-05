"""One-off: collect 2026-27 Virginia school calendars from public aggregator pages."""
import urllib.request, re, json, os, time, html
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40)
    return r.read().decode("utf-8", "replace")
def locs(xml): return re.findall(r"<loc>([^<]+)</loc>", xml)
os.makedirs("probe", exist_ok=True)
# --- agendahero
ah = set()
todo, seen = ["https://agendahero.com/sitemap.xml"], set()
while todo:
    u = todo.pop()
    if u in seen: continue
    seen.add(u)
    try: x = get(u)
    except Exception as e: print("sitemap", u, e); continue
    for l in locs(x):
        if l.endswith(".xml"): todo.append(l)
        elif re.search(r"/page/va-[^/?]*2026-27", l): ah.add(l)
for p in ["https://agendahero.com/school-calendars-2026-2027"]:
    try: ah |= set(re.findall(r"https://agendahero\.com/page/va-[a-z0-9-]*2026-27", get(p)))
    except Exception as e: print(p, e)
print("agendahero VA pages", len(ah))
out = {}
for u in sorted(ah):
    try: h = get(u)
    except Exception as e: out[u] = {"error": repr(e)}; continue
    title = html.unescape((re.search(r"<title>(.*?)</title>", h, re.S) or [None, ""])[1])
    ev = []
    for m in re.finditer(r'<li><a [^>]*>(.*?)</a><p>(.*?)</p>', h, re.S):
        ts = re.findall(r'datetime="([^"]+)"', m.group(2))
        if ts: ev.append([html.unescape(re.sub("<[^>]+>", "", m.group(1))), ts[0], ts[-1]])
    out[u] = {"title": title, "events": ev}
    time.sleep(1.5)
json.dump(out, open("probe/agendahero.json", "w"), indent=0)
# --- calendarstates
cs = [l for l in locs(get("https://calendarstates.com/sitemap.xml")) if "/virginia/" in l and l.rstrip("/").count("/") == 4]
print("calendarstates VA pages", len(cs))
out = {}
for u in cs:
    try: h = get(u)
    except Exception as e: out[u] = "ERR " + repr(e); continue
    h = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", h)
    t = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", h)))
    out[u] = t[:20000]
    time.sleep(1.5)
json.dump(out, open("probe/calendarstates.json", "w"), indent=0)

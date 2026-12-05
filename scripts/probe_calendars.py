import urllib.request, re, json, sys, os, time, html
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30)
    return r.read().decode("utf-8", "replace")
out = {}
for u in ["https://calendarstates.com/robots.txt", "https://calendarstates.com/sitemap.xml", "https://calendarstates.com/sitemap_index.xml",
          "https://calendarstates.com/virginia/chesterfield-county-public-schools/", "https://agendahero.com/robots.txt",
          "https://agendahero.com/page/va-chesterfield-2026-27", "https://agendahero.com/sitemap.xml"]:
    try: out[u] = get(u)[:60000]
    except Exception as e: out[u] = "ERR " + repr(e)
    time.sleep(2)
os.makedirs("probe", exist_ok=True)
json.dump(out, open("probe/probe.json", "w"), indent=1)

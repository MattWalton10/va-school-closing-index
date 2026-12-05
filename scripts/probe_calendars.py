"""One-off: download calendar.ics for each Virginia calendarstates.com page."""
import urllib.request, re, json, os, time
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40)
    return r.read().decode("utf-8", "replace")
pages = json.load(open("probe/calendarstates.json"))
out = {}
for u in pages:
    try: out[u] = get(u + "calendar.ics")
    except Exception as e: out[u] = "ERR " + repr(e)
    time.sleep(1.5)
json.dump(out, open("probe/calendarstates_ics.json", "w"), indent=0)

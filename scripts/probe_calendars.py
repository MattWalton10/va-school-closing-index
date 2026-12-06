"""One-off: look at autocaldata.com's Virginia calendars."""
import json, re, time, urllib.request
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40)
    return r.read().decode("utf-8", "replace")
out = {}
for u in ["https://autocaldata.com/robots.txt", "https://autocaldata.com/calendars/us/virginia",
          "https://autocaldata.com/calendars/us/virginia/augusta-county-public-schools"]:
    try: out[u] = get(u)
    except Exception as e: out[u] = "ERR " + repr(e)
    time.sleep(2)
json.dump(out, open("probe/autocal.json", "w"))

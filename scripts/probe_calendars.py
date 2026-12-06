"""One-off: event lists from autocaldata.com for divisions not covered elsewhere."""
import json, re, time, urllib.request
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40)
    return r.read().decode("utf-8", "replace")
out = {}
for s in ["augusta-county-public-schools", "manassas-city-public-schools", "shenandoah-county-public-schools",
          "wise-county-public-schools", "portsmouth-city-public-schools"]:
    try:
        a = get("https://autocaldata.com/calendars/us/virginia/" + s)
        j = json.loads(re.search(r'__NEXT_DATA__" type="application/json">(.*?)</script>', a, re.S).group(1))
        pp = j["props"]["pageProps"]
        out[s] = {"name": pp["district"]["name"], "synced": pp.get("feedLastSyncedAt"),
                  "events": [[e["starts_at"], e["ends_at"], e["title"], e["type"]] for e in pp["events"]]}
    except Exception as e:
        out[s] = {"error": repr(e)}
    time.sleep(2)
json.dump(out, open("probe/autocal_events.json", "w"))

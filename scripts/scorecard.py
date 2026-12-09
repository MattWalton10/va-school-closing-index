"""Report card: how well the index matched what schools actually did.

    python3 scripts/scorecard.py forecast   # after each forecast run: save its numbers
    python3 scripts/scorecard.py outcomes   # after each hourly closings check: save what happened
Both also rebuild site/report.json, which the page shows.

Saved in data/history/:
  forecasts.json  {date: {lead: {fips: [closing index, delay index]}}}
                  lead = days ahead (1 = the day before; the last run that day wins, so the 9 PM one).
  outcomes.json   {date: {fips: "closed" | "delay" | "early" | "virtual" | "open"}}
                  "open" is only recorded where the division's site was readable and showed no notice,
                  or where someone entered "open" in data/status_overrides.csv.
Days off (weekends, breaks) are never graded.  Only "storm days" count: a school day when some
forecast reached 3 or higher, or some division closed or delayed.
"""
import csv, json, os, sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo("America/New_York")
HIST = os.path.join(ROOT, "data", "history")
LEADS = ("0", "1", "2", "3")
SEVERITY = {"closed": 4, "virtual": 3, "delay": 2, "early": 1, "open": 0}
STORM_AT = 3

def _load(name):
    p = os.path.join(HIST, name)
    return json.load(open(p)) if os.path.exists(p) else {}

def _save(name, obj):
    os.makedirs(HIST, exist_ok=True)
    json.dump(obj, open(os.path.join(HIST, name), "w"), separators=(",", ":"), sort_keys=True)

def record_forecast(data, forecasts):
    """Add one forecast run (site/data.json) to the saved forecasts."""
    if data.get("sample"):
        return forecasts
    run_day = datetime.fromisoformat(data["generated"]).astimezone(TZ).date()
    for k, d in enumerate(data["days"]):
        if d["weekend"]:
            continue
        lead = (date.fromisoformat(d["date"]) - run_day).days
        if str(lead) not in LEADS:
            continue
        row = {}
        for fips, vals in data["index"].items():
            v = vals[k] if k < len(vals) else None
            if v and not v.get("off"):
                row[fips] = [v["i"], v["d"]]
        forecasts.setdefault(d["date"], {})[str(lead)] = row
    return forecasts

def record_outcomes(status, overrides, outcomes):
    """Today's outcome for each locality from the closings check, plus every hand entry."""
    if status and status.get("today"):
        today = status["today"]
        day = {f: "open" for f in status.get("read", [])}
        for fips, reps in status.get("reports", {}).items():
            for r in reps:
                if r["date"] == today and r["status"] in SEVERITY:
                    if SEVERITY[r["status"]] >= SEVERITY.get(day.get(fips), -1) or day.get(fips) == "open":
                        day[fips] = r["status"]
        if date.fromisoformat(today).weekday() < 5:
            old = outcomes.get(today, {})
            # a closing seen earlier in the day stays, even if the notice is later taken down
            for f, st in old.items():
                if SEVERITY.get(st, 0) > SEVERITY.get(day.get(f), -1):
                    day[f] = st
            outcomes[today] = day
    for row in overrides:   # hand entries win, for any date
        d, f, st = row["date"].strip(), row["fips"].strip(), row["status"].strip().lower()
        if d and f and st in SEVERITY:
            outcomes.setdefault(d, {})[f] = st
    return outcomes

def load_overrides():
    p = os.path.join(ROOT, "data", "status_overrides.csv")
    return list(csv.DictReader(open(p, newline=""))) if os.path.exists(p) else []

def build_report(forecasts, outcomes, today, names=None):
    names = names or {}
    storm_days, buckets = [], [{"lo": lo, "hi": hi, "n": 0, "closed": 0} for lo, hi in ((0, 2), (3, 4), (5, 6), (7, 8), (9, 10))]
    said7 = closed7 = closings = caught = 0
    missed, by_lead = [], {l: {"n": 0, "hit": 0} for l in ("1", "2", "3")}
    for d in sorted(set(forecasts) | set(outcomes)):
        if d >= today:
            continue
        fc, oc = forecasts.get(d, {}), outcomes.get(d, {})
        f1 = fc.get("1") or fc.get("0") or {}
        if not (any(v[0] >= STORM_AT for v in f1.values()) or any(s in ("closed", "delay") for s in oc.values())):
            continue
        day = {"date": d, "graded": 0, "closed": 0, "delay": 0, "top": None}
        for fips, st in oc.items():
            if fips not in f1:
                continue      # no forecast, or a day off there
            i = f1[fips][0]
            shut = st in ("closed", "virtual")
            day["graded"] += 1
            day["closed"] += shut
            day["delay"] += st == "delay"
            if not day["top"] or i > day["top"][1]:
                day["top"] = [names.get(fips, fips), i]
            for b in buckets:
                if b["lo"] <= i <= b["hi"]:
                    b["n"] += 1; b["closed"] += shut
            if i >= 7:
                said7 += 1; closed7 += shut
            if shut:
                closings += 1
                caught += i >= 5
                if i <= 3:
                    missed.append({"date": d, "name": names.get(fips, fips), "i": i})
            for l in by_lead:
                v = fc.get(l, {}).get(fips)
                if v and (shut or v[0] >= 5):
                    by_lead[l]["n"] += 1
                    by_lead[l]["hit"] += shut == (v[0] >= 5)
        if day["graded"]:
            storm_days.append(day)
    return {"updated": datetime.now(TZ).isoformat(timespec="minutes"),
            "tracking_since": min(list(forecasts) + list(outcomes)) if (forecasts or outcomes) else today,
            "storm_days": storm_days[::-1], "buckets": buckets,
            "said7": said7, "closed7": closed7, "closings": closings, "caught": caught,
            "missed": missed[-12:][::-1], "by_lead": by_lead}

def main():
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    forecasts, outcomes = _load("forecasts.json"), _load("outcomes.json")
    if what == "forecast":
        forecasts = record_forecast(json.load(open(os.path.join(ROOT, "site", "data.json"))), forecasts)
        _save("forecasts.json", forecasts)
    elif what == "outcomes":
        sp = os.path.join(ROOT, "site", "status.json")
        status = json.load(open(sp)) if os.path.exists(sp) else None
        outcomes = record_outcomes(status, load_overrides(), outcomes)
        _save("outcomes.json", outcomes)
    geo = json.load(open(os.path.join(ROOT, "site", "localities.json")))
    names = {l["fips"]: l["name"] for l in geo["localities"]}
    report = build_report(forecasts, outcomes, datetime.now(TZ).date().isoformat(), names)
    json.dump(report, open(os.path.join(ROOT, "site", "report.json"), "w"), separators=(",", ":"))
    print(f"report: {len(report['storm_days'])} storm day(s) graded")

if __name__ == "__main__":
    main()

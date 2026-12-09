"""Timing for the 5 AM / 11 AM / 4 PM / 9 PM forecast runs (Eastern).

GitHub starts scheduled jobs late by an unpredictable 0-60 minutes, so update.yml is
scheduled twice per slot (about 75 and 45 minutes early).  Each run:
    python3 scripts/slot.py wait    # sleeps until 15 minutes before the slot, if early
    python3 scripts/slot.py check   # prints skip=true if this slot's forecast is already out
so the numbers land just before 5, 11, 4 and 9, and only once.
"""
import json, os, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
SLOTS = (5, 11, 16, 21)
LEAD = timedelta(minutes=15)     # a run takes about 8-12 minutes (the ensemble is a big download)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def target(now):
    """The slot this run is for: the next one, or one that passed less than an hour ago."""
    for day in (now.date(), now.date() + timedelta(days=1)):
        for h in SLOTS:
            t = datetime(day.year, day.month, day.day, h, tzinfo=TZ)
            if now < t + timedelta(hours=1):
                return t

def already_done(now, data):
    t = target(now)
    try:
        gen = datetime.fromisoformat(data["generated"])
    except Exception:
        return False
    return gen >= t - timedelta(minutes=45) and not data.get("sample")

def main():
    now = datetime.now(TZ)
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "wait":
        start = target(now) - LEAD
        secs = (start - now).total_seconds()
        print(f"slot {target(now):%a %-I %p}; waiting {max(0, secs) / 60:.0f} min")
        if secs > 0:
            time.sleep(secs)
    elif what == "check":
        data = json.load(open(os.path.join(ROOT, "site", "data.json")))
        skip = already_done(now, data)
        print(f"slot {target(now):%a %-I %p}; last forecast {data.get('generated')}; skip={str(skip).lower()}")
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            open(out, "a").write(f"skip={str(skip).lower()}\n")

if __name__ == "__main__":
    main()

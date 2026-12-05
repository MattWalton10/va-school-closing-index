"""Hourly check for same-day closings and delays.  Writes site/status.json.

Two inputs:
  1. Each school division's own home page (data/divisions.json).  The page text
     is scanned for weather closing / delay notices that mention today or
     tomorrow.  This is automatic and imperfect: sites that load alerts with
     JavaScript or word them oddly can be missed, so every automatic report
     links to the page it came from.
  2. data/status_overrides.csv, edited by hand on GitHub.  A row here always
     wins over the automatic scan (use status "open" to clear a wrong report).

    python3 scripts/check_status.py            # live
    python3 scripts/check_status.py --verbose  # also print each site's title
"""
import csv, html, json, os, re, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; va-school-closing-index/1.0; +https://mattwalton10.github.io/va-school-closing-index/)"

def fetch_one(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read(3_000_000)
        return r.geturl(), raw.decode(r.headers.get_content_charset() or "utf-8", "replace")

def fetch(urls):
    """Try each listed address for a division in turn.  A site that refuses
    automated readers (HTTP 403) is respected and reported as unreachable."""
    err = None
    for url in ([urls] if isinstance(urls, str) else urls):
        try:
            return fetch_one(url)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise
            err = e
        except Exception as e:
            err = e
    raise err

def page_text(doc):
    title = re.search(r"<title[^>]*>(.*?)</title>", doc, re.S | re.I)
    doc = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", doc, flags=re.S | re.I)
    # keep alert text that some sites put in attributes
    doc = re.sub(r'(?:aria-label|data-alert[-\w]*|title)="([^"]{12,400})"', r" \1 ", doc)
    text = html.unescape(re.sub(r"<[^>]+>", " ", doc))
    return (html.unescape(title.group(1)).strip() if title else ""), re.sub(r"\s+", " ", text)

CLOSED = re.compile(r"(?:schools?|offices?|all \w+ schools|division)[^.]{0,40}\b(?:are|will be|is|remain)\s+closed\b"
                    r"|\bclosed (?:today|tomorrow|on (?:mon|tues|wednes|thurs|fri)day)\b"
                    r"|\bno school\b|\bschools? closed\b|\bclosed for (?:students|inclement weather|weather)\b"
                    r"|\bschool is cancell?ed\b|\bclasses (?:are )?cancell?ed\b", re.I)
DELAY = re.compile(r"\b(?:one|two|three|1|2|3|90)[- ](?:hour|minute)s?[- ]delay(?:ed)?\b|\bdelayed (?:opening|start)\b"
                   r"|\blate (?:start|opening)\b|\bopening (?:\w+ )?(?:hours? )?late\b", re.I)
EARLY = re.compile(r"\bearly (?:dismissal|release)\b|\bdismiss(?:ing|ed)? early\b|\bclos(?:e|ing) early\b", re.I)
VIRTUAL = re.compile(r"\b(?:unscheduled )?remote learning day\b|\bvirtual (?:learning )?day\b|\binclement weather (?:remote|virtual)\b", re.I)
WEATHER = re.compile(r"\b(?:weather|snow|ice|icy|winter|road(?:way)?s?|storm|freezing|sleet|cold)\b", re.I)
NOT_WEATHER = re.compile(r"\b(?:break|holiday|thanksgiving|christmas|teacher workday|professional development|election|graduation)\b", re.I)

def day_words(d):
    return [d.strftime("%A").lower(), f"{d.strftime('%B').lower()} {d.day}", f"{d.strftime('%b').lower()}. {d.day}",
            f"{d.strftime('%b').lower()} {d.day}", f"{d.month}/{d.day}", f"{d.month}-{d.day}"]

MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
ANY_DATE = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
                      r"|\b(?:" + MONTHS + r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.? \d{1,2}\b"
                      r"|\b\d{1,2}/\d{1,2}\b")

def which_day(near, today, tomorrow):
    """today / tomorrow / None (about another day or no day named)."""
    dates = [x.group(0).replace(".", "") for x in ANY_DATE.finditer(near)]
    # a month-and-day date is more specific than a weekday, so it decides
    exact = [x for x in dates if re.search(r"\d", x)]
    if exact:
        dates = exact
    if dates:
        tw = [w.replace(".", "") for w in day_words(today)]
        mw = [w.replace(".", "") for w in day_words(tomorrow)]
        if any(x in tw for x in dates):
            return today
        if any(x in mw for x in dates):
            return tomorrow
        return None
    if re.search(r"\btoday\b|\btonight\b|\bthis morning\b", near):
        return today
    if re.search(r"\btomorrow\b", near):
        return tomorrow
    return None

def scan(text, today, now):
    """Return [(date, status, snippet)] for notices that mention today/tomorrow.
    If a specific weekday or date is named close to the notice it must be
    today's or tomorrow's; a bare 'today'/'tomorrow' only counts close by."""
    low = text.lower()
    tomorrow = today + timedelta(days=1)
    found = []
    for status, rx in (("closed", CLOSED), ("delay", DELAY), ("early", EARLY), ("virtual", VIRTUAL)):
        for m in rx.finditer(low):
            a, b = max(0, m.start() - 220), min(len(low), m.end() + 220)
            win = low[a:b]
            if not WEATHER.search(win) or NOT_WEATHER.search(win):
                continue
            when = which_day(low[max(0, m.start() - 80):m.end() + 80], today, tomorrow)
            if when is None:
                continue
            snip = text[max(0, m.start() - 90):m.end() + 90].strip()
            found.append((when, status, snip))
    # one status per day: closed beats virtual beats delay beats early
    rank = {"closed": 3, "virtual": 2, "delay": 1, "early": 0}
    best = {}
    for when, status, snip in found:
        if when not in best or rank[status] > rank[best[when][0]]:
            best[when] = (status, snip)
    return [(w, s, sn) for w, (s, sn) in best.items()]

def check_site(args):
    url, today, now = args
    try:
        final, doc = fetch(url)
        title, text = page_text(doc)
        return url, {"ok": True, "final": final, "title": title[:90], "hits": scan(text, today, now)}
    except Exception as e:
        return url, {"ok": False, "error": str(e)[:120]}

def load_overrides(today):
    path = os.path.join(ROOT, "data", "status_overrides.csv")
    rows = []
    if os.path.exists(path):
        for r in csv.DictReader(open(path, newline="")):
            if (r.get("date") or "").strip() in (today.isoformat(), (today + timedelta(days=1)).isoformat()):
                rows.append(r)
    return rows

def main():
    verbose = "--verbose" in sys.argv
    now = datetime.now(TZ)
    today = now.date()
    divisions = json.load(open(os.path.join(ROOT, "data", "divisions.json")))
    key = lambda u: u if isinstance(u, str) else tuple(u)
    urls = sorted({key(u) for _, u in divisions.values()}, key=str)
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = dict(ex.map(check_site, [(u, today, now) for u in urls]))

    reports = {}
    for fips, (name, url) in divisions.items():
        r = results[key(url)]
        for when, status, snip in r.get("hits", []):
            reports.setdefault(fips, []).append({"date": when.isoformat(), "status": status, "division": name,
                                                 "detail": snip[:220], "source": r.get("final", ""), "how": "auto"})
    for row in load_overrides(today):
        fips = row["fips"].strip()
        lst = [x for x in reports.get(fips, []) if x["date"] != row["date"].strip()]
        if row["status"].strip().lower() != "open":
            lst.append({"date": row["date"].strip(), "status": row["status"].strip().lower(),
                        "division": divisions.get(fips, ["", ""])[0], "detail": (row.get("detail") or "").strip(),
                        "source": (row.get("source_url") or "").strip(), "how": "manual"})
        reports[fips] = lst
        if not lst:
            reports.pop(fips)

    failed = [u for u in urls if not results[u]["ok"]]
    for u in urls:
        r = results[u]
        if verbose or not r["ok"]:
            print(("OK  " if r["ok"] else "FAIL"), u if isinstance(u, str) else " or ".join(u), "|", r.get("title") or r.get("error"), "|", r.get("final", ""))
    for f, lst in sorted(reports.items()):
        for x in lst:
            print("REPORT", f, x["date"], x["status"], x["how"], "|", x["detail"][:140])
    out = {"checked": now.isoformat(timespec="minutes"), "today": today.isoformat(),
           "sites": len(urls), "sites_failed": len(failed), "reports": reports}
    json.dump(out, open(os.path.join(ROOT, "site", "status.json"), "w"), separators=(",", ":"))
    print(f"checked {len(urls)} division sites, {len(failed)} unreachable, {sum(len(v) for v in reports.values())} reports")

if __name__ == "__main__":
    main()

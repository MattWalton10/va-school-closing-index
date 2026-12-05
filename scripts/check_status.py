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
import csv, html, json, os, re, sys, time, urllib.request, urllib.error, urllib.robotparser
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; va-school-closing-index/1.0; +https://mattwalton10.github.io/va-school-closing-index/)"

_robots = {}

class Blocked(Exception):
    pass

def allowed(url):
    """Respect each site's robots.txt (a site that hides it with 401/403 counts as 'no')."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                rp.parse(r.read(500_000).decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                rp.disallow_all = True
            else:
                rp.allow_all = True
        except Exception:
            rp.allow_all = True
        _robots[base] = rp
    return _robots[base].can_fetch("va-school-closing-index", url)

def fetch_one(url):
    if not allowed(url):
        raise Blocked("robots.txt asks automated readers not to read this page")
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
        except Blocked:
            raise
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

FEED_PATHS = ["/rss", "/feed", "/rss.xml", "/feed.xml", "/news/rss", "/rss.aspx", "/news.rss",
              "/aboutUs/pressRoom/news/rss.aspx", "/apps/news/rss", "/fs/pages/rss"]

def feed_text(doc):
    """Text of the newest items of an RSS/Atom feed (only recent items matter)."""
    items = re.findall(r"<(item|entry)\b.*?</\1>", doc, re.S | re.I)[:15] or [doc]
    out = []
    for it in items:
        it = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", it, flags=re.S)
        out.append(page_text(html.unescape(it))[1])
    return " | ".join(out)

def looks_like_feed(doc):
    return bool(re.search(r"<(rss|feed|rdf:RDF)\b", doc[:3000], re.I))

def check_site(args):
    url, today, now = args
    try:
        final, doc = fetch(url)
        title, text = page_text(doc)
        if looks_like_feed(doc):
            text = feed_text(doc)
        return url, {"ok": True, "final": final, "title": title[:90], "hits": scan(text, today, now)}
    except Exception as e:
        return url, {"ok": False, "error": str(e)[:120]}

def probe_feeds(url):
    """Find a readable news/alert feed on a division site whose home page is blocked."""
    first = url if isinstance(url, str) else url[0]
    p = urlsplit(first)
    found = []
    for path in FEED_PATHS:
        u = f"{p.scheme}://{p.netloc}{path}"
        try:
            final, doc = fetch_one(u)
            if looks_like_feed(doc):
                found.append(final)
                break
        except Exception:
            pass
        time.sleep(1)
    return found

def load_overrides(today):
    path = os.path.join(ROOT, "data", "status_overrides.csv")
    rows = []
    if os.path.exists(path):
        for r in csv.DictReader(open(path, newline="")):
            if (r.get("date") or "").strip() in (today.isoformat(), (today + timedelta(days=1)).isoformat()):
                rows.append(r)
    return rows

# ---------------------------------------------------------- news feeds --
from email.utils import parsedate_to_datetime

def feed_items(doc):
    """(title+summary text, link, published datetime or None) for each item."""
    out = []
    for m in re.finditer(r"<(item|entry)\b.*?</\1>", doc, re.S | re.I):
        it = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(0), flags=re.S)
        title = re.search(r"<title[^>]*>(.*?)</title>", it, re.S | re.I)
        desc = re.search(r"<(description|summary|content:encoded|content)[^>]*>(.*?)</\1>", it, re.S | re.I)
        link = re.search(r"<link[^>]*>(.*?)</link>", it, re.S | re.I) or re.search(r'<link[^>]*href="([^"]+)"', it, re.I)
        date = re.search(r"<(pubDate|published|updated|dc:date)[^>]*>(.*?)</\1>", it, re.S | re.I)
        when = None
        if date:
            try:
                when = parsedate_to_datetime(date.group(2).strip())
            except Exception:
                try:
                    when = datetime.fromisoformat(date.group(2).strip().replace("Z", "+00:00"))
                except Exception:
                    when = None
        text = page_text(html.unescape((title.group(1) if title else "") + ". " + (desc.group(2) if desc else "")))[1]
        out.append((text, html.unescape(link.group(1).strip()) if link else "", when))
    return out

def base_names(locality, division):
    """Words a news story would use for this division, e.g. 'Virginia Beach'."""
    names = {re.sub(r" (County|City)$", "", locality).strip()}
    names.add(re.sub(r" (County |City )?(Public )?Schools?( Division)?$", "", division).strip())
    return {n for n in names if len(n) >= 4}

def news_reports(alerts, names, divisions, today, now):
    """Look through regional news feeds for the divisions in `alerts`."""
    path = os.path.join(ROOT, "data", "news_feeds.json")
    if not alerts or not os.path.exists(path):
        return {}
    feeds = json.load(open(path))["feeds"]
    items = []
    for u in feeds:
        try:
            _, doc = fetch_one(u)
            items += [x for x in feed_items(doc) if x[2] is None or now - x[2] < timedelta(hours=36)]
        except Exception as e:
            print("news feed unreadable:", u, str(e)[:80])
        time.sleep(1)
    print(f"read {len(items)} recent news items from {len(feeds)} feeds")
    found = {}
    for a in alerts:
        want = date_from_iso(a["date"])
        words = base_names(names.get(a["fips"], ""), a["division"])
        for text, link, _ in items:
            low = text.lower()
            for w in words:
                for m in re.finditer(r"\b" + re.escape(w.lower()) + r"\b", low):
                    near = text[max(0, m.start() - 160):m.end() + 160]
                    hits = [h for h in scan(near, today, now) if h[0] == want]
                    if hits:
                        found.setdefault(a["fips"], (want, hits[0][1], hits[0][2], link))
                        break
    return found

def date_from_iso(s):
    return datetime.fromisoformat(s).date()

# ------------------------------------------------------------- alerts --
ALERT_AT = 5          # Matt's rule: only alert when the closing index is above 4

def unread_alerts(divisions, results, key, feeds, feed_results, today):
    """Divisions we could not read at all, where the index is 5+ for today or tomorrow."""
    path = os.path.join(ROOT, "site", "data.json")
    if not os.path.exists(path):
        return []
    data = json.load(open(path))
    want = {today.isoformat(), (today + timedelta(days=1)).isoformat()}
    out = []
    for fips, (name, url) in divisions.items():
        if results[key(url)]["ok"] or any(feed_results.get(f, {}).get("ok") for f in feeds.get(fips, [])):
            continue
        for d, v in zip(data["days"], data["index"].get(fips, [])):
            if d["date"] in want and v and not d["weekend"] and not v.get("off") and v["i"] >= ALERT_AT:
                out.append({"fips": fips, "division": name, "date": d["date"], "label": d["label"],
                            "index": v["i"], "url": url if isinstance(url, str) else url[0]})
    return out

def gh(method, path, body=None):
    req = urllib.request.Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + path,
                                 data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                                          "Accept": "application/vnd.github+json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def notify(alerts, today, names, test=False):
    """One GitHub issue per school day; GitHub emails the repository owner.
    New divisions on an existing day are added as a comment (which also emails)."""
    if not os.environ.get("GITHUB_TOKEN") or not os.environ.get("GITHUB_REPOSITORY"):
        print("alerts (no GitHub token, not sent):", alerts)
        return
    owner = os.environ["GITHUB_REPOSITORY"].split("/")[0]
    open_issues = gh("GET", "/issues?state=open&per_page=100")
    mine = {i["title"]: i for i in open_issues if i["title"].startswith(("Check closings:", "TEST Check closings:"))}
    # close issues for days that have passed
    for t, i in mine.items():
        m = re.search(r"(\d{4}-\d{2}-\d{2})", t)
        if m and m.group(1) < today.isoformat():
            gh("PATCH", f"/issues/{i['number']}", {"state": "closed"})
    by_day = {}
    for a in alerts:
        by_day.setdefault((a["date"], a["label"]), []).append(a)
    edit = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/edit/main/data/status_overrides.csv"
    for (date_, label), lst in sorted(by_day.items()):
        title = ("TEST " if test else "") + f"Check closings: {label} ({date_})"
        lines = [f"- [ ] **{a['division']}** ({names.get(a['fips'], a['fips'])}, code {a['fips']}): closing index "
                 f"**{a['index']}**. Check {a['url']}" for a in lst]
        if title not in mine:
            body = (f"@{owner} these school divisions block automated readers and the closing index is "
                    f"{ALERT_AT} or higher for {label}. Please check them and add any closing or delay to the "
                    f"[corrections file]({edit}) as `fips,date,status,detail,source_url` "
                    f"(for example `{lst[0]['fips']},{date_},closed,Closed for snow,{lst[0]['url']}`).\n\n"
                    + "\n".join(lines) + ("\n\n_This is a test of the alert. Nothing needs doing._" if test else ""))
            gh("POST", "/issues", {"title": title, "body": body})
            print("opened issue:", title)
        else:
            issue = mine[title]
            new = [l for a, l in zip(lst, lines) if f"code {a['fips']})" not in (issue.get("body") or "")]
            if new:
                gh("PATCH", f"/issues/{issue['number']}", {"body": (issue.get("body") or "") + "\n" + "\n".join(new)})
                gh("POST", f"/issues/{issue['number']}/comments", {"body": f"@{owner} more divisions to check:\n" + "\n".join(new)})
                print("updated issue:", title)

def main():
    verbose = "--verbose" in sys.argv
    now = datetime.now(TZ)
    today = now.date()
    divisions = json.load(open(os.path.join(ROOT, "data", "divisions.json")))
    fpath = os.path.join(ROOT, "data", "feeds.json")
    feeds = json.load(open(fpath)) if os.path.exists(fpath) else {}
    key = lambda u: u if isinstance(u, str) else tuple(u)
    urls = sorted({key(u) for _, u in divisions.values()}, key=str)
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = dict(ex.map(check_site, [(u, today, now) for u in urls]))
        feed_urls = sorted({f for lst in feeds.values() for f in lst})
        feed_results = dict(ex.map(check_site, [(u, today, now) for u in feed_urls]))

    if "--probe-feeds" in sys.argv:
        for u in json.load(open(os.path.join(ROOT, "data", "news_feeds.json")))["feeds"]:
            try:
                _, doc = fetch_one(u)
                print("NEWS OK  ", len(feed_items(doc)), "items", u)
            except Exception as e:
                print("NEWS FAIL", u, str(e)[:80])
        found = {}
        for fips, (name, url) in divisions.items():
            if not results[key(url)]["ok"]:
                f = probe_feeds(url)
                print("PROBE", fips, name, "->", f or "no readable feed")
                if f:
                    found[fips] = f
        json.dump(found, open(fpath, "w"), indent=1)
        feeds = found
        with ThreadPoolExecutor(max_workers=8) as ex:
            feed_results = dict(ex.map(check_site, [(u, today, now) for u in sorted({f for l in feeds.values() for f in l})]))

    reports = {}
    for fips, (name, url) in divisions.items():
        hits = [(h, results[key(url)]) for h in results[key(url)].get("hits", [])]
        for f in feeds.get(fips, []):
            hits += [(h, feed_results[f]) for h in feed_results.get(f, {}).get("hits", [])]
        seen = set()
        for (when, status, snip), r in hits:
            if when in seen:
                continue
            seen.add(when)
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
    geo = json.load(open(os.path.join(ROOT, "site", "localities.json")))
    names = {l["fips"]: l["name"] for l in geo["localities"]}
    alerts = unread_alerts(divisions, results, key, feeds, feed_results, today)
    test = "--test-alert" in sys.argv
    if test and not alerts:
        blocked = [f for f, (n, u) in divisions.items() if not results[key(u)]["ok"]]
        if blocked:
            n, u = divisions[blocked[0]]
            alerts = [{"fips": blocked[0], "division": n, "date": today.isoformat(), "label": today.strftime("%a %b %-d"),
                       "index": 7, "url": u if isinstance(u, str) else u[0]}]
    news = news_reports(alerts, names, divisions, today, now)
    for fips, (when, st, snip, link) in news.items():
        if any(x["date"] == when.isoformat() for x in reports.get(fips, [])):
            continue   # a hand entry or the division's own site already says
        reports.setdefault(fips, []).append({"date": when.isoformat(), "status": st, "division": divisions[fips][0],
                                             "detail": snip[:220], "source": link, "how": "news"})
        print("REPORT", fips, when, st, "news |", snip[:140])
    alerts = [a for a in alerts if not any(x["date"] == a["date"] for x in reports.get(a["fips"], []))]
    print(f"{len(alerts)} alert(s) for unreadable divisions at index {ALERT_AT}+")
    try:
        notify(alerts, today, names, test)
    except Exception as e:
        print("could not send alert:", e, file=sys.stderr)
    out = {"checked": now.isoformat(timespec="minutes"), "today": today.isoformat(),
           "sites": len(urls), "sites_failed": len(failed), "reports": reports,
           # localities whose division site could be read this hour: no notice there means "open"
           "read": sorted(f for f, (n, u) in divisions.items() if results[key(u)]["ok"])}
    json.dump(out, open(os.path.join(ROOT, "site", "status.json"), "w"), separators=(",", ":"))
    print(f"checked {len(urls)} division sites, {len(failed)} unreachable, {sum(len(v) for v in reports.values())} reports")

if __name__ == "__main__":
    main()

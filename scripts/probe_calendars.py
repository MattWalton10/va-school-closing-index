"""One-off: download official calendars (PDF directly, or the PDF linked from a calendar page) and render them."""
import html, json, os, re, subprocess, time, urllib.request
from urllib.parse import urljoin
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
os.makedirs("probe/img", exist_ok=True)
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60)
    return r.read(), r.geturl()
def render(k, b):
    open("/tmp/x.pdf", "wb").write(b)
    subprocess.run(["pdftoppm", "-r", "100", "-png", "-f", "1", "-l", "2", "/tmp/x.pdf", f"probe/img/{k}"], check=True)
log = {}
for k, u in json.load(open("probe/pdf_urls.json")).items():
    try:
        b, final = get(u)
        if b[:4] == b"%PDF":
            render(k, b); log[k] = final; print(k, "pdf"); continue
        doc = b.decode("utf-8", "replace")
        links = []
        for m in re.finditer(r'href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S | re.I):
            href = urljoin(final, html.unescape(m.group(1))); text = re.sub("<[^>]+>", " ", m.group(2))
            if re.search(r"\.pdf|aptg\.co|drive\.google|files-backend|edl\.io|/uploaded_file/", href, re.I) and re.search(r"calendar|26|27", href + text, re.I):
                links.append(href)
        links += [html.unescape(x) for x in re.findall(r'(https://[^"\'\s<>]+\.pdf)', doc)]
        links = sorted(set(links), key=lambda x: (not re.search(r"2026|26-27|2627|26_27|26%20", x), x))
        log[k] = {"page": final, "links": links[:10]}
        n = 0
        for l in links[:6]:
            l2 = l
            m = re.search(r"drive\.google\.com/file/d/([^/]+)", l)
            if m: l2 = "https://drive.google.com/uc?export=download&id=" + m.group(1)
            try:
                b2, f2 = get(l2)
                if b2[:4] == b"%PDF":
                    render(f"{k}{n}", b2); n += 1; print(k, "linked pdf", f2[-80:])
            except Exception as e:
                print(k, "link fail", l2[-60:], e)
            if n >= 2: break
            time.sleep(1)
        if not n: print(k, "no pdf found", links[:5])
    except Exception as e:
        log[k] = "ERR " + repr(e); print(k, "ERR", e)
    time.sleep(1)
json.dump(log, open("probe/img/log.json", "w"), indent=1)

# raw look at pages that show the calendar in an embedded viewer
out = {}
for k, u in {"hopewell": "https://www.hopewell.k12.va.us/206095_3", "charlescity": "https://www.ccps.net/ccps-approved-division-calendar-26",
             "staunton": "https://www.staunton.k12.va.us/en-US/pages/7319ef72-57be-45b0-84a3-bb90ffa4779e",
             "buckingham": "https://www.bcpschools.org/o/bcps/page/district-calendar", "grayson": "https://www.grayson.k12.va.us/",
             "lee": "https://www.lee.k12.va.us/", "craig": "https://www.craig.k12.va.us/", "russell": "https://www.russell.k12.va.us/",
             "nottoway": "https://www.nottowayschools.org/", "pecps": "https://www.pecps.k12.va.us/"}.items():
    try:
        b, f = get(u); d = b.decode("utf-8", "replace")
        hits = sorted(set(re.findall(r'(?:src|href|data-[a-z-]+)="([^"]*(?:calendar|Calendar|CALENDAR|viewer|\.pdf|drive\.google|aptg\.co|uploaded_file|edl\.io|document)[^"]*)"', d)))
        out[k] = {"final": f, "hits": hits[:80]}
    except Exception as e:
        out[k] = {"error": repr(e)}
    time.sleep(1)
json.dump(out, open("probe/img/raw.json", "w"), indent=1)

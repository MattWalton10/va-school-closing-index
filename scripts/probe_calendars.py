"""One-off: download official calendars (PDF directly, or the PDF linked from a calendar page) and render them."""
import html, json, os, re, subprocess, time, urllib.request
from urllib.parse import urljoin
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
os.makedirs("probe/img", exist_ok=True)
import urllib.robotparser
RP = {}
def allowed(u):
    from urllib.parse import urlsplit
    h = urlsplit(u); base = f"{h.scheme}://{h.netloc}"
    if base not in RP:
        rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
        try: rp.read()
        except Exception: rp = None
        RP[base] = rp
    return RP[base] is None or RP[base].can_fetch(UA, u)
def get(u):
    if not allowed(u.replace(" ", "%20")): raise Exception("robots.txt disallows")
    u = u.replace(" ", "%20")
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60)
    return r.read(), r.geturl()
PAGES = {}
def render(k, b):
    open("/tmp/x.pdf", "wb").write(b)
    subprocess.run(["pdftoppm", "-r", "130", "-png", "-f", str(PAGES.get(k.rstrip("0123456789"), (1,2))[0]), "-l", str(PAGES.get(k.rstrip("0123456789"), (1,2))[1]), "/tmp/x.pdf", f"probe/img/{k}"], check=True)
    subprocess.run(["pdftotext", "-layout", "/tmp/x.pdf", f"probe/img/{k}.txt"])
log = {}
for k, u in json.load(open("probe/pdf_urls.json")).items():
    if isinstance(u, dict): PAGES[k] = tuple(u["pages"]); u = u["url"]
    m0 = re.search(r"drive\.google\.com/file/d/([^/]+)", u)
    if m0: u = "https://drive.google.com/uc?export=download&id=" + m0.group(1)
    try:
        b, final = get(u)
        if b[:4] == b"%PDF":
            render(k, b); log[k] = final; print(k, "pdf"); continue
        if b[:4] == b"\x89PNG" or b[:3] == b"\xff\xd8\xff":
            open(f"probe/img/{k}.img", "wb").write(b); print(k, "image"); continue
        if b[:15] == b"BEGIN:VCALENDAR":
            open(f"probe/img/{k}.ics", "wb").write(b); print(k, "ics"); continue
        doc = b.decode("utf-8", "replace")
        open(f"probe/img/{k}.html","w").write(doc)
        open(f"probe/img/{k}.page.txt","w").write(re.sub(r"\s+"," ",re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>"," ",doc,flags=re.S)))
        links = []
        for m in re.finditer(r'href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S | re.I):
            href = urljoin(final, html.unescape(m.group(1))); text = re.sub("<[^>]+>", " ", m.group(2))
            if re.search(r"\.pdf|aptg\.co|drive\.google|files-backend|edl\.io|/uploaded_file/", href, re.I) and re.search(r"calendar|26|27", href + text, re.I):
                links.append(href)
        arts = [urljoin(final, html.unescape(m.group(1))) for m in re.finditer(r'href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S | re.I) if re.search(r"26.{0,3}27.{0,45}calendar|calendar.{0,30}26.{0,3}27|approved.{0,20}calendar", re.sub("<[^>]+>", " ", m.group(2)), re.I | re.S)]
        for a in sorted(set(arts))[:3]:
            try:
                d2, f2 = get(a); d2 = d2.decode("utf-8", "replace")
                links += [urljoin(f2, html.unescape(x)) for x in re.findall(r'href="([^"]+)"', d2) if re.search(r"\.pdf|aptg\.co|drive\.google|files-backend|/uploaded_file/", x, re.I)]
                links += [html.unescape(x) for x in re.findall(r'src="(https://[^"]+(?:\.png|\.jpg|\.jpeg))"', d2, re.I) if "logo" not in x.lower()][:3]
            except Exception as e: print(k, "article fail", a, e)
        log.setdefault("_arts", {})[k] = arts
        log.setdefault("_cal", {})[k] = sorted(set((urljoin(final, html.unescape(m.group(1))), re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", m.group(2))).strip()[:60]) for m in re.finditer(r'href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S | re.I) if re.search("calendar", m.group(1) + m.group(2), re.I)))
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
                if b2[:4] != b"%PDF" and (b2[:4] == b"\x89PNG" or b2[:3] == b"\xff\xd8\xff"):
                    open(f"probe/img/{k}{n}.img" , "wb").write(b2); n += 1; print(k, "image", f2[-80:])
                elif b2[:4] == b"%PDF":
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

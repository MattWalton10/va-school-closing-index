"""One-off: find and read each remaining division's official 2026-27 calendar."""
import json, os, re, subprocess, sys, time, html, urllib.request
from urllib.parse import urljoin, urlsplit
sys.path.insert(0, "scripts")
import check_status as cs
D = json.load(open("data/divisions.json"))
names = [l.strip() for l in open("probe/missing.txt") if l.strip()]
url_of = {}
for f, (n, u) in D.items():
    url_of.setdefault(n, u if isinstance(u, str) else u[0])
def get(u, binary=False):
    if not cs.allowed(u):
        raise RuntimeError("robots")
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": cs.UA}), timeout=40)
    b = r.read(15_000_000)
    return (b, r.geturl(), r.headers.get("Content-Type", "")) if binary else (b.decode("utf-8", "replace"), r.geturl())
def links(doc, base):
    out = []
    for m in re.finditer(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', doc, re.S | re.I):
        t = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", m.group(2)))).strip()
        out.append((urljoin(base, html.unescape(m.group(1))), t))
    return out
os.makedirs("probe/pdf", exist_ok=True)
log = {}
for n in names:
    entry = {"home": url_of[n], "pages": [], "docs": []}
    try:
        doc, base = get(url_of[n])
        cands = [(u, t) for u, t in links(doc, base) if re.search(r"calendar", u + " " + t, re.I)]
        seen, queue = set(), cands[:12]
        docs = []
        for u, t in queue:
            if u in seen: continue
            seen.add(u)
            if re.search(r"\.pdf($|\?)", u, re.I) or "drive.google" in u:
                docs.append((u, t)); continue
            if urlsplit(u).netloc != urlsplit(base).netloc: continue
            try:
                d2, b2 = get(u); entry["pages"].append(u)
                for u3, t3 in links(d2, b2):
                    if re.search(r"\.pdf($|\?)", u3, re.I) and re.search(r"calendar|26|27", u3 + t3, re.I):
                        docs.append((u3, t3))
                txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", d2)))
                if re.search(r"2026.{0,40}2027|26-27", txt) and re.search(r"winter break|christmas", txt, re.I):
                    k = len(entry["docs"]); open(f"probe/pdf/{re.sub('[^a-z]','',n.lower())[:30]}_page{k}.txt", "w").write(txt[:60000])
                    entry["docs"].append({"url": u, "kind": "page"})
            except Exception as e:
                pass
            time.sleep(1)
        # prefer docs mentioning 26-27
        docs.sort(key=lambda x: (not re.search(r"2026|26-27|2627|26_27", x[0] + x[1]), x[0]))
        for u, t in docs[:4]:
            try:
                b, fu, ct = get(u, True)
                if b[:4] != b"%PDF": continue
                fn = f"probe/pdf/{re.sub('[^a-z]','',n.lower())[:30]}_{len(entry['docs'])}"
                open(fn + ".pdf", "wb").write(b)
                txt = subprocess.run(["pdftotext", "-layout", fn + ".pdf", "-"], capture_output=True, text=True).stdout
                os.remove(fn + ".pdf")
                open(fn + ".txt", "w").write(txt[:60000])
                entry["docs"].append({"url": fu, "title": t, "kind": "pdf", "chars": len(txt)})
            except Exception as e:
                entry.setdefault("errors", []).append(f"{u}: {e}"[:200])
            time.sleep(1)
    except Exception as e:
        entry["error"] = repr(e)[:200]
    log[n] = entry
    print(n, len(entry["docs"]), entry.get("error", ""))
json.dump(log, open("probe/pdf_log.json", "w"), indent=1)

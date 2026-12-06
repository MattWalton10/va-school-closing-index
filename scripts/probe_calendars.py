"""One-off: download official calendar PDFs and render page 1-2 as images to read."""
import json, os, subprocess, time, urllib.request
UA = "va-school-closing-index calendar check (https://mattwalton10.github.io/va-school-closing-index/)"
os.makedirs("probe/img", exist_ok=True)
for k, u in json.load(open("probe/pdf_urls.json")).items():
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60).read()
        if b[:4] != b"%PDF": print(k, "not a pdf", b[:80]); continue
        open("/tmp/x.pdf", "wb").write(b)
        subprocess.run(["pdftoppm", "-r", "110", "-png", "-f", "1", "-l", "2", "/tmp/x.pdf", f"probe/img/{k}"], check=True)
        print(k, "ok")
    except Exception as e:
        print(k, "ERR", e)
    time.sleep(1)

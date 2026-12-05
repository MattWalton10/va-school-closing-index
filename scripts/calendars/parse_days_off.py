import json, re, datetime as dt, collections, sys
D = json.load(open('/home/user/va-school-closing-index/data/divisions.json'))
def norm(s):
    s = s.lower().replace('&', 'and')
    s = re.sub(r'\(va\)|calendar|2026-27|public|schools?|school division|city|county|of|the|division|[^a-z ]', ' ', s)
    return ' '.join(s.split())
bynorm = collections.defaultdict(list)
for f, (n, u) in D.items(): bynorm[norm(n)].append(f)
def strip_city(n):  # keep 'city' info for disambiguation
    return n
WIN0, WIN1 = dt.date(2026, 11, 15), dt.date(2027, 4, 15)
EXC = re.compile(r"early|dismissal|release|make ?-?up|possible|inclement|tentative|report card|reports|lunar|interim|end of|ends\b|begins|grading|quarter|semester|nine weeks|9 weeks|first night|bodhi|epiphany|lunar|nowruz|three kings|orthodox|chanukah|hanukkah|elementary only|for elementary|pre-?k|vpi|half.day|open house|concert|drop date|orientation|resume|progress|conference window|delay|testing|sol\b|graduation|first day|last day|new teacher", re.I)
INC = re.compile(r"no school|winter break|christmas|holiday|spring break|teacher work|work ?day|staff development|professional (development|learning)|in-?service|student holiday|vacation|closed|martin luther|mlk|president|new year|eid\b|easter|staff day|grade prep|clp day|school-based day|pl day|pd day|break|recess|winter vacation", re.I)
STRONG = re.compile(r"no school|students? do not (attend|report)|no students|schools? closed|division closed|student holiday|all buildings closed", re.I)
PARTIAL = re.compile(r"elementary only|for elementary|elem\b|pre-?k\b|\bpk\b|pk-\d|es students|early|dismissal|release|half day|half-day|1/2|starts at noon|re-?opens?|return|3:30|offices only|possible|tentative", re.I)
BARE = re.compile(r"^(eid al[- ]?fitr|easter|chinese new year|theravada new year|christmas day|christmas parties.*|act/dorm.*|sa holiday banquet|student week of prayer)$", re.I)
NONPUBLIC = re.compile(r"w-m-bass|shenandoah-valley-academy|prince-george-s-county|governor|modified|vpi", re.I)
def offday(t):
    if re.search(r"half day (for twelve|for 12|offices)", t, re.I): return True
    if BARE.search(t.strip()) or PARTIAL.search(t): return False
    if STRONG.search(t): return True
    return bool(INC.search(t) and not EXC.search(t))
def days(s, e):  # e exclusive
    d = s
    while d < e:
        if WIN0 <= d <= WIN1: yield d
        d += dt.timedelta(1)
events = {}  # key -> (title, [(title, start, end_excl)])
ah = json.load(open('/tmp/cal/agendahero.json'))
for u, v in ah.items():
    if 'events' not in v or not v['events']: continue
    slug = u.split('/')[-1]
    if NONPUBLIC.search(slug): continue
    ev = []
    for t, s, e in v['events']:
        s = dt.date.fromisoformat(s[:10]); e = dt.date.fromisoformat(e[:10]) + dt.timedelta(1)
        ev.append((t.split(': ', 1)[-1], s, e))
    events['ah:' + u] = (v['title'], ev)
ics = json.load(open('/tmp/cal/ics.json'))
for u, txt in ics.items():
    if NONPUBLIC.search(u): continue
    txt = re.sub(r'\r?\n[ \t]', '', txt)
    name = (re.search(r'X-WR-CALNAME:(.*)', txt) or [0, u])[1]
    ev = []
    for b in re.findall(r'BEGIN:VEVENT(.*?)END:VEVENT', txt, re.S):
        s = re.search(r'DTSTART[^:]*:(\d{8})', b); e = re.search(r'DTEND[^:]*:(\d{8})', b); t = re.search(r'SUMMARY:(.*)', b)
        if not (s and t): continue
        p = lambda x: dt.datetime.strptime(x, '%Y%m%d').date()
        s = p(s[1]); e = p(e[1]) if e else s + dt.timedelta(1)
        title = re.sub(r'\s+—.*$', '', t[1].replace('\\,', ',')).strip()
        if (e - s).days == 1 and re.search(r'winter (break|vacation)|christmas (break|vacation)|holiday (break|vacation)', title, re.I) and dt.date(2026,12,18) <= s <= dt.date(2026,12,24) and not PARTIAL.search(title):
            e = dt.date(2027, 1, 2)   # these feeds keep only a break's first day; every division here is off through Jan 1
        elif (e - s).days == 1 and re.search(r'spring break', title, re.I) and s.weekday() == 0:
            e = s + dt.timedelta(5)
        ev.append((title, s, e))
    events['cs:' + u] = (name.replace('\\,', ','), ev)
json.dump({k: [v[0], [(t, s.isoformat(), e.isoformat()) for t, s, e in v[1]]] for k, v in events.items()}, open('/tmp/calw/events.json', 'w'))
res = {}
titles = collections.Counter()
for k, (name, ev) in events.items():
    off = set(); 
    for t, s, e in ev:
        if s > WIN1 or e < WIN0: continue
        if offday(t):
            off.update(d.isoformat() for d in days(s, e)); titles[('ON', t)] += 1
        else: titles[('--', t)] += 1
    res[k] = (name, sorted(off))
json.dump(res, open('/tmp/calw/off.json', 'w'), indent=0)
if '-t' in sys.argv:
    for (a, t), n in sorted(titles.items()): print(a, n, t)

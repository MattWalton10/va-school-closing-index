import json,re,sys
D=json.load(open('/home/user/va-school-closing-index/data/divisions.json'))
off=json.load(open('/tmp/calw/off.json'))
def key(s):
    s=s.lower().replace('&','and')
    city=bool(re.search(r'\bcity\b',s)) 
    s=re.sub(r'\(va\)|2026.2027|2026-27|calendar|public|schools?|school division|county|city|of|the|division|[^a-z ]',' ',s)
    return ' '.join(s.split()),city
divs={}
for f,(n,u) in D.items(): divs.setdefault(n,[]).append(f)
nk={}
for n in divs: nk.setdefault(key(n)[0],[]).append(n)
def match(name):
    k,city=key(name); c=nk.get(k,[])
    if len(c)>1:
        c=[n for n in c if bool(re.search(r'\bcity\b',n.lower()) or n=='Richmond Public Schools')==city]
    return c[0] if len(c)==1 else None
cal={}
for src in ('cs','ah'):   # ah overrides cs
    for k,(name,days) in off.items():
        if not k.startswith(src): continue
        n=match(name)
        if not n or not any('2026-12-21'<=d<='2027-01-01' for d in days): 
            print('skip',src,name,len(days),file=sys.stderr); continue
        url=k[3:] if src=='ah' else k[3:]
        cal[n]={'source':url,'days_off':days}
json.dump(cal,open('/tmp/calw/bydiv.json','w'),indent=0)
missing=sorted(set(divs)-set(cal))
print(len(cal),'divisions covered;',len(missing),'missing',file=sys.stderr)
print('\n'.join(missing))

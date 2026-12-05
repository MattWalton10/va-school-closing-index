"""Experimental uncalibrated SCI v0.2."""
import json, math, time, urllib.parse, urllib.request, datetime as dt, statistics
from pathlib import Path
from zoneinfo import ZoneInfo
BASE=Path(__file__).resolve().parent
LOCALITIES=json.loads((BASE/'localities.json').read_text())
CAL=json.loads((BASE/'calendar.json').read_text())
ET=ZoneInfo('America/New_York')
MODELS=['ncep_gefs_seamless','ecmwf_ifs025_ensemble']

def horizon(now):
    return [now.date()+dt.timedelta(days=i+(now.hour>=10)) for i in range(7)]

def calendar_status(loc,date):
    entry=CAL.get(loc['id'],{})
    iso=date.isoformat()
    if iso in entry.get('days_off',[]): return 'no_school'
    if date.weekday()>=5: return 'no_school'
    if entry.get('verified_from','9999')<=iso<=entry.get('verified_through','0000'): return 'school_day'
    return 'calendar_unverified'

def get_model(loc,model):
    params=dict(latitude=loc['lat'],longitude=loc['lon'],hourly='temperature_2m,snowfall,weather_code',models=model,timezone='America/New_York',past_days=2,forecast_days=8)
    url='https://ensemble-api.open-meteo.com/v1/ensemble?'+urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url,timeout=60) as response: result=json.load(response)
            return result['hourly']
        except Exception:
            if attempt==2: raise
            time.sleep(3*(attempt+1))

def member_outcomes(impact, freezing, cold):
    severity=max(0,impact)*(.60+.40*cold)+.8*freezing
    disruption=min(.995,1-math.exp(-1.65*severity))
    conditional_closure=1-math.exp(-.64*severity**1.3)
    close=disruption*conditional_closure
    return close,disruption-close

def score(hourly, dates):
    times=[dt.datetime.fromisoformat(x) for x in hourly['time']]
    suffixes=[k[len('snowfall'):] for k in hourly if k=='snowfall' or k.startswith('snowfall_member')]
    scores=[]
    for date in dates:
        start=dt.datetime.combine(date-dt.timedelta(days=1),dt.time(18)); end=dt.datetime.combine(date,dt.time(12)); prior=start-dt.timedelta(hours=42)
        a=[i for i,t in enumerate(times) if start<=t<end]; b=[i for i,t in enumerate(times) if prior<=t<start]
        vals=[]
        for suffix in suffixes:
            snow=hourly.get('snowfall'+suffix,[]); temp=hourly.get('temperature_2m'+suffix,[]); code=hourly.get('weather_code'+suffix,[])
            if len(a)<16 or any(i>=len(snow) or i>=len(temp) or i>=len(code) or snow[i] is None or temp[i] is None or code[i] is None for i in a): continue
            accumulation=sum(max(0,snow[i]) for i in a)/2.54
            freezing=sum(code[i] in [56,57,66,67] for i in a)
            cold=sum(temp[i]<=0 for i in a)/len(a)
            previous=sum(max(0,snow[i] or 0) for i in b if i<len(snow))/2.54
            vals.append(member_outcomes(accumulation+previous*min(1,cold*1.4)*.28,freezing,cold))
        scores.append(tuple(statistics.mean(v[k] for v in vals) for k in range(2)) if len(vals)>=5 else None)
    return scores

def combine(series,i):
    if len(series)!=len(MODELS) or any(s[i] is None for s in series): return None,None
    c,d=(statistics.mean(s[i][k] for s in series) for k in range(2))
    close=min(9.9,round(10*c,1)); delay=min(9.9,round(10*d,1),round(10-close,1))
    return close,delay

def main():
    now=dt.datetime.now(ET); dates=horizon(now)
    values={}; errors=[]; expected=valid=0
    for loc in LOCALITIES:
        states=[calendar_status(loc,date) for date in dates]
        series=[]
        if any(s!='no_school' for s in states):
            for model in MODELS:
                try: series.append(score(get_model(loc,model),dates))
                except Exception as exc: errors.append(f"{loc['name']} {model}: {exc}")
        row=[]
        for i,state in enumerate(states):
            c,d=(None,None) if state=='no_school' else combine(series,i)
            expected+=state!='no_school'; valid+=c is not None
            row.append(dict(closure=c,delay=d,calendar=state))
        values[loc['id']]=row
        print(loc['name'],row,flush=True)
        time.sleep(.15)
    if expected and valid/expected<.90: raise RuntimeError(f'Coverage {valid}/{expected} below 90%; retained previous forecast. Errors: {errors[:8]}')
    output={'schema':2,'mode':'experimental','generated_at':dt.datetime.now(ET).isoformat(),'dates':[d.isoformat() for d in dates],'sources':['GEFS','ECMWF IFS ensemble'],'values':values,'coverage':{'valid':valid,'expected':expected},'method':'Uncalibrated ensemble weather-impact heuristic v0.2'}
    target=BASE/'docs/forecast.json'; tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(output,indent=2)); tmp.replace(target)
if __name__=='__main__':main()

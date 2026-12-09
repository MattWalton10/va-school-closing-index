"""Fetch the latest forecasts and write site/data.json, the closing index for
every Virginia locality, 7 days out.

    python3 scripts/update_index.py            # live forecasts (needs internet)
    python3 scripts/update_index.py --sample   # made-up storm, for testing only

Sources (all free, no key):
  * Open-Meteo forecast API: NOAA RRFS 3 km (replaced the NAM in Nov 2026), GFS/HRRR, ECMWF IFS, DWD ICON and Canadian GEM
    models, hourly snowfall, rain and temperature.  CC-BY 4.0, non-commercial.
  * National Weather Service gridpoint forecast (api.weather.gov): the official
    forecaster snowfall and ice accumulation grids.
  * NOAA WPC Probabilistic Winter Storm Severity Index (WSSI-P), days 1-7:
    the chance of minor, moderate, major or extreme winter storm impacts,
    which already allows for local climate and how built-up an area is.
If a source fails, the index is built from the others; if all fail, the last
good data.json is left in place.
"""
import json, math, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = ZoneInfo("America/New_York")
UA = "va-school-closing-index (github.com project; non-commercial)"
MODELS = ["ncep_rrfs_conus", "gfs_seamless", "ecmwf_ifs025", "ecmwf_aifs025_single", "icon_seamless", "gem_seamless"]
MODEL_NAMES = {"ncep_rrfs_conus": "RRFS 3 km", "gfs_seamless": "GFS/HRRR", "ecmwf_ifs025": "ECMWF", "ecmwf_aifs025_single": "ECMWF AIFS (AI)",
               "icon_seamless": "ICON", "gem_seamless": "GEM", "weathernext3": "Google WeatherNext 3 (AI)", "ecmwf_ens": "ECMWF ensemble (51 runs)",
               "nws": "National Weather Service", "wssi": "NOAA Winter Storm Severity Index"}
ENS_WEIGHT = 2.0          # the 51-run European ensemble counts as two models
NWS_WEIGHT = 2.0          # the human-edited NWS forecast counts as two models
ICE_TO_SNOW = 25.0        # 0.1" of freezing rain treated like 2.5" of snow (guess)
STEEPNESS = 2.5           # how sharply the chance rises around the threshold
DAYS = 7
WSSI_WEIGHT = 2.0         # NOAA's WSSI is forecaster-made too, so it counts as two sources
# WSSI-P impact levels, lowest first, and our guess at how often Virginia schools
# close / open late when that is the worst impact (tune with the report card).
WSSI_LEVELS = ["winter weather", "minor", "moderate", "major", "extreme"]
WSSI_CLOSE = [0.10, 0.35, 0.75, 0.95, 1.00]
WSSI_DELAY = [0.30, 0.45, 0.20, 0.05, 0.00]
DEPTH_KEEP = 0.6          # old snow still on the ground counts at most 60% of its depth
REFREEZE_MAX = 1.0        # melting snow that refreezes overnight adds up to 1" snow-equivalent (black ice)
DELAY_SHARE = 0.4         # a 2-hour delay is a toss-up at about 40% of the closing amount (guess)

# ---------------------------------------------------------------- helpers --
def get_json(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/geo+json, application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if i == tries - 1 or e.code not in (429, 500, 502, 503, 504):
                raise
            # rate limited or busy: back off 30 s, 60 s, 120 s
            time.sleep(30 * 2 ** i if e.code == 429 else 5 * (i + 1))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))

def hour_key(dt):
    return dt.astimezone(TZ).strftime("%Y-%m-%dT%H")

# ------------------------------------------------------------- open-meteo --
def fetch_open_meteo(locs):
    """Return {fips: {model: {hourkey: (snow_in, ice_in, temp_f)}}}"""
    out = {}
    for i in range(0, len(locs), 20):
        batch = locs[i:i + 20]
        url = ("https://api.open-meteo.com/v1/forecast?"
               "latitude=" + ",".join(str(l["lat"]) for l in batch) +
               "&longitude=" + ",".join(str(l["lon"]) for l in batch) +
               "&hourly=snowfall,rain,freezing_rain,temperature_2m,snow_depth"
               "&models=" + ",".join(MODELS) +
               "&forecast_days=9&past_days=3&timezone=America%2FNew_York"
               "&temperature_unit=fahrenheit&precipitation_unit=inch")
        try:
            data = get_json(url)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            # freezing_rain is not offered for every model; retry without it
            data = get_json(url.replace(",freezing_rain", ""))
        if isinstance(data, dict):
            data = [data]
        for loc, d in zip(batch, data):
            h = d["hourly"]
            unit = (d.get("hourly_units") or {}).get("snow_depth", "m")
            to_in = {"m": 39.37, "cm": 0.3937, "mm": 0.03937, "ft": 12.0, "inch": 1.0, "in": 1.0}.get(unit, 39.37)
            per = {}
            for m in MODELS:
                snow = h.get(f"snowfall_{m}")
                if not snow or all(v is None for v in snow):
                    continue
                temp = h.get(f"temperature_2m_{m}") or [None] * len(snow)
                rain = h.get(f"rain_{m}") or [0] * len(snow)
                fzr = h.get(f"freezing_rain_{m}")
                depth = h.get(f"snow_depth_{m}")
                series = {}
                for j, t in enumerate(h["time"]):
                    if snow[j] is None:   # past this model's range (RRFS stops at 84 h)
                        continue
                    s = snow[j]
                    tf = temp[j]
                    if fzr and fzr[j] is not None:
                        ice = fzr[j]
                    else:  # liquid falling at or below freezing = ice on roads
                        ice = (rain[j] or 0) if tf is not None and tf <= 32 else 0.0
                    dp = depth[j] if depth and depth[j] is not None else None
                    series[t[:13]] = (s, ice, tf) if dp is None else (s, ice, tf, round(dp * to_in, 2))
                per[m] = series
            out[loc["fips"]] = per
        time.sleep(10)   # stay well under Open-Meteo's per-minute limit
    return out

# ------------------------------------------------- Google WeatherNext 3 --
def _pick(hourly, var):
    """Find the ensemble-mean series for `var` among the returned keys."""
    keys = [k for k in hourly if k.startswith(var) and not any(x in k for x in ("_p1", "_p2", "_p5", "_p7", "_p9", "spread", "member"))]
    keys.sort(key=lambda k: (k != var and "mean" not in k, len(k)))
    return hourly[keys[0]] if keys else None

def fetch_weathernext(locs):
    """WeatherNext 3 ensemble mean: total precipitation and temperature only,
    so snow is estimated from precipitation that falls at or near freezing."""
    out = {}
    for i in range(0, len(locs), 40):
        batch = locs[i:i + 40]
        url = ("https://ensemble-api.open-meteo.com/v1/ensemble?"
               "latitude=" + ",".join(str(l["lat"]) for l in batch) +
               "&longitude=" + ",".join(str(l["lon"]) for l in batch) +
               "&hourly=temperature_2m,precipitation&models=google_weathernext3_ensemble_mean"
               "&forecast_days=9&past_days=3&timezone=America%2FNew_York"
               "&temperature_unit=fahrenheit&precipitation_unit=inch")
        data = get_json(url)
        if isinstance(data, dict):
            data = [data]
        if i == 0:
            print("WeatherNext keys:", sorted(data[0].get("hourly", {}).keys()))
        for loc, d in zip(batch, data):
            h = d.get("hourly", {})
            temp, pr = _pick(h, "temperature_2m"), _pick(h, "precipitation")
            if not temp or not pr or all(v is None for v in pr):
                continue
            series = {}
            for j, t in enumerate(h["time"]):
                tf, p = temp[j], pr[j] or 0.0
                if tf is None:
                    continue
                if tf <= 33:
                    snow = p * 10          # 10 inches of snow per inch of water
                elif tf <= 35:
                    snow = p * 3           # wet, partly melting snow
                else:
                    snow = 0.0
                series[t[:13]] = (snow, 0.0, tf)
            out[loc["fips"]] = series
        time.sleep(10)
    return out

# ----------------------------------------------------- ECMWF ensemble --
def fetch_ecmwf_ens(locs):
    """ECMWF IFS ensemble: 51 runs (control + 50 perturbed) of hourly snowfall,
    rain and temperature. Returns {fips: [series, ...]}, one series per run."""
    out = {}
    for i in range(0, len(locs), 10):
        batch = locs[i:i + 10]
        url = ("https://ensemble-api.open-meteo.com/v1/ensemble?"
               "latitude=" + ",".join(str(l["lat"]) for l in batch) +
               "&longitude=" + ",".join(str(l["lon"]) for l in batch) +
               "&hourly=snowfall,rain,temperature_2m&models=ecmwf_ifs025"
               "&forecast_days=8&past_days=3&timezone=America%2FNew_York"
               "&temperature_unit=fahrenheit&precipitation_unit=inch")
        data = get_json(url)
        if isinstance(data, dict):
            data = [data]
        for loc, d in zip(batch, data):
            h = d.get("hourly", {})
            runs = []
            for suf in [""] + [f"_member{k:02d}" for k in range(1, 51)]:
                snow, temp, rain = h.get("snowfall" + suf), h.get("temperature_2m" + suf), h.get("rain" + suf)
                if not snow or not temp:
                    continue
                series = {}
                for j, t in enumerate(h["time"]):
                    if snow[j] is None or temp[j] is None:
                        continue
                    r = (rain[j] or 0) if rain else 0
                    series[t[:13]] = (snow[j], r if temp[j] <= 32 else 0.0, temp[j])
                runs.append(series)
            if runs:
                out[loc["fips"]] = runs
        time.sleep(12)   # each request is heavy (51 runs); stay under the per-minute limit
    return out

ENS_CACHE = os.path.join(ROOT, "ens_cache.json.gz")

def save_ens_cache(ens, now):
    import gzip
    with gzip.open(ENS_CACHE, "wt") as fh:
        json.dump({"at": now.isoformat(), "ens": ens}, fh, separators=(",", ":"))

def load_ens_cache(now, max_age_hours=9):
    """The last ensemble download, if it is recent enough; else None."""
    import gzip
    try:
        with gzip.open(ENS_CACHE, "rt") as fh:
            c = json.load(fh)
        if now - datetime.fromisoformat(c["at"]) > timedelta(hours=max_age_hours):
            return None
        return {f: [{k: tuple(v) for k, v in run.items()} for run in runs] for f, runs in c["ens"].items()}
    except Exception:
        return None

# -------------------------------------------------------------------- NWS --
def iso_dur_hours(d):
    # e.g. PT6H, P1D, P1DT6H
    days = hours = 0
    d = d[1:]
    if "T" in d:
        a, b = d.split("T")
    else:
        a, b = d, ""
    if a.endswith("D"):
        days = int(a[:-1])
    if b.endswith("H"):
        hours = int(b[:-1])
    return days * 24 + hours

def spread(values, conv):
    """NWS grid values cover intervals; spread each evenly over its hours."""
    res = {}
    for v in values:
        if v["value"] is None:
            continue
        start, dur = v["validTime"].split("/")
        t0 = datetime.fromisoformat(start)
        n = max(1, iso_dur_hours(dur))
        per = conv(v["value"]) / n
        for k in range(n):
            res[hour_key(t0 + timedelta(hours=k))] = res.get(hour_key(t0 + timedelta(hours=k)), 0) + per
    return res

def fetch_nws(locs):
    cache_path = os.path.join(ROOT, "data", "nws_points.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    out = {}
    for loc in locs:
        try:
            if loc["fips"] not in cache:
                p = get_json(f"https://api.weather.gov/points/{loc['lat']},{loc['lon']}")
                cache[loc["fips"]] = p["properties"]["forecastGridData"]
            g = get_json(cache[loc["fips"]])["properties"]
            mm = lambda x: x / 25.4
            snow = spread(g.get("snowfallAmount", {}).get("values", []), mm)
            ice = spread(g.get("iceAccumulation", {}).get("values", []), mm)
            temp = {}
            for v in g.get("temperature", {}).get("values", []):
                if v["value"] is None:
                    continue
                start, dur = v["validTime"].split("/")
                t0 = datetime.fromisoformat(start)
                for k in range(max(1, iso_dur_hours(dur))):
                    temp[hour_key(t0 + timedelta(hours=k))] = v["value"] * 9 / 5 + 32
            keys = set(snow) | set(temp)
            if keys:
                out[loc["fips"]] = {k: (snow.get(k, 0.0), ice.get(k, 0.0), temp.get(k)) for k in keys}
        except Exception as e:
            print("NWS failed for", loc["name"], e, file=sys.stderr)
        time.sleep(0.3)
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    json.dump(cache, open(cache_path, "w"), indent=0)
    return out


# ------------------------------------------------------------------- WSSI --
WSSI_URL = "https://mapservices.weather.noaa.gov/vector/rest/services/outlooks/wpc_wssi_p/MapServer"
WSSI_LAYERS = [10, 1, 2, 3, 4]      # overall impacts: WWA, minor, moderate, major, extreme
VA_BOX = "-83.8,36.4,-75.1,39.6"

def wssi_window(day):
    """WSSI-P 24-hour window that ends 12Z (7 AM EST) on the school morning."""
    return (day - timedelta(days=1)).strftime("12Z %Y/%m/%d")

def point_in_rings(x, y, rings):
    inside = False
    for ring in rings:
        n = len(ring)
        for k in range(n):
            x1, y1 = ring[k]; x2, y2 = ring[k - 1]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside

def wssi_query(layer, params):
    from urllib.parse import urlencode
    params = dict(params, f="json")
    return get_json(f"{WSSI_URL}/{layer}/query?{urlencode(params)}")

def fetch_wssi(locs, days):
    """{fips: {date: [P(>=winter weather), P(>=minor), ... P(>=extreme)]}} as 0-1,
    for the days whose window NOAA has issued."""
    avail = {a["attributes"]["validstart"] for a in wssi_query(10, {"where": "1=1", "outFields": "validstart",
             "returnDistinctValues": "true", "returnGeometry": "false"}).get("features", [])}
    want = {wssi_window(d): d.isoformat() for d in days if wssi_window(d) in avail}
    if not want:
        raise RuntimeError("no WSSI-P windows for these days")
    out = {l["fips"]: {iso: [0.0] * 5 for iso in want.values()} for l in locs}
    where = "validstart IN (" + ",".join(f"'{w}'" for w in want) + ")"
    for li, layer in enumerate(WSSI_LAYERS):
        offset = 0
        while True:
            r = wssi_query(layer, {"where": where, "geometry": VA_BOX, "geometryType": "esriGeometryEnvelope",
                                   "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                                   "outFields": "prob,validstart", "returnGeometry": "true",
                                   "maxAllowableOffset": 0.01, "resultOffset": offset, "resultRecordCount": 500})
            if "error" in r:
                raise RuntimeError(f"WSSI layer {layer}: {r['error']}")
            feats = r.get("features", [])
            for ft in feats:
                a = ft["attributes"]; iso = want.get(a.get("validstart"))
                rings = (ft.get("geometry") or {}).get("rings")
                if not iso or not rings or a.get("prob") is None:
                    continue
                p = float(a["prob"]) / 100
                for l in locs:
                    cur = out[l["fips"]][iso]
                    if p > cur[li] and point_in_rings(l["lon"], l["lat"], rings):
                        cur[li] = p
            if not r.get("exceededTransferLimit") or not feats:
                break
            offset += len(feats)
            time.sleep(1)
    # exceedance chances can't rise with severity
    for per in out.values():
        for probs in per.values():
            for k in range(3, -1, -1):
                probs[k] = max(probs[k], probs[k + 1])
    return out

def wssi_chances(probs):
    """Closing and delay chance implied by WSSI-P exceedance probabilities."""
    pc = pd = 0.0
    for k in range(5):
        only = probs[k] - (probs[k + 1] if k < 4 else 0.0)
        pc += only * WSSI_CLOSE[k]; pd += only * WSSI_DELAY[k]
    return pc, pd

# ------------------------------------------------------------------ model --
GH = [(-2.0202, 0.0200), (-0.9586, 0.3936), (0.0, 0.9453), (0.9586, 0.3936), (2.0202, 0.0200)]
GH_NORM = sum(w for _, w in GH)

def p_close(effective, t50, lead_days):
    """Chance of closing given an 'effective snow' forecast, allowing for the
    forecast being off by a factor that grows with lead time."""
    if effective < 0.1:
        return 0.0
    sigma = 0.45 + 0.12 * lead_days
    tot = 0.0
    for z, w in GH:
        e = effective * math.exp(sigma * math.sqrt(2) * z)
        tot += w * (e ** STEEPNESS / (e ** STEEPNESS + t50 ** STEEPNESS))
    return tot / GH_NORM

def depth_at(series, t):
    """Snow on the ground (inches) at time t, if the model gives it."""
    v = series.get(hour_key(t))
    return v[3] if v is not None and len(v) > 3 else None

def tmin_window(series, start, hours):
    temps = [v[2] for k in range(hours) for v in [series.get(hour_key(start + timedelta(hours=k)))]
             if v is not None and v[2] is not None]
    return min(temps) if temps else None

def window(series, start, hours):
    snow = ice = 0.0
    temps = []
    have = 0
    for k in range(hours):
        v = series.get(hour_key(start + timedelta(hours=k)))
        if v is None:
            continue
        have += 1
        snow += v[0] or 0; ice += v[1] or 0
        if v[2] is not None:
            temps.append(v[2])
    return snow, ice, (max(temps) if temps else None), have / hours

def effective_for_day(series, day):
    """Snow and ice that matter for a school morning on `day` (local date).
    Overnight (noon the day before to 8 AM) counts in full; snow during the
    school day counts half (early dismissals and some closures); snow from the
    previous days carries over, more so when it stays below freezing."""
    d0 = datetime(day.year, day.month, day.day, tzinfo=TZ)
    s1, i1, tmax1, cov = window(series, d0 - timedelta(hours=12), 20)
    if cov < 0.6:
        return None
    s2, i2, _, _ = window(series, d0 + timedelta(hours=8), 6)
    new_snow, new_ice = s1 + s2, i1 + i2
    snow, ice = s1 + 0.5 * s2, i1 + 0.5 * i2
    carry = 1.0
    old_snow = 0.0
    for back in range(1, 4):
        sb, ib, _, _ = window(series, d0 - timedelta(hours=12 + 24 * back), 24)
        _, _, tmax, _ = window(series, d0 - timedelta(hours=12 + 24 * (back - 1)), 24)
        cold = tmax is not None and tmax <= 34
        carry *= 0.55 if cold else 0.15
        old_snow += carry * sb; ice += carry * ib
    # Snow depth: where the model says how much snow is still on the ground at 6 AM,
    # old snow cannot count for more than 60% of what is actually left (melted snow drops out).
    depth = depth_at(series, d0 + timedelta(hours=6))
    left = None
    if depth is not None:
        left = max(0.0, depth - s1)          # minus the snow that just fell overnight
        old_snow = min(old_snow, DEPTH_KEEP * left)
    snow += old_snow
    # Refreeze: snow that melted yesterday (high above freezing) and a hard freeze
    # overnight means black ice, a common reason for a delay or a second closed day.
    _, _, tmax_y, _ = window(series, d0 - timedelta(hours=12), 12)          # noon-midnight
    tmin_n = tmin_window(series, d0, 8)                                       # midnight-8 AM
    melting = left if left is not None else old_snow / DEPTH_KEEP
    refreeze = 0.0
    if melting >= 0.5 and tmax_y is not None and tmax_y > 34 and tmin_n is not None and tmin_n <= 30:
        refreeze = min(REFREEZE_MAX, 0.25 * melting)
    return new_snow, new_ice, snow + ICE_TO_SNOW * ice + refreeze

def load_calendar():
    path = os.path.join(ROOT, "data", "calendar.json")
    return json.load(open(path)) if os.path.exists(path) else {}

def score(loc, sources, days, now, cal=None, wssi=None):
    t50 = loc["t50"]
    t_delay = max(0.3, DELAY_SHARE * t50)
    off_days = set((cal or {}).get("days_off", []))
    out = []
    for n, day in enumerate(days):
        lead = max(0.0, (datetime(day.year, day.month, day.day, 7, tzinfo=TZ) - now).total_seconds() / 86400)
        wsum = psum = dsum = snow_sum = ice_sum = 0.0
        agree = used = 0
        for name, series in sources.items():
            if name == "ecmwf_ens":
                # each of the 51 runs gets its own chance; the ensemble counts as ENS_WEIGHT models
                rs = [r for r in (effective_for_day(m, day) for m in series) if r is not None]
                if len(rs) < 0.6 * len(series):
                    continue
                w = ENS_WEIGHT
                pcs = [p_close(r[2], t50, lead) for r in rs]
                pc = sum(pcs) / len(rs)
                psum += w * pc
                dsum += w * sum(max(0.0, p_close(r[2], t_delay, lead) - c) for r, c in zip(rs, pcs)) / len(rs)
                wsum += w
                snow_sum += w * sum(r[0] for r in rs) / len(rs)
                ice_sum += w * sum(r[1] for r in rs) / len(rs)
                used += 1
                agree += sum(r[2] >= 0.5 * t50 for r in rs) >= len(rs) / 2
                continue
            r = effective_for_day(series, day)
            if r is None:
                continue
            snow, ice, eff = r
            w = NWS_WEIGHT if name == "nws" else 1.0
            pc = p_close(eff, t50, lead)
            psum += w * pc
            dsum += w * max(0.0, p_close(eff, t_delay, lead) - pc)
            wsum += w; snow_sum += w * snow; ice_sum += w * ice
            used += 1
            agree += eff >= 0.5 * t50
        if not wsum:
            out.append(None); continue
        model_w = wsum
        w_probs = (wssi or {}).get(day.isoformat())
        if w_probs is not None:
            pc, pd = wssi_chances(w_probs)
            psum += WSSI_WEIGHT * pc; dsum += WSSI_WEIGHT * pd; wsum += WSSI_WEIGHT
            used += 1
            agree += w_probs[1] >= 0.5
        p = psum / wsum
        dp = min(dsum / wsum, 1 - p)
        cell = {"i": round(10 * p), "p": round(p, 3), "d": round(10 * dp), "dp": round(dp, 3),
                "off": day.isoformat() in off_days, "snow": round(snow_sum / model_w, 1),
                "ice": round(ice_sum / model_w, 2), "n": used, "agree": agree}
        if w_probs is not None:
            cell["w"] = [round(100 * x) for x in w_probs]
        out.append(cell)
    return out

# ----------------------------------------------------------------- sample --
def sample_sources(locs, now):
    """A made-up storm for testing the page: NOT a forecast."""
    import random
    rnd = random.Random(7)
    start = now.replace(minute=0, second=0, microsecond=0)
    storm = start.replace(hour=0) + timedelta(days=3, hours=-4)   # night before day 3
    out = {}
    for loc in locs:
        # heavier to the north and west, a little ice in the central Piedmont
        base = max(0.0, 1.2 + (loc["lat"] - 37.0) * 2.2 + (-77.0 - loc["lon"]) * 0.5)
        per = {}
        for m in MODELS + ["nws"]:
            f = base * rnd.uniform(0.6, 1.4)
            series = {}
            for k in range(-72, 24 * 9):
                t = start + timedelta(hours=k)
                in_storm = 0 <= (t - storm).total_seconds() / 3600 < 12
                s = f / 12 if in_storm else 0.0
                ice = 0.01 if in_storm and 37.2 < loc["lat"] < 38.0 and loc["lon"] > -79 else 0.0
                tf = 28 if t >= storm and (t - storm).days < 2 else 38
                series[hour_key(t)] = (s, ice, tf)
            per[m] = series
        out[loc["fips"]] = per
    return out

# ------------------------------------------------------------------- main --
def main():
    sample = "--sample" in sys.argv
    geo = json.load(open(os.path.join(ROOT, "site", "localities.json")))
    locs = geo["localities"]
    now = datetime.now(TZ)
    # After 10 AM today's decision is already made, so start with tomorrow.
    first = now.date() + timedelta(days=1 if now.hour >= 10 else 0)
    days = [first + timedelta(days=k) for k in range(DAYS)]

    used = []
    wssi = {}
    if sample:
        merged = sample_sources(locs, now)
        used = ["Sample storm (made up)"]
    else:
        merged = {l["fips"]: {} for l in locs}
        try:
            om = fetch_open_meteo(locs)
            for f, per in om.items():
                merged[f].update(per)
        except Exception as e:
            print("Open-Meteo failed:", e, file=sys.stderr)
        try:
            wn = fetch_weathernext(locs)
            for f, series in wn.items():
                merged[f]["weathernext3"] = series
        except Exception as e:
            print("WeatherNext 3 failed:", e, file=sys.stderr)
        try:
            ens = load_ens_cache(now) if 8 <= now.hour < 14 else None   # 11 AM run reuses 5 AM's
            if ens:
                print("ECMWF ensemble: reusing the earlier download")
            else:
                ens = fetch_ecmwf_ens(locs)
                save_ens_cache(ens, now)
            for f, runs in ens.items():
                merged[f]["ecmwf_ens"] = runs
        except Exception as e:
            print("ECMWF ensemble failed:", e, file=sys.stderr)
        try:
            nws = fetch_nws(locs)
            for f, series in nws.items():
                merged[f]["nws"] = series
        except Exception as e:
            print("NWS failed:", e, file=sys.stderr)
        wssi = {}
        try:
            wssi = fetch_wssi(locs, days)
        except Exception as e:
            print("WSSI failed:", e, file=sys.stderr)
        for key, name in MODEL_NAMES.items():
            n = len(wssi) if key == "wssi" else sum(1 for f in merged if key in merged[f])
            print(f"{name}: {n} of {len(locs)} localities")
            if n:
                used.append(name if n == len(locs) else f"{name} ({n} of {len(locs)})")
        if not used:
            print("No forecast data; keeping previous data.json", file=sys.stderr)
            sys.exit(1)

    calendar = load_calendar()
    result = {}
    for loc in locs:
        result[loc["fips"]] = score(loc, merged.get(loc["fips"], {}), days, now, calendar.get(loc["fips"]),
                                   wssi.get(loc["fips"]))

    hour = now.hour
    label = "5 AM" if hour < 8 else ("11 AM" if hour < 14 else ("4 PM" if hour < 19 else "9 PM"))
    data = {
        "generated": now.isoformat(timespec="minutes"),
        "run": label,
        "sample": sample,
        "sources": used,
        "calendars": sorted(f for f, c in calendar.items() if not c.get("typical")),
        "days": [{"date": d.isoformat(), "dow": d.strftime("%a"), "label": d.strftime("%a %b %-d"),
                  "weekend": d.weekday() >= 5} for d in days],
        "index": result,
    }
    json.dump(data, open(os.path.join(ROOT, "site", "data.json"), "w"), separators=(",", ":"))
    print("wrote data.json:", label, now.isoformat(timespec="minutes"), "|", "; ".join(used))

if __name__ == "__main__":
    main()

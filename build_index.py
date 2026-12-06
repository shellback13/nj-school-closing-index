#!/usr/bin/env python3
"""NJ School Closing Index: builds the JSON the site reads.

  python3 build_index.py            -> data.json   (live forecast)
  python3 build_index.py --if-due   -> same, but only if data.json is older than FRESH_MINUTES
  python3 build_index.py --sample   -> sample.json (made-up storm, same math)
  python3 build_index.py --geo      -> geo.json    (map shapes, only needed once)

Sources: Open-Meteo (seven weather models) and the National Weather Service gridpoint
forecast. The scoring rules here are the ones explained on how-it-works.html; keep the
two in step (the page's "try it" calculator copies score()).
"""
import datetime as dt
import json
import math
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TZ = ZoneInfo("America/New_York")
UA = {"User-Agent": "nj-school-closing-index/1.0 (static site builder)"}

# (Open-Meteo id, label, estimate snow from precipitation?)
MODELS = [
    ("gfs_seamless", "GFS (American)", False),
    ("ncep_hrrr_conus", "HRRR (American, next 2 days)", False),
    ("ncep_rrfs_conus", "RRFS (American, next 3 days)", False),
    ("ecmwf_ifs025", "ECMWF (European)", False),
    ("icon_seamless", "ICON (German)", False),
    ("gem_seamless", "GEM (Canadian)", False),
    ("ecmwf_aifs025_single", "AIFS (European AI)", True),
]
NWS_LABEL = "National Weather Service"
NWS_WEIGHT = 2          # forecasters adjust the models, so their forecast counts double
ICE_TO_SNOW = 25        # 0.1" of freezing rain counts like 2.5" of snow
STEEP = 3               # how sharply the chance rises around the area's threshold
DELAY_BAR = 0.4         # delayed-opening threshold, as a share of the closing threshold
COLD_MORNING_F = 20     # at or below this at 6 AM, everything counts 15% more
SCHOOL_HOURS = 0.5      # snow/ice from 8 AM to 3 PM counts half
CARRY_FROZEN = 0.5      # share of the day before's snow still counted if it stays at or below 32°F overnight
CARRY_COLD = 0.25       # ... if it stays at or below 36°F
FREEZE_CODES = {56, 57, 66, 67}

# How long a forecast stays current (--if-due). The Mac's closings check pushes every
# 30 minutes in a storm and each push starts a build; Open-Meteo's free service answers
# "too many requests" if we ask that often, so rebuild about hourly only when snow or ice
# is in sight, and every 3 hours when the week is quiet.
FRESH_MINUTES = {"storm": 50, "quiet": 170}
KEEP_HOURS = 6          # if Open-Meteo refuses, keep a forecast up to this old instead of failing


def get(url, tries=3):
    import time, urllib.error
    err = None
    for k in range(tries):
        if k:
            # "too many requests": back off longer than for a network hiccup
            time.sleep(30 * k if isinstance(err, urllib.error.HTTPError) and err.code == 429 else 3)
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.load(r)
        except Exception as e:  # network hiccup: try again
            err = e
    raise err


def storm_in_sight(data):
    """Any snow, ice or chance of a closing/delay anywhere in the week of this forecast."""
    for row in data.get("zones", {}).values():
        for r in row:
            if r and (r["snow"] >= 0.1 or r["ice"] >= 0.01 or r.get("hi", 0) >= 0.5 or r["pc"] + r["pd"] >= 5):
                return True
    return False


def prob(e, t):
    """Chance of the outcome for an effective snow amount e against threshold t."""
    if e <= 0:
        return 0.0
    return e ** STEEP / (e ** STEEP + t ** STEEP)


def h(d, hour):
    return dt.datetime(d.year, d.month, d.day) + dt.timedelta(hours=hour)


def total(rec, key, a, b):
    """Sum a member's hourly values with hour-ending stamps in (a, b]."""
    s, t = 0.0, a + dt.timedelta(hours=1)
    while t <= b:
        v = rec.get(t)
        if v:
            s += v[key]
        t += dt.timedelta(hours=1)
    return s


def covered(rec, a, b):
    t = a + dt.timedelta(hours=1)
    while t <= b:
        if t not in rec:
            return False
        t += dt.timedelta(hours=1)
    return True


def score(rec, day, t50):
    """One member's view of one school day. rec: {hour-ending datetime: {snow, ice, rain, temp}}."""
    eve, am8, pm3 = h(day, -12), h(day, 8), h(day, 15)
    if not covered(rec, eve, am8):
        return None
    snow = total(rec, "snow", eve, am8)
    ice = total(rec, "ice", eve, am8)
    s_school = total(rec, "snow", am8, pm3)
    i_school = total(rec, "ice", am8, pm3)
    before = total(rec, "snow", h(day, -36), eve) + ICE_TO_SNOW * total(rec, "ice", h(day, -36), eve)
    temps = [rec[t]["temp"] for t in rec if eve < t <= am8 and rec[t]["temp"] is not None]
    tmax = max(temps) if temps else None
    t6 = rec.get(h(day, 6), {}).get("temp")
    carry = 0.0
    if tmax is not None:
        carry = before * (CARRY_FROZEN if tmax <= 32 else CARRY_COLD if tmax <= 36 else 0)
    e = snow + SCHOOL_HOURS * s_school + ICE_TO_SNOW * (ice + SCHOOL_HOURS * i_school) + carry
    if t6 is not None and t6 <= COLD_MORNING_F:
        e *= 1.15
    pc = prob(e, t50)
    pa = prob(e, DELAY_BAR * t50)
    rain = total(rec, "rain", h(day, -6), h(day, 6))
    refreeze = rain >= 0.05 and t6 is not None and t6 <= 30   # wet roads freezing before buses roll
    if refreeze:
        pa = max(pa, 0.35)
    return {"snow": snow, "ice": ice, "school": s_school, "carry": carry, "t6": t6, "e": e, "x": refreeze, "pc": pc, "pa": max(pa, pc)}


def chances(views, t50, delay_bar=None):
    """Blend per-forecast effective snow [(e, weight, refreeze)] into (close, delay) chances.
    Same math as blend(); tune.py uses it to try other tipping points on saved forecasts."""
    bar = DELAY_BAR if delay_bar is None else delay_bar
    w = sum(v[1] for v in views)
    pc = sum(v[1] * prob(v[0], t50) for v in views) / w
    pa = sum(v[1] * max(prob(v[0], bar * t50), 0.35 if v[2] else 0, prob(v[0], t50)) for v in views) / w
    return pc, max(0.0, pa - pc)


# ---------- sources ----------

def open_meteo(zones):
    q = {
        "latitude": ",".join(str(z["lat"]) for z in zones),
        "longitude": ",".join(str(z["lon"]) for z in zones),
        "hourly": "snowfall,precipitation,temperature_2m,weather_code",
        "models": ",".join(m[0] for m in MODELS),
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        "timezone": "America/New_York",
        "past_days": 2,
        "forecast_days": 9,
    }
    data = get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q))
    if isinstance(data, dict):
        data = [data]
    out = []
    for z, d in zip(zones, data):
        hr = d["hourly"]
        stamps = [dt.datetime.fromisoformat(t) for t in hr["time"]]
        members = {}
        for mid, label, from_precip in MODELS:
            rec = {}
            for k, t in enumerate(stamps):
                pr = hr.get(f"precipitation_{mid}", [None] * len(stamps))[k]
                tf = hr.get(f"temperature_2m_{mid}", [None] * len(stamps))[k]
                wc = hr.get(f"weather_code_{mid}", [None] * len(stamps))[k]
                sn = hr.get(f"snowfall_{mid}", [None] * len(stamps))[k]
                if pr is None or tf is None:
                    continue
                ice = pr if wc in FREEZE_CODES else 0.0
                if ice:
                    snow = 0.0
                elif from_precip or sn is None:
                    snow = pr * 10 if tf <= 33 else 0.0
                else:
                    snow = sn
                rain = max(0.0, pr - snow / 10 - ice)
                rec[t] = {"snow": snow, "ice": ice, "rain": rain, "temp": tf}
            if rec:
                members[label] = rec
        out.append(members)
    return out


DUR = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?")


def nws(z):
    """National Weather Service snow and ice for one point, spread evenly per hour."""
    pt = get(f"https://api.weather.gov/points/{z['lat']},{z['lon']}")
    p = get(pt["properties"]["forecastGridData"])["properties"]
    rec = {}

    def spread(series, key, conv):
        for v in series["values"]:
            start, dur = v["validTime"].split("/")
            m = DUR.match(dur)
            n = int(m.group(1) or 0) * 24 + int(m.group(2) or 0)
            s = dt.datetime.fromisoformat(start)
            for i in range(max(n, 1)):
                end = (s + dt.timedelta(hours=i + 1)).astimezone(TZ).replace(tzinfo=None)
                r = rec.setdefault(end, {"snow": 0.0, "ice": 0.0, "rain": 0.0, "temp": None})
                r[key] = conv(v["value"] or 0) / max(n, 1) if key != "temp" else conv(v["value"])

    spread(p["snowfallAmount"], "snow", lambda mm: mm / 25.4)
    spread(p["iceAccumulation"], "ice", lambda mm: mm / 25.4)
    spread(p["temperature"], "temp", lambda c: None if c is None else c * 9 / 5 + 32)
    return rec


# ---------- assembling ----------

def school_days(cfg, now):
    first = now.date() if now.hour < 9 else now.date() + dt.timedelta(days=1)
    days = []
    for k in range(7):
        d = first + dt.timedelta(days=k)
        why = "Weekend" if d.weekday() >= 5 else ""
        for b in cfg.get("breaks", []):
            if b["start"] <= d.isoformat() <= b["end"]:
                why = b["label"]
        days.append({"date": d.isoformat(), "dow": d.strftime("%a"),
                     "label": d.strftime("%a %b ") + str(d.day), "off": bool(why), "why": why,
                     "lead": (d - now.date()).days})
    return days


def confidence(lead, agree):
    if lead <= 2 and agree >= 0.8:
        return "High"
    if lead >= 6 or agree < 0.6:
        return "Low"
    return "Medium"


def blend(members, day, t50, lead):
    views = []
    for name, rec in members.items():
        v = score(rec, day, t50)
        if v:
            views.append((name, NWS_WEIGHT if name == NWS_LABEL else 1, v))
    if not views:
        return None
    w = sum(x[1] for x in views)
    pc = sum(x[1] * x[2]["pc"] for x in views) / w
    pa = sum(x[1] * x[2]["pa"] for x in views) / w
    pd = max(0.0, pa - pc)
    side = pa >= 0.5
    agree = sum(x[1] for x in views if (x[2]["pa"] >= 0.5) == side) / w
    snows = [x[2]["snow"] for x in views]
    t6s = [x[2]["t6"] for x in views if x[2]["t6"] is not None]
    return {
        "i": int(pc * 10 + 0.5), "d": int(pd * 10 + 0.5),
        "pc": round(pc * 100), "pd": round(pd * 100),
        "snow": round(sum(x[1] * x[2]["snow"] for x in views) / w, 1),
        "lo": round(min(snows), 1), "hi": round(max(snows), 1),
        "ice": round(sum(x[1] * x[2]["ice"] for x in views) / w, 2),
        "school": round(sum(x[1] * x[2]["school"] for x in views) / w, 1),
        "t6": round(sum(t6s) / len(t6s)) if t6s else None,
        "conf": confidence(lead, agree), "n": len(views),
        "members": [{"m": n, "snow": round(v["snow"], 1), "ice": round(v["ice"], 2), "pc": round(v["pc"] * 100)} for n, _, v in views],
        "e": [[round(v["e"], 2), wt, int(v["x"])] for _, wt, v in views],   # for scorecard.py / tune.py
    }


def build(cfg, members_by_zone, now, sample=False):
    days = school_days(cfg, now)
    zones = {}
    for z, members in zip(cfg["zones"], members_by_zone):
        row = []
        for d in days:
            day = dt.date.fromisoformat(d["date"])
            row.append(blend(members, day, z["t50"], d["lead"]))
        zones[z["id"]] = row
    return {
        "generated": now.strftime("%Y-%m-%dT%H:%M"),
        "run": now.strftime("%a %b ") + str(now.day) + now.strftime(", %-I:%M %p"),
        "sample": sample,
        "sources": [m[1] for m in MODELS] + [NWS_LABEL],
        "days": days,
        "zones": zones,
    }


def made_up_storm(cfg, now):
    """A made-up storm on the 3rd day, run through the same math, so people can see the page in action."""
    days = school_days(cfg, now)
    storm = dt.date.fromisoformat(days[2]["date"])
    clipper = dt.date.fromisoformat(days[5]["date"])
    # Heavier to the northwest, lighter at the shore, where some of it falls as ice.
    coastal = {"oce-point", "oce-seaside", "oce-lbi", "atl-island"}
    snow_at = lambda z: round(max(0.6, 6.16 * z["lat"] - 2.79 * z["lon"] - 449.27 - (2.2 if z["id"] in coastal else 0)), 1)
    ice_at = lambda z: 0.05 if z["id"] in coastal else 0.06 if z["id"] == "atl-mainland" else 0.03 if z["id"] in ("oce-south", "atl-galloway") else 0
    factors = [0.7, 0.85, 0.95, 1.0, 1.1, 1.25, 0.9]   # one per model, in MODELS order
    out = []
    for z in cfg["zones"]:
        members = {}
        assert len(factors) == len(MODELS), "add a factor for each model"
        for f, (_, label, _) in zip(factors + [1.0], MODELS + [(None, NWS_LABEL, None)]):
            rec = {}
            t = h(storm, -72)
            while t <= h(storm, 7 * 24):
                coast = z["id"] in coastal
                temp = 30 if coast else 25
                if t.date() > storm:
                    temp = 18 if t.hour < 9 and not coast else 28
                rec[t] = {"snow": 0.0, "ice": 0.0, "rain": 0.0, "temp": temp}
                t += dt.timedelta(hours=1)
            for k in range(8):   # snow from 11 PM to 7 AM
                rec[h(storm, -1 + k)]["snow"] = snow_at(z) * f / 8
                rec[h(storm, -1 + k)]["ice"] = ice_at(z) * f / 8
            for k in range(4):   # light clipper before dawn
                rec[h(clipper, 2 + k)]["snow"] = 1.1 * f / 4
            members[label] = rec
        out.append(members)
    return out


def made_up_reports(out):
    """Sample district reports that follow the sample storm's numbers."""
    path = HERE / "districts.json"
    if not path.exists():
        return {}
    districts = json.loads(path.read_text())
    reports = {}
    for k, day in enumerate(out["days"]):
        if day["off"]:
            continue
        for n, d in enumerate(districts):
            r = out["zones"][d["zone"]][k]
            if not r or d.get("auto") is False:
                continue
            roll = (n * 37 + k * 11) % 10          # spread decisions out, the same every run
            kind = "closed" if roll < r["i"] else "delayed" if roll < r["i"] + r["d"] else None
            if kind and roll % 4:                   # some districts haven't posted yet
                text = ("All schools will be closed due to the snow." if kind == "closed"
                        else "All schools will open on a two-hour delayed opening due to road conditions.")
                reports.setdefault(day["date"], []).append(
                    {"id": d["id"], "type": kind, "text": "Sample: " + text, "url": d["url"], "auto": True})
    return reports


def geo():
    src = json.loads((HERE / "nj-counties.geojson").read_text())
    cfg = json.loads((HERE / "zones.json").read_text())
    k, cx = 400, math.cos(math.radians(39.9))
    proj = lambda lon, lat: (round((lon + 75.6) * cx * k, 1), round((41.4 - lat) * k, 1))
    counties, box = [], [1e9, 1e9, -1e9, -1e9]
    for f in src["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        fips = f["properties"]["GEOID"]
        d = ""
        for poly in polys:
            for ring in poly:
                pts = [proj(*p) for p in ring]
                d += "M" + "L".join(f"{x},{y}" for x, y in pts) + "Z"
                if fips in cfg["counties"]:
                    for x, y in pts:
                        box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
        counties.append({"fips": fips, "name": f["properties"]["NAME"], "active": fips in cfg["counties"], "d": d})
    pts = {z["id"]: list(proj(z["lon"], z["lat"])) for z in cfg["zones"]}
    # Pins are 28 units wide: nudge apart any that would overlap (the forecast point itself doesn't move).
    for _ in range(300):
        moved = False
        for a in pts:
            for b in pts:
                if a < b:
                    (ax, ay), (bx, by) = pts[a], pts[b]
                    dx, dy = bx - ax, by - ay
                    d = math.hypot(dx, dy) or 0.01
                    if d < 35:
                        push = (35 - d) / 2 + 0.1
                        ux, uy = dx / d, dy / d
                        pts[a] = [ax - ux * push, ay - uy * push]
                        pts[b] = [bx + ux * push, by + uy * push]
                        moved = True
        if not moved:
            break
    pts = {k: [round(x, 1), round(y, 1)] for k, (x, y) in pts.items()}
    return {"counties": counties, "active_box": box, "points": pts}


def write(name, obj):
    (HERE / name).write_text(json.dumps(obj, separators=(",", ":")))
    print("wrote", name, (HERE / name).stat().st_size, "bytes")


def main():
    cfg = json.loads((HERE / "zones.json").read_text())
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    if "--geo" in sys.argv:
        write("geo.json", geo())
        return
    if "--sample" in sys.argv:
        out = build(cfg, made_up_storm(cfg, now), now, sample=True)
        out["reports"] = made_up_reports(out)
        write("sample.json", out)
        return
    try:
        old = json.loads((HERE / "data.json").read_text())
        age = now - dt.datetime.fromisoformat(old["generated"])
    except (OSError, ValueError, KeyError):
        old, age = None, None
    if "--if-due" in sys.argv and old:
        mode = "storm" if storm_in_sight(old) else "quiet"
        if age < dt.timedelta(minutes=FRESH_MINUTES[mode]):
            print(f"forecast is {int(age.total_seconds() // 60)} minutes old "
                  f"({'snow or ice in sight' if mode == 'storm' else 'quiet week'}): not due yet")
            return
    try:
        members_by_zone = open_meteo(cfg["zones"])
    except Exception as e:
        if old and age < dt.timedelta(hours=KEEP_HOURS):
            # Open-Meteo busy or down: the site keeps showing the last forecast and its time
            print(f"::warning::Open-Meteo unavailable ({e}); keeping the forecast from {old['run']}")
            return
        raise
    for z, members in zip(cfg["zones"], members_by_zone):
        try:
            members[NWS_LABEL] = nws(z)
        except Exception as e:
            print("NWS skipped for", z["id"], e, file=sys.stderr)
    write("data.json", build(cfg, members_by_zone, now))


if __name__ == "__main__":
    main()

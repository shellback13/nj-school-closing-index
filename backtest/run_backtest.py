#!/usr/bin/env python3
"""Backtest: run today's formula on what the forecasts said the day before past school days,
and compare with what districts actually posted.

  python3 backtest/get_alert_history.py   # once: past alert banners -> alert_history.json
  python3 backtest/run_backtest.py        # -> backtest/report.md, backtest/results.json

Forecasts: Open-Meteo's Previous Runs API, "previous_day1" = the run about 24 hours before
each hour (so roughly what the forecast said the morning before). HRRR, RRFS and the National
Weather Service have no archive, so the backtest uses GFS, ECMWF, AIFS, ICON and GEM.
Closings: districts whose websites keep an alert history (Apptegy sites), counted only in
winters when the district posted at least one weather notice; no notice = open.
"""
import collections
import datetime as dt
import json
import math
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build_index as bi
import check_closings as cc

WINTERS = [("2024-25", dt.date(2024, 12, 1), dt.date(2025, 3, 20)),
           ("2025-26", dt.date(2025, 12, 1), dt.date(2026, 3, 20))]
# Days most districts were closed anyway: winter break, MLK Day, Presidents' Day
HOLIDAYS = [(dt.date(2024, 12, 23), dt.date(2025, 1, 1)), (dt.date(2025, 1, 20),) * 2, (dt.date(2025, 2, 17),) * 2,
            (dt.date(2025, 12, 24), dt.date(2026, 1, 2)), (dt.date(2026, 1, 19),) * 2, (dt.date(2026, 2, 16),) * 2]
MODELS = [("gfs_seamless", "GFS", False), ("ecmwf_ifs025", "ECMWF", True), ("ecmwf_aifs025_single", "AIFS", True),
          ("icon_seamless", "ICON", False), ("gem_seamless", "GEM", False)]
LEADS = {"day1": "_previous_day1"}
CACHE = HERE / "cache"


def school_days():
    for name, a, b in WINTERS:
        d = a
        while d <= b:
            if d.weekday() < 5 and not any(h[0] <= d <= h[1] for h in HOLIDAYS):
                yield name, d
            d += dt.timedelta(days=1)


def fetch(zones, lead):
    """Cached per model and winter; Open-Meteo's free tier allows a few of these big requests a minute."""
    import time, urllib.error
    CACHE.mkdir(exist_ok=True)
    suf = LEADS[lead]
    out = {z["id"]: {} for z in zones}
    for mid, label, _ in MODELS:
        for wname, a, b in WINTERS:
            f = CACHE / f"{lead}_{mid}_{wname}.json"
            if not f.exists():
                q = {"latitude": ",".join(str(z["lat"]) for z in zones), "longitude": ",".join(str(z["lon"]) for z in zones),
                     "hourly": ",".join(v + suf for v in ("snowfall", "precipitation", "temperature_2m", "weather_code")),
                     "models": mid, "start_date": (a - dt.timedelta(days=2)).isoformat(), "end_date": b.isoformat(),
                     "timezone": "America/New_York", "precipitation_unit": "inch", "temperature_unit": "fahrenheit"}
                url = "https://previous-runs-api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q)
                for wait in (0, 70, 140, 300, 600):
                    time.sleep(wait)
                    try:
                        req = urllib.request.Request(url, headers=bi.UA)
                        with urllib.request.urlopen(req, timeout=120) as r:
                            f.write_text(r.read().decode())
                        break
                    except urllib.error.HTTPError as e:
                        if e.code != 429:
                            raise
                        print("  rate limited, waiting", flush=True)
                else:
                    raise SystemExit("Open-Meteo kept refusing; run again later (finished parts are cached)")
                print("fetched", lead, label, wname, flush=True)
                time.sleep(35)
            data = json.loads(f.read_text())
            for z, d in zip(zones, data if isinstance(data, list) else [data]):
                hr = d["hourly"]
                rec = out[z["id"]].setdefault(label, {})
                for k, t in enumerate(hr["time"]):
                    rec[t] = [hr[v + suf][k] for v in ("snowfall", "precipitation", "temperature_2m", "weather_code")]
    return out


def members_for(raw):
    """Same conversion as build_index.open_meteo."""
    members = {}
    for _, label, from_precip in MODELS:
        rec = {}
        for t, (sn, pr, tf, wc) in raw.get(label, {}).items():
            if pr is None or tf is None:
                continue
            ice = pr if wc in bi.FREEZE_CODES else 0.0
            snow = 0.0 if ice else (pr * 10 if tf <= 33 else 0.0) if (from_precip or sn is None) else sn
            rec[dt.datetime.fromisoformat(t)] = {"snow": snow, "ice": ice, "rain": max(0.0, pr - snow / 10 - ice), "temp": tf}
        if rec:
            members[label] = rec
    return members


def outcomes(districts, wintry):
    """{(district id, date): kind} from past banners, and the districts that posted weather notices each winter."""
    hist = json.loads((HERE / "alert_history.json").read_text())
    got, active = {}, collections.defaultdict(set)
    winter_of = {d: w for w, d in school_days()}
    for did, x in hist.items():
        for b in x["banners"]:
            if not b.get("published"):
                continue
            pub = dt.datetime.fromisoformat(b["published"]).astimezone(cc.TZ).replace(tzinfo=None)
            early = pub.date() if 4 <= pub.hour < 10 else None
            text = "<div>" + (b.get("title") or "") + ". " + (b.get("content") or "") + "</div>"
            for d, kind, _ in cc.read_page(text, pub, lambda d, did=did: wintry(did, d), relative=True, fallback_day=early):
                if d in winter_of:
                    rank = {"closed": 3, "virtual": 3, "delayed": 2, "early": 1}
                    k = "closed" if kind == "virtual" else kind
                    if rank[k] > rank.get(got.get((did, d)), 0):
                        got[(did, d)] = k
                    if k in ("closed", "delayed"):
                        active[winter_of[d]].add(did)
    return got, active


def run(cfg, districts, fc, scale=1.0, delay_bar=None):
    """Forecast per (zone, date) with tipping points scaled by `scale`."""
    old = bi.DELAY_BAR
    if delay_bar:
        bi.DELAY_BAR = delay_bar
    res = {}
    for z in cfg["zones"]:
        mem = fc[z["id"]]
        for _, d in school_days():
            r = bi.blend(mem, d, z["t50"] * scale, 1)
            if r:
                res[(z["id"], d)] = r
    bi.DELAY_BAR = old
    return res


def loss(pairs):
    """Average log loss over (pc, pd, outcome) triples, outcome in closed/delayed/open."""
    tot = 0.0
    for pc, pd, o in pairs:
        p = {"closed": pc, "delayed": pd, "open": 1 - pc - pd}[o]
        tot -= math.log(min(max(p, 0.01), 0.99))
    return tot / max(len(pairs), 1)


def main():
    cfg = json.loads((ROOT / "zones.json").read_text())
    districts = {d["id"]: d for d in json.loads((ROOT / "districts.json").read_text())}
    zname = {z["id"]: z["name"] for z in cfg["zones"]}
    fcs = {lead: {z: members_for(raw) for z, raw in fetch(cfg["zones"], lead).items()} for lead in LEADS}
    base = run(cfg, districts, fcs["day1"])
    def wintry(did, d):
        r = base.get((districts[did]["zone"], d))
        return bool(r) and (r["snow"] >= 0.3 or r["ice"] >= 0.02 or r["hi"] >= 1 or r["pc"] + r["pd"] >= 15)
    got, active = outcomes(districts, wintry)
    rows = []   # one per active district per school day
    for w, d in school_days():
        for did in active[w]:
            z = districts[did]["zone"]
            if (z, d) in base:
                rows.append((did, z, d, got.get((did, d), "open")))

    # rows for tune.py: per-forecast effective snow, so other tipping points can be tried
    keep = []
    for did, z, d, o in rows:
        o2 = "open" if o == "early" else o
        e = base[(z, d)]["e"]
        if o2 != "open" or any(v[0] > 0 for v in e):
            keep.append({"date": d.isoformat(), "id": did, "zone": z, "county": districts[did]["county"], "e": e, "o": o2, "src": "backtest"})
    (HERE / "rows.json").write_text(json.dumps(keep, separators=(",", ":")))

    def pairs(res):
        return [(res[(z, d)]["pc"] / 100, res[(z, d)]["pd"] / 100, "open" if o == "early" else o) for _, z, d, o in rows]

    # fit: one scale for every tipping point, then the delay bar
    scales = [round(0.5 + 0.05 * k, 2) for k in range(31)]
    fits = {}
    for lead in LEADS:
        fits[lead] = {s: loss(pairs(run(cfg, districts, fcs[lead], s))) for s in scales}
    best = min(fits["day1"], key=fits["day1"].get)
    bars = {b: loss(pairs(run(cfg, districts, fcs["day1"], best, b))) for b in (0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6)}
    best_bar = min(bars, key=bars.get)
    # per county: a scale on top of the overall one, only where there were storm days
    county = {}
    for c, cname in cfg["counties"].items():
        sub = [r for r in rows if districts[r[0]]["county"] == c]
        if not sub:
            continue
        storms = len({r[2] for r in sub if r[3] in ("closed", "delayed")})
        f = {}
        for s in scales:
            res = run(cfg, districts, fcs["day1"], s)
            f[s] = loss([(res[(z, d)]["pc"] / 100, res[(z, d)]["pd"] / 100, "open" if o == "early" else o) for _, z, d, o in sub])
        county[cname] = {"districts": len({r[0] for r in sub}), "storm_days": storms, "best_scale": min(f, key=f.get)}

    # storm-day table: days with any closing/delay, or a forecast that said likely
    res1 = base
    days = sorted({r[2] for r in rows if r[3] in ("closed", "delayed")} |
                  {d for (z, d), r in res1.items() if r["pc"] >= 30 and any(x[1] == z for x in rows)})
    table = []
    for d in days:
        sub = [r for r in rows if r[2] == d]
        n = len(sub)
        c = sum(r[3] == "closed" for r in sub)
        dl = sum(r[3] == "delayed" for r in sub)
        zs = sorted({r[1] for r in sub})
        avg = lambda k, res: round(sum(res[(r[1], d)][k] for r in sub) / n) if n else 0
        snow = round(sum(res1[(r[1], d)]["snow"] for r in sub) / n, 1) if n else 0
        table.append({"date": d.isoformat(), "dow": d.strftime("%a"), "districts": n, "closed": c, "delayed": dl,
                      "snow_day_before": snow,
                      "our_close": avg("pc", res1), "our_delay": avg("pd", res1), "zones": [zname[z] for z in zs]})
    out = {"rows": len(rows), "districts": len({r[0] for r in rows}), "storm_district_days": sum(r[3] in ("closed", "delayed") for r in rows),
           "fit_day1": fits["day1"], "best_scale": best, "delay_bars": bars, "best_delay_bar": best_bar,
           "now_loss": fits["day1"][1.0], "best_loss": fits["day1"][best], "county": county, "days": table}
    (HERE / "results.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k not in ("days", "fit_day1")}, indent=1))
    for t in table:
        print(t["date"], t["dow"], f"n={t['districts']:2} closed={t['closed']:2} delayed={t['delayed']:2}",
              f"snow(day before)={t['snow_day_before']}\"", f"we said close {t['our_close']}% delay {t['our_delay']}%")


_rc = {}
def run_cache(cfg, districts, fcs, lead):
    if lead not in _rc:
        _rc[lead] = run(cfg, districts, fcs[lead])
    return _rc[lead]


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Checks the tipping points against real decisions and writes history/tuning.md.

Evidence: past winters (backtest/rows.json, from backtest/run_backtest.py) and this winter's
scorecard (history/forecasts.json + history/outcomes.json, from scorecard.py).
For each district on each school day: what we said the night before (chance of a closing,
chance of a delay) and what it posted (closed, delayed, or nothing = open).

It only suggests; nothing changes until zones.json is edited by hand. A suggestion needs
enough storms behind it (MIN_STORM_DAYS) and moves a tipping point at most 25% at a time.
"""
import collections
import datetime as dt
import json
import math
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_index as bi

TZ = ZoneInfo("America/New_York")
MIN_STORM_DAYS = 3        # days with at least one closing or delay
MIN_GAIN = 0.03           # suggested settings must fit at least 3% better
STEP = (0.75, 1.25)       # most a tipping point moves per suggestion
COUNTY_NAMES = {}
SCALES = [round(0.5 + 0.05 * k, 2) for k in range(31)]
BARS = [0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6]


def rows_season(cfg, districts):
    try:
        fc = json.loads((HERE / "history" / "forecasts.json").read_text())
        oc = json.loads((HERE / "history" / "outcomes.json").read_text())
    except (OSError, ValueError):
        return []
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    rows = []
    for date, f in fc.items():
        d = dt.date.fromisoformat(date)
        if d > now.date() or (d == now.date() and now.hour < 10):
            continue                       # decisions not all in yet
        snap = f.get("eve") or f.get("am")
        o = oc.get(date)
        if not snap or not o or not o.get("read"):
            continue
        for did in o["read"]:
            x = districts.get(did)
            if not x or x.get("auto") is False or x["zone"] not in snap:
                continue
            k = o["posted"].get(did, "open")
            k = "closed" if k == "virtual" else "open" if k == "early" else k
            e = snap[x["zone"]][5] if len(snap[x["zone"]]) > 5 else []
            if e and (k != "open" or any(v[0] > 0 for v in e)):
                rows.append({"date": date, "id": did, "zone": x["zone"], "county": x["county"], "e": e, "o": k, "src": "season"})
    return rows


def rows_backtest():
    try:
        return json.loads((HERE / "backtest" / "rows.json").read_text())
    except (OSError, ValueError):
        return []


def loss(rows, t50s, scale=1.0, bar=None):
    if not rows:
        return 0.0
    tot = 0.0
    for r in rows:
        pc, pd = bi.chances(r["e"], t50s[r["zone"]] * scale, bar)
        p = {"closed": pc, "delayed": pd, "open": 1 - pc - pd}[r["o"]]
        tot -= math.log(min(max(p, 0.01), 0.99))
    return tot / len(rows)


def fit(rows, t50s):
    now_l = loss(rows, t50s)
    best_s = min(SCALES, key=lambda s: loss(rows, t50s, s))
    best_b = min(BARS, key=lambda b: loss(rows, t50s, best_s, b))
    return now_l, best_s, best_b, loss(rows, t50s, best_s, best_b)


def storm_days(rows):
    return sorted({r["date"] for r in rows if r["o"] != "open"})


def day_table(rows, t50s, zname):
    lines = ["| Date | Districts | Closed | Delayed | Our closing chance | Our delay chance | Counties |", "|---|---|---|---|---|---|---|"]
    by = collections.defaultdict(list)
    for r in rows:
        by[r["date"]].append(r)
    for date in sorted(by):
        sub = by[date]
        ch = [bi.chances(r["e"], t50s[r["zone"]]) for r in sub]
        c = sum(r["o"] == "closed" for r in sub)
        dl = sum(r["o"] == "delayed" for r in sub)
        pc = sum(x[0] for x in ch) / len(ch)
        pd = sum(x[1] for x in ch) / len(ch)
        if c + dl == 0 and pc + pd < 0.25:
            continue
        d = dt.date.fromisoformat(date)
        areas = ", ".join(sorted({COUNTY_NAMES.get(r["county"], r["county"]) for r in sub}))
        lines.append(f"| {d:%a %b %-d, %Y} | {len(sub)} | {c} | {dl} | {pc:.0%} | {pd:.0%} | {areas} |")
    return lines


def calibration(rows, t50s):
    buckets = [(0, .1), (.1, .3), (.3, .6), (.6, 1.01)]
    out = ["| We said (closing) | District-days | Actually closed |", "|---|---|---|"]
    for a, b in buckets:
        sub = [r for r in rows if a <= bi.chances(r["e"], t50s[r["zone"]])[0] < b]
        if sub:
            out.append(f"| {a:.0%} to {min(b, 1):.0%} | {len(sub)} | {sum(r['o'] == 'closed' for r in sub) / len(sub):.0%} |")
    return out


def section(title, rows, cfg, t50s, zname):
    s = storm_days(rows)
    out = [f"## {title}", ""]
    if not rows:
        return out + ["No data yet.", ""]
    n_storm = sum(r["o"] != "open" for r in rows)
    out += [f"{len({r['id'] for r in rows})} districts, {len(s)} days with a closing or delay, "
            f"{n_storm} district closings/delays in all.", ""]
    out += day_table(rows, t50s, zname) + [""]
    out += ["How often a closing happened, by what we said:", ""] + calibration(rows, t50s) + [""]
    return out


def main():
    cfg = json.loads((HERE / "zones.json").read_text())
    districts = {d["id"]: d for d in json.loads((HERE / "districts.json").read_text())}
    t50s = {z["id"]: z["t50"] for z in cfg["zones"]}
    COUNTY_NAMES.update(cfg["counties"])
    zname = {z["id"]: z["name"] for z in cfg["zones"]}
    back, season = rows_backtest(), rows_season(cfg, districts)
    rows = back + season
    out = ["# Tuning report", "",
           "What we forecast the night before vs. what districts posted. Written by tune.py on every update; "
           "suggestions only, nothing changes until zones.json is edited.", ""]

    # overall suggestion
    out += ["## Suggestion", ""]
    days = storm_days(rows)
    if len(days) < MIN_STORM_DAYS:
        out += [f"Not enough storms yet ({len(days)} of {MIN_STORM_DAYS} needed). Keep the current tipping points.", ""]
    else:
        now_l, s, b, best_l = fit(rows, t50s)
        s = min(max(s, STEP[0]), STEP[1])
        best_l = loss(rows, t50s, s, b)
        gain = (now_l - best_l) / now_l if now_l else 0
        suggest = not (gain < MIN_GAIN or (abs(s - 1) < 0.05 and abs(b - bi.DELAY_BAR) < 0.05))
        if not suggest:
            out += [f"Keep the current tipping points: changing them would fit past decisions only {gain:.0%} better.", ""]
        else:
            more = "need more snow to close (raise them)" if s > 1 else "close with less snow than we assumed (lower them)"
            out += [f"Districts {more}: multiply every tipping point by **{s:.2f}**"
                    + (f", and set the delayed-opening bar (DELAY_BAR in build_index.py) to **{b}** of the closing tipping point (now {bi.DELAY_BAR})" if abs(b - bi.DELAY_BAR) >= 0.05 else "")
                    + f". Fits past decisions {gain:.0%} better.", ""]
        # by county, on top of the overall change
        out += ["By county (only counties with storm days):", "", "| County | Districts | Storm days | Best multiplier |", "|---|---|---|---|"]
        for c, cname in cfg["counties"].items():
            sub = [r for r in rows if r["county"] == c]
            sd = storm_days(sub)
            if not sd:
                continue
            bs = min(SCALES, key=lambda x: loss(sub, t50s, x))
            note = "" if len(sd) >= MIN_STORM_DAYS else " (too few storms to act on)"
            out.append(f"| {cname} | {len({r['id'] for r in sub})} | {len(sd)} | {bs:.2f}{note} |")
        out.append("")
        if suggest:
            out += ["Suggested tipping points:", "", "| Area | Now | Suggested |", "|---|---|---|"]
            for z in cfg["zones"]:
                new = round(z["t50"] * s * 4) / 4
                if new != z["t50"]:
                    out.append(f"| {z['name']} | {z['t50']}\" | {new}\" |")
            out.append("")

    out += section("This winter", season, cfg, t50s, zname)
    out += section("Past winters (backtest)", back, cfg, t50s, zname)
    out += ["## Notes", "",
            "- Past winters use archived model forecasts from about a day before (GFS, ECMWF, AIFS, ICON, GEM); "
            "HRRR, RRFS and the National Weather Service keep no archive, so this winter's live forecasts are a better test.",
            "- A district counts only on days its website was read (this winter) or in winters when it posted at least one "
            "weather notice (past winters). Nothing posted = open. Virtual days count as closings; early dismissals as open.",
            "- Only some districts keep an alert history, so past winters cover about 20 districts, mostly in Burlington, Ocean and Camden.", ""]
    (HERE / "history").mkdir(exist_ok=True)
    (HERE / "history" / "tuning.md").write_text("\n".join(out))
    print("\n".join(out[:12]))


if __name__ == "__main__":
    main()

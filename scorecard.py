#!/usr/bin/env python3
"""Daily scorecard: keeps what we forecast for each school day and what districts posted,
so the tipping points can be checked against real decisions as the winter goes.

Runs after build_index.py and check_closings.py in every hourly update:
  history/forecasts.json  {date: {"eve": {zone: [close %, delay %, snow, ice, 6 AM temp, [[effective snow, weight, refreeze] per forecast]]}, "eve_at": time,
                                  "am": {...}, "am_at": time}}
      eve = last forecast made before 10 PM the night before; am = last one made before 6 AM that day
  history/outcomes.json   {date: {"posted": {district: closed|delayed|virtual|early}, "read": [districts read
                                  between 3 PM the day before and 10 AM]}}
tune.py turns these into suggestions.
"""
import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
HIST = HERE / "history"
TZ = ZoneInfo("America/New_York")
RANK = {"closed": 4, "virtual": 3, "delayed": 2, "early": 1}


def load(name, default):
    try:
        return json.loads((HIST / name).read_text())
    except (OSError, ValueError):
        return default


def save(name, obj):
    HIST.mkdir(exist_ok=True)
    (HIST / name).write_text(json.dumps(obj, separators=(",", ":"), sort_keys=True))


def main():
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    today = now.date()
    stamp = now.strftime("%Y-%m-%dT%H:%M")
    data = json.loads((HERE / "data.json").read_text())
    forecasts = load("forecasts.json", {})
    for k, day in enumerate(data["days"]):
        if day["off"]:
            continue
        d = dt.date.fromisoformat(day["date"])
        slot = "eve" if d == today + dt.timedelta(days=1) and now.hour < 22 else \
               "am" if d == today and now.hour < 6 else None
        if not slot:
            continue
        snap = {}
        for z, row in data["zones"].items():
            r = row[k]
            if r:
                snap[z] = [r["pc"], r["pd"], r["snow"], r["ice"], r["t6"], r.get("e", [])]
        if snap:
            f = forecasts.setdefault(day["date"], {})
            f[slot], f[slot + "_at"] = snap, stamp

    outcomes = load("outcomes.json", {})
    try:
        status = json.loads((HERE / "status.json").read_text())
    except (OSError, ValueError):
        status = None
    if status:
        checked = dt.datetime.fromisoformat(status["checked"])
        for date, reports in status.get("reports", {}).items():
            d = dt.date.fromisoformat(date)
            if d > today + dt.timedelta(days=1):
                continue
            o = outcomes.setdefault(date, {"posted": {}, "read": []})
            for r in reports:
                if RANK.get(r["type"], 0) > RANK.get(o["posted"].get(r["id"]), 0):
                    o["posted"][r["id"]] = r["type"]
        # which districts we could actually read in each decision window (3 PM day before to 10 AM)
        for d in (today, today + dt.timedelta(days=1)):
            if dt.datetime.combine(d, dt.time()) - dt.timedelta(hours=9) <= checked <= dt.datetime.combine(d, dt.time(10)):
                o = outcomes.setdefault(d.isoformat(), {"posted": {}, "read": []})
                o["read"] = sorted(set(o["read"]) | set(status.get("seen", {})))
    # keep the season (and last season) only
    cut = (today - dt.timedelta(days=550)).isoformat()
    forecasts = {k: v for k, v in forecasts.items() if k >= cut}
    outcomes = {k: v for k, v in outcomes.items() if k >= cut}
    save("forecasts.json", forecasts)
    save("outcomes.json", outcomes)
    print(f"scorecard: {len(forecasts)} forecast days, {len(outcomes)} outcome days")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Sends alerts to people who signed up for an area: phone/computer notifications (web push)
and email. Runs in the GitHub workflow after the forecast and the closings check.

What triggers an alert, per area and school day (at most a few per storm):
  - the chance (closing or delayed opening, whichever is higher) first reaches 5, 7 or 9 out of 10,
    for today (before 7 AM), tomorrow or the day after, between 6 AM and 10 PM;
  - an evening outlook for tomorrow, between 7 and 10 PM, if either chance is 3 or more;
  - "chances dropped" if an alerted day falls back to 2 or less;
  - a district that serves the subscriber's town (or any district in the area, if no town)
    posts a closing, delayed opening, virtual day or early dismissal for today or tomorrow,
    between 5 AM and 10 PM.
What was already sent is kept in history/alerts.json (no personal data), so nothing repeats.

Sign-ups live in the Cloudflare Worker (notify/worker.js), read with the admin token.
Environment: NOTIFY_URL, NOTIFY_ADMIN_TOKEN, VAPID_PRIVATE_KEY (PEM); for email BREVO_KEY, FROM_EMAIL.

  python3 alerts.py              # normal run
  python3 alerts.py --dry-run    # print what would be sent; send and save nothing
  python3 alerts.py --test TOKEN # send a test alert to one sign-up (token from the list)
"""
import datetime as dt
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TZ = ZoneInfo("America/New_York")
SITE = "https://shellback13.github.io/nj-school-closing-index/"
STATE = HERE / "history" / "alerts.json"
LEVELS = (5, 7, 9)
SAY = {5: "is a toss-up", 6: "is a toss-up", 7: "likely", 8: "likely", 9: "very likely", 10: "very likely"}
KIND = {"closed": "Closed", "delayed": "Delayed opening", "virtual": "Virtual day", "early": "Early dismissal"}
EMAIL_DAILY_CAP = 280          # Brevo's free plan sends 300 a day


def api(path, body=None):
    req = urllib.request.Request(os.environ["NOTIFY_URL"].rstrip("/") + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"authorization": "Bearer " + os.environ["NOTIFY_ADMIN_TOKEN"], "content-type": "application/json",
                                          "user-agent": "nj-school-closing-index alerts"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load(name, default):
    try:
        return json.loads((HERE / name).read_text())
    except (OSError, ValueError):
        return default


def plan(now, data, status, zones, districts, state):
    """-> (zone items, district items, new state). Items: {title, body, url, tag}."""
    zone_items, dist_items = {}, {}
    hour = now.hour
    days = {d["date"]: (k, d) for k, d in enumerate(data["days"])}
    for k, d in enumerate(data["days"]):
        if d["off"] or d.get("lead") not in (0, 1, 2) or (d["lead"] == 0 and hour >= 7):
            continue
        st = state.setdefault(d["date"], {"lvl": {}, "eve": [], "posted": []})
        last = st.setdefault("last", {})
        dow = d["label"].split(" ")[0]
        for z, row in data["zones"].items():
            r = row[k] if k < len(row) else None
            if not r or z not in zones:
                continue
            i, dl, v = r["i"], r["d"], max(r["i"], r["d"])
            prev = st["lvl"].get(z, 0)
            reached = max([L for L in LEVELS if v >= L], default=0)
            what = f'{r["pc"]}% chance of a closing, {r["pd"]}% of a delayed opening for {d["label"]}.'
            snow = f' About {r["snow"]}" of snow overnight' + (", plus some ice." if r.get("ice", 0) > 0 else ".") if r["snow"] >= 0.1 else (" Some ice expected." if r.get("ice", 0) > 0 else "")
            url = SITE + "#" + z
            if d["lead"] == 1 and 19 <= hour < 22 and z not in st["eve"] and (i >= 3 or dl >= 3) and last.get(z) != [i, dl]:
                zone_items.setdefault(z, []).append({"rank": 2, "src": "forecast", "title": f"Forecast for tomorrow ({dow}): {i}/10 for a closing, {dl}/10 for a delay",
                                                     "body": "{place}: " + what + snow, "url": url, "tag": f"{z}-{d['date']}"})
                st["eve"].append(z)
                st["lvl"][z], last[z] = max(prev, reached), [i, dl]
            elif reached > prev and 6 <= hour < 22:
                big = "closing" if i >= dl else "delayed opening"
                zone_items.setdefault(z, []).append({"rank": 3, "src": "forecast", "title": f"Forecast: {dow} {big} {SAY[v]} ({v}/10)",
                                                     "body": "{place}: " + what + snow, "url": url, "tag": f"{z}-{d['date']}"})
                st["lvl"][z], last[z] = reached, [i, dl]
            elif prev >= LEVELS[0] and v <= 2 and 6 <= hour < 22:
                zone_items.setdefault(z, []).append({"rank": 1, "src": "forecast", "title": f"Forecast: chances dropped for {dow}",
                                                     "body": "{place}: now " + what, "url": url, "tag": f"{z}-{d['date']}"})
                st["lvl"][z], last[z] = 0, [i, dl]
    # district postings for today and tomorrow
    if 5 <= hour < 22:
        byid = {x["id"]: x for x in districts}
        for date, reports in (status or {}).get("reports", {}).items():
            if date not in days or days[date][1].get("lead") not in (0, 1):
                continue
            st = state.setdefault(date, {"lvl": {}, "eve": [], "posted": []})
            dow = days[date][1]["label"].split(" ")[0]
            for r in reports:
                key = f'{r["id"]}:{r["type"]}'
                x = byid.get(r["id"])
                if key in st["posted"] or not x or r["type"] not in KIND:
                    continue
                st["posted"].append(key)
                text = (r.get("text") or "").strip()
                dist_items.setdefault(r["id"], []).append({"rank": 4, "src": "district", "title": f'{x["name"]} posted: {KIND[r["type"]]} {dow}',
                    "body": f'“{text[:160]}{"…" if len(text) > 160 else ""}”' if text else f'Posted on the district website for {days[date][1]["label"]}.',
                    "url": r.get("url") or x.get("url") or SITE, "tag": f'{r["id"]}-{date}'})
    cut = (now.date() - dt.timedelta(days=14)).isoformat()
    return zone_items, dist_items, {k: v for k, v in state.items() if k >= cut}


def served_by(town, zone, districts):
    if not town:
        return {x["id"] for x in districts if zone in x.get("zones", [x["zone"]])}
    own = {x["id"] for x in districts if town in x["towns"]}
    return own | {x["id"] for x in districts if town in x.get("also_from", [])}


def areas_of(s, zones):
    """A sign-up's areas, [{zone, town}], up to 5 (older sign-ups have one zone/town)."""
    return [a for a in (s.get("areas") or [{"zone": s["zone"], "town": s.get("town")}]) if a.get("zone") in zones]


def for_sub(s, zone_items, dist_items, zones, districts):
    """-> (place label, items for this sign-up). With several areas, each area alert's title says where."""
    areas, items, seen = areas_of(s, zones), [], set()
    towns = {}                           # zone -> towns asked for in it (two towns in one area get its alert once)
    for a in areas:
        towns.setdefault(a["zone"], []).append(a.get("town"))
    for z, ts in towns.items():
        named = [t for t in ts if t]
        here = " & ".join(named) if named and None not in ts else ""
        place = f'{here} ({zones[z]})' if here else zones[z]
        for it in zone_items.get(z, []):
            it = dict(it, body=it["body"].replace("{place}", place))
            if len(towns) > 1:
                it["title"] = f'{here or zones[z]} · {it["title"]}'
            items.append(it)
    for a in areas:
        for did in served_by(a.get("town"), a["zone"], districts):
            if did not in seen:          # a district serving two of the areas is sent once
                seen.add(did)
                items += dist_items.get(did, [])
    label = ", ".join(a.get("town") or zones[a["zone"]] for a in areas)
    return label, sorted(items, key=lambda it: -it["rank"])


_vapid = None


def push(s, items):
    global _vapid
    from pywebpush import webpush, WebPushException
    if _vapid is None:   # the secret is a PEM; pywebpush only parses raw or DER strings itself
        from py_vapid import Vapid
        _vapid = Vapid.from_pem(os.environ["VAPID_PRIVATE_KEY"].strip().encode())
    top = items[0]
    body = top["body"] if len(items) == 1 else "\n".join(it["title"] for it in items[:4])
    payload = {"title": top["title"] if len(items) == 1 else f'{top["title"]} (+{len(items) - 1} more)', "body": body,
               "url": top["url"] if top["url"].startswith(SITE) else SITE + "#" + s["zone"], "tag": top["tag"]}
    try:
        webpush({"endpoint": s["addr"], "keys": s["keys"]}, json.dumps(payload), vapid_private_key=_vapid,
                vapid_claims={"sub": "https://shellback13.github.io"}, ttl=6 * 3600, headers={"Urgency": "high"})
        return "sent"
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        return "gone" if code in (404, 410) else f"failed {code}"


def email(s, place, items, note=None):
    esc = lambda t: str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    unsub = os.environ["NOTIFY_URL"].rstrip("/") + "/unsubscribe?t=" + s["token"]
    subject = items[0]["title"] if len(items) == 1 else f'{items[0]["title"]} (+{len(items) - 1} more)'
    if note:
        subject = "[Sample] " + subject
    # what the district said (official) and what we forecast (not official) go in separate boxes, so they can't be mixed up
    def block(its, head, sub, color, bg, link):
        if not its:
            return ""
        rows = "".join(f'<h2 style="font-size:16.5px;margin:12px 0 3px">{esc(it["title"])}</h2><p style="margin:0">{esc(it["body"])}</p>'
                       f'<p style="margin:4px 0 0"><a href="{esc(it["url"])}">{link}</a></p>' for it in its)
        return (f'<div style="border-left:5px solid {color};background:{bg};border-radius:8px;padding:10px 14px 12px;margin:14px 0">'
                f'<p style="margin:0;font-weight:700;color:{color};text-transform:uppercase;letter-spacing:.04em;font-size:12.5px">{head}</p>'
                f'<p style="margin:2px 0 0;color:#566676;font-size:13px">{sub}</p>{rows}</div>')
    posted = [it for it in items if it.get("src") == "district"]
    ours = [it for it in items if it.get("src") == "forecast"]
    other = [it for it in items if it.get("src") not in ("district", "forecast")]   # e.g. a test message
    html = ("".join(f'<h2 style="font-size:16.5px;margin:12px 0 3px">{esc(it["title"])}</h2><p style="margin:0">{esc(it["body"])}</p>' for it in other)
            + block(posted, "Posted by the school district", "Official: what the district announced on its website.",
                  "#b3261e", "#fdf1f0", "See the district's post")
            + block(ours, "NJ School Closing Index forecast", "Our prediction from the weather forecast, not a decision by any school.",
                    "#0f4c8a", "#eef4fa", "See the forecast"))
    if note:
        html = f'<p style="background:#fff4c2;border-radius:8px;padding:8px 12px;margin:0 0 6px;font-size:14px">{esc(note)}</p>' + html
    html = (f'<div style="font:15px/1.5 system-ui,sans-serif;color:#0f1d2b;max-width:560px">{html}'
            f'<p style="margin-top:22px"><a href="{SITE}#{s["zone"]}" style="background:#0f4c8a;color:#fff;padding:9px 14px;border-radius:8px;text-decoration:none">Open the forecast</a></p>'
            f'<p style="color:#566676;font-size:12.5px;margin-top:22px">You get these because you signed up for alerts for {esc(place)} on the NJ School Closing Index. '
            f'Only your school district can close or delay school; our forecast is a prediction, and automatic reports of district posts can be late. <a href="{unsub}">Unsubscribe</a></p></div>')
    part = lambda its, head: (head + "\n\n" + "\n\n".join(f'{it["title"]}\n{it["body"]}\n{it["url"]}' for it in its) + "\n\n") if its else ""
    text = ("".join(f'{it["title"]}\n{it["body"]}\n\n' for it in other) + part(posted, "POSTED BY THE SCHOOL DISTRICT (official)") + part(ours, "NJ SCHOOL CLOSING INDEX FORECAST (a prediction, not a school decision)")
            + f"Forecast: {SITE}#{s['zone']}\nUnsubscribe: {unsub}\n")
    if note:
        text = note + "\n\n" + text
    body = {"sender": {"email": os.environ["FROM_EMAIL"], "name": "NJ School Closing Index"}, "to": [{"email": s["addr"]}],
            "subject": subject, "htmlContent": html, "textContent": text,
            "headers": {"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}}
    req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(body).encode(), method="POST",
                                 headers={"api-key": os.environ["BREVO_KEY"], "content-type": "application/json", "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30):
            return "sent"
    except Exception as e:
        why = ""
        try:
            why = json.loads(e.read()).get("message", "")[:200]   # Brevo's reason (never contains the address)
        except Exception:
            pass
        if why:
            print(f"::warning::Brevo said: {why}")
        return f"failed {getattr(e, 'code', type(e).__name__)}"


SAMPLE_NOTE = "Sample only: a made-up storm, to show what alerts look like. No storm is coming."


def sample_storm(zones, districts):
    """For --test ... --sample: the made-up storm in sample.json, planned as if it were 6 PM the evening before its
    biggest day, with every district posting a closing for that day. -> (zone items, district items)."""
    data = json.loads((HERE / "sample.json").read_text())
    big = max((k for k, d in enumerate(data["days"]) if not d["off"]),
              key=lambda k: max(row[k]["i"] for row in data["zones"].values()))
    for k, d in enumerate(data["days"]):
        d["lead"] = k - big + 1                     # the big day becomes "tomorrow"
    day = data["days"][big]
    now = dt.datetime.fromisoformat(day["date"]) - dt.timedelta(hours=6)    # 6 PM the evening before
    dow = dt.date.fromisoformat(day["date"]).strftime("%A")
    status = {"reports": {day["date"]: [{"id": x["id"], "type": "closed", "url": x.get("url"),
                                         "text": f"All schools will be closed on {dow} because of the snow forecast."} for x in districts]}}
    zone_items, dist_items, _ = plan(now, data, status, zones, districts, {})
    return zone_items, dist_items


def main():
    dry = "--dry-run" in sys.argv
    test = sys.argv[sys.argv.index("--test") + 1] if "--test" in sys.argv else None
    sample = test and "--sample" in sys.argv
    if not dry and not all(os.environ.get(k) for k in ("NOTIFY_URL", "NOTIFY_ADMIN_TOKEN", "VAPID_PRIVATE_KEY")):
        print("alerts: not set up (NOTIFY_URL, NOTIFY_ADMIN_TOKEN, VAPID_PRIVATE_KEY)")
        return
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    cfg = json.loads((HERE / "zones.json").read_text())
    zones = {z["id"]: z["name"] for z in cfg["zones"]}
    districts = json.loads((HERE / "districts.json").read_text())
    data, status = json.loads((HERE / "data.json").read_text()), load("status.json", {})
    state = load("history/alerts.json", {})
    if sample:
        (zone_items, dist_items), new_state = sample_storm(zones, districts), state
    elif test:
        zone_items, dist_items, new_state = {}, {}, state
    else:
        zone_items, dist_items, new_state = plan(now, data, status, zones, districts, state)
    n_items = sum(map(len, zone_items.values())) + sum(map(len, dist_items.values()))
    if dry:
        for z, its in zone_items.items():
            for it in its: print("area", z, "|", it["title"], "|", it["body"])
        for d, its in dist_items.items():
            for it in its: print("district", d, "|", it["title"], "|", it["body"])
        print(f"alerts (dry run): {n_items} new items")
        return
    subs = api("/admin/list")
    can_email = subs.get("email") and os.environ.get("BREVO_KEY") and os.environ.get("FROM_EMAIL")
    counts, gone, emails = {}, [], 0
    for s in subs["subs"]:
        if not areas_of(s, zones):
            continue
        if test and sample:
            if test not in (s["token"], hashlib.sha256(s["token"].encode()).hexdigest()[:12]):
                continue
            place, items = for_sub(s, zone_items, dist_items, zones, districts)
            items = [dict(it, title="Sample: " + it["title"]) for it in items] if s["kind"] == "push" else items
        elif test:
            if test not in (s["token"], hashlib.sha256(s["token"].encode()).hexdigest()[:12]):   # the hash form is safe to show in public logs
                continue
            areas = areas_of(s, zones)
            place = "; ".join(f'{a["town"]} ({zones[a["zone"]]})' if a.get("town") else zones[a["zone"]] for a in areas)
            items = [{"rank": 9, "title": "Test alert from the NJ School Closing Index", "body": f"Alerts are on for {place}. This is only a test.",
                      "url": SITE + "#" + areas[0]["zone"], "tag": "test"}]
        else:
            place, items = for_sub(s, zone_items, dist_items, zones, districts)
        if not items:
            continue
        if s["kind"] == "push":
            res = push(s, items)
            if res == "gone":
                gone.append(s["addr"])
        elif s["kind"] == "email" and can_email:
            if emails >= EMAIL_DAILY_CAP:
                res = "skipped (daily email cap)"
            else:
                res, emails = email(s, place, items, SAMPLE_NOTE if sample else None), emails + 1
        else:
            continue
        counts[f'{s["kind"]} {res}'] = counts.get(f'{s["kind"]} {res}', 0) + 1
    if gone:
        api("/admin/gone", {"addrs": gone})
    if not test:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(new_state, separators=(",", ":"), sort_keys=True))
    print(f"alerts: {n_items} new items, {len(subs['subs'])} sign-ups; " + (", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "nothing sent"))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Reads each district's homepage for weather closings, delays, early dismissals
and virtual days, and writes status.json for the site.

  python3 check_closings.py              -> status.json
  python3 check_closings.py --test FILE  -> print what the reader finds in a saved page

A report needs three things in one sentence or banner: what happened (closed,
delayed opening, early dismissal, virtual day), a weather reason (snow, ice, storm,
inclement weather...) and a date (today, tomorrow, a weekday or a date). That keeps
planned closings (holidays, staff days) and "in case of bad weather" policy pages out.
Corrections go in closings_manual.json.
"""
import concurrent.futures
import datetime as dt
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TZ = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; NJSchoolClosingIndex/1.0; +https://shellback13.github.io/nj-school-closing-index/)"
DAYS_AHEAD = 3   # look for announcements for today and the next 3 days
# How often to read the sites, by how close the snow or ice is. Districts decide the evening
# before or that morning, so:
#   wintry today or tomorrow       -> every run (the Mac runs every 30 minutes)
#   wintry only 2 to 3 days out    -> every 3 hours (--if-due; big storms get announced early)
#   nothing wintry in those days   -> not at all; status.json says "idle" and the page explains
NEAR_DAYS = 1
SOON_MINUTES = 170
KEEP_MINUTES = 90  # a site this run can't read keeps its last good result this long

KINDS = [  # the one written first in a sentence wins
    ("delayed", re.compile(r"\b(\d{2,3}[- ]?min(ute)?s?|one[- ]hour|two[- ]hour|three[- ]hour|[123][- ]?(hour|hr)s?)[- ]+(delay|delayed (opening|start|arrival))|\bdelayed (opening|start|arrival)s?\b|\bdelayed school opening\b|\blate (opening|start)\b", re.I)),
    ("virtual", re.compile(r"\b(virtual|remote) (instruction(al)?|learning|school)( day)?\b", re.I)),
    ("closed", re.compile(r"\b(schools?|district|all (district |our )?(schools|buildings|facilities)|buildings|offices)\b[^.!?]{0,50}\b(will be|are|is|remain|will remain) (closed|closing)\b|\bclosed (today|tomorrow|on)\b|\bschool(s)? (is |are )?closed\b|\bsnow day\b|\bclosing\b[^.!?]{0,20}\b(today|tomorrow)\b|\bschool(s)? (is|are|has been|have been|will be) cancell?ed\b|\bclasses (are |have been |will be )?cancell?ed\b|\bno school\b", re.I)),
    ("early", re.compile(r"\bearly dismissal\b|\bdismiss(ed|ing|al)? early\b|\bearly release\b", re.I)),
]
WEATHER = re.compile(r"snow|weather|storm|\bice\b|\bicy\b|road condition|inclement|inclimate|freezing|wind ?chill|extreme cold|frigid|hazardous (road|condition|travel)|nor['’]?easter|blizzard|sleet|flood|high winds|hurricane|tropical storm", re.I)
PLANNED = re.compile(r"recess|holiday|thanksgiving|christmas|new year|break\b|vacation|summer|staff development|professional development|in-?service|election day|conference|njea|convention|martin luther king|\bmlk\b|presidents'? day|lincoln|columbus|indigenous|veterans|memorial day|labor day|juneteenth|good friday|(?<!['’])\beaster\b|passover|rosh hashanah|yom kippur|diwali|lunar new year|\beid\b|half[- ]day|graduation|board (of education )?meeting|water main|power outage|phone", re.I)
POLICY = re.compile(r"\b(in the event|if (there is|schools? (are|is))|whenever|may (be|have)|procedures?|policy|how (we|to)|will be announced|sign up|stay informed|notification system|expected to)\b", re.I)
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MONTH_DAY = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(st|nd|rd|th)?\b|\b(\d{1,2})/(\d{1,2})(/\d{2,4})?\b", re.I)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z@*])")
APPTEGY = re.compile(r"thrillshare-cmsv2\.services\.thrillshare\.com/api/v4/o/(\d+)/cms/")


def fetch(url, hops=2):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json,*/*"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read(3_000_000)
        cs = r.headers.get_content_charset() or "utf-8"
        final, page = r.geturl(), raw.decode(cs, errors="replace")
    m = re.search(r"""(?i)<meta[^>]+http-equiv=["']?refresh["']?[^>]+url=([^"'>\s]+)""", page)
    if m and hops and len(page) < 2000:   # a page that only forwards somewhere else
        return fetch(urllib.parse.urljoin(final, m.group(1)), hops - 1)
    return final, page


def blocks(page):
    """Visible text of a page, one block (banner, paragraph, list item) per line."""
    page = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1>", " ", page)
    page = re.sub(r"(?is)<!--.*?-->", " ", page)
    page = re.sub(r"(?i)<(br|/p|/div|/li|/h\d|/section|/article|/header|/a|/span|/td|/tr|/button)\b[^>]*>", "\n", page)
    page = html.unescape(re.sub(r"<[^>]+>", " ", page))
    out = []
    for line in page.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if 12 <= len(line) <= 1500:
            out.append(line)
    # also join neighbours, since a banner title and its text are often split
    return out + [a + " " + b for a, b in zip(out, out[1:]) if len(a) < 120]


def dates_in(text, now, relative=False):
    """School dates a sentence refers to, from now's date to DAYS_AHEAD days later.
    Written dates win over weekday names, which win over "today" and "tomorrow".
    relative=True: now is when the text was posted, so today/tomorrow are exact."""
    today = now.date()
    window = [today + dt.timedelta(days=k) for k in range(DAYS_AHEAD + 1)]
    low = text.lower()
    named = set()
    for m in MONTH_DAY.finditer(low):
        try:
            if m.group(1):
                mon = next(i for i, n in enumerate(MONTHS) if n.startswith(m.group(1)[:3])) + 1
                day = int(m.group(2))
            else:
                mon, day = int(m.group(4)), int(m.group(5))
            named.add((mon, day))
        except (StopIteration, ValueError):
            pass
    if named:
        return {d for d in window if (d.month, d.day) in named}
    found = {d for d in window if re.search(r"\b" + WEEKDAYS[d.weekday()][:3] + r"(day|\.|\b)", low)}
    if found:
        return found
    if re.search(r"\btoday\b|\bthis morning\b", low) and (relative or now.hour >= 4):
        found.add(today)
    if re.search(r"\btomorrow\b", low) and (relative or now.hour >= 12):
        found.add(today + dt.timedelta(days=1))
    return found


def read_page(page, now, wintry=None, relative=False, fallback_day=None):
    """[(date, kind, text)] found on one page. wintry(date) says whether the forecast
    had snow or ice that day, which stands in for a weather reason the text leaves out."""
    hits = {}
    for b in blocks(page):
        weather = bool(WEATHER.search(b))
        block_dates = dates_in(b, now, relative)
        for s in SENTENCE.split(b):
            found = [(m.start(), k) for k, rx in KINDS for m in [rx.search(s)] if m]
            if not found:
                continue
            kind = min(found)[1]
            if PLANNED.search(s) and not WEATHER.search(s):
                continue
            if POLICY.search(s) and not re.search(r"\btoday\b|\btomorrow\b|\d", s, re.I):
                continue
            days = dates_in(s, now, relative) or (block_dates if len(block_dates) == 1 else set())
            if not days and fallback_day:
                days = {fallback_day}
            for d in days:
                if not (weather or (wintry and wintry(d))):
                    continue
                if d not in hits or len(b) < len(hits[d][1]):
                    hits[d] = (kind, b)
    return [(d, k, t) for d, (k, t) in sorted(hits.items())]


def apptegy(page, now, wintry):
    """Apptegy sites load their alert banner with JavaScript; read it from Apptegy's feed."""
    m = APPTEGY.search(page)
    if not m:
        return []
    _, raw = fetch(f"https://thrillshare-cmsv2.services.thrillshare.com/api/v4/o/{m.group(1)}/cms/alert_banners")
    hits = []
    for b in json.loads(raw).get("alert_banners", []):
        if b.get("status") != "published":
            continue
        try:
            pub = dt.datetime.fromisoformat(b["published_at"]).astimezone(TZ).replace(tzinfo=None)
        except (KeyError, TypeError, ValueError):
            pub = now
        if (now - pub).days > DAYS_AHEAD:
            continue
        early = pub.date() if 4 <= pub.hour < 10 else None   # "SNOW DAY!" posted at 6 AM means today
        hits += read_page("<div>" + (b.get("content") or "") + "</div>", pub, wintry, relative=True, fallback_day=early)
    return hits


def load_wintry():
    """(zone, date) -> did the forecast have real snow or ice? From data.json."""
    try:
        data = json.loads((HERE / "data.json").read_text())
    except (OSError, ValueError):
        return lambda z, d: False
    idx = {}
    for z, row in data["zones"].items():
        for day, r in zip(data["days"], row):
            if r:
                idx[(z, day["date"])] = r["snow"] >= 0.3 or r["ice"] >= 0.02 or r["hi"] >= 1 or r["pc"] + r["pd"] >= 15
    return lambda z, d: idx.get((z, d.isoformat()), False)


def wintry_within(now, wintry, first, last):
    """Is any area wintry from `first` to `last` days from today? (No forecast: assume yes.)"""
    try:
        zones = json.loads((HERE / "data.json").read_text())["zones"]
    except (OSError, ValueError, KeyError):
        return True
    days = [now.date() + dt.timedelta(days=k) for k in range(first, last + 1)]
    return any(wintry(z, d) for z in zones for d in days)


def check(district, now, wintry):
    w = lambda d: any(wintry(z, d) for z in district.get("zones", [district["zone"]]))
    try:
        final, page = fetch(district["url"])
    except Exception as e:
        return district, district["url"], [], type(e).__name__
    hits = read_page(page, now, w)
    try:
        hits = apptegy(page, now, w) + hits   # the alert banner comes first
    except Exception:
        pass
    return district, final, hits, None


def main():
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    if "--test" in sys.argv:
        page = Path(sys.argv[sys.argv.index("--test") + 1]).read_text(errors="replace")
        for d, k, t in read_page(page, now):
            print(d, k, "|", t[:200])
        return
    districts = [d for d in json.loads((HERE / "districts.json").read_text()) if d.get("url") and d.get("auto", True)]
    reports, failed, wintry = {}, [], load_wintry()
    try:
        prev = json.loads((HERE / "status.json").read_text())
    except (OSError, ValueError):
        prev = {}
    n_sites = len(districts)
    near = wintry_within(now, wintry, 0, NEAR_DAYS)
    idle = not near and not wintry_within(now, wintry, NEAR_DAYS + 1, DAYS_AHEAD)
    if idle:
        print(f"no snow or ice in the next {DAYS_AHEAD} days: not reading district sites")
        districts = []          # still write status.json below (idle, plus any manual reports)
    elif not near and "--if-due" in sys.argv and not prev.get("idle"):
        try:
            age = now - dt.datetime.fromisoformat(prev["checked"])
        except (KeyError, ValueError, TypeError):
            age = None
        if age is not None and age < dt.timedelta(minutes=SOON_MINUTES):
            print(f"snow or ice only 2 to {DAYS_AHEAD} days out and the last check was "
                  f"{int(age.total_seconds() // 60)} minutes ago: not due yet")
            return
    # Some sites refuse GitHub's servers but answer the home Mac (mac_check.sh).
    # Both write status.json; a site one of them can't read keeps the other's
    # recent result instead of showing as unreadable.
    prev_seen, last_seen = prev.get("seen", {}), {}
    stamp = now.strftime("%Y-%m-%dT%H:%M")
    with concurrent.futures.ThreadPoolExecutor(16) as pool:
        for d, final, hits, err in pool.map(lambda x: check(x, now, wintry), districts):
            if err:
                when = prev_seen.get(d["id"])
                if when and now - dt.datetime.fromisoformat(when) <= dt.timedelta(minutes=KEEP_MINUTES):
                    last_seen[d["id"]] = when
                    for day, items in prev.get("reports", {}).items():
                        for x in items:
                            if x["id"] == d["id"] and x.get("auto", True):
                                reports.setdefault(day, []).append(x)
                else:
                    failed.append({"id": d["id"], "why": err})
                continue
            last_seen[d["id"]] = stamp
            seen = set()
            for day, kind, text in hits:
                if day in seen:
                    continue
                seen.add(day)
                reports.setdefault(day.isoformat(), []).append(
                    {"id": d["id"], "type": kind, "text": text[:280], "url": final, "auto": True})
    manual_file = HERE / "closings_manual.json"
    if manual_file.exists():
        manual = json.loads(manual_file.read_text())
        for r in manual.get("remove", []):
            reports[r["date"]] = [x for x in reports.get(r["date"], []) if x["id"] != r["id"]]
        for r in manual.get("add", []):
            reports.setdefault(r["date"], [])
            reports[r["date"]] = [x for x in reports[r["date"]] if x["id"] != r["id"]]
            reports[r["date"]].append({"id": r["id"], "type": r["type"], "text": r.get("note", ""), "url": r.get("url", ""), "auto": False})
    keep = {(now.date() + dt.timedelta(days=k)).isoformat() for k in range(DAYS_AHEAD + 1)}
    reports = {k: v for k, v in reports.items() if k in keep and v}
    if idle and prev.get("idle") and prev.get("reports", {}) == reports:
        return              # still idle: leave status.json alone so nothing is pushed
    out = {
        "checked": now.strftime("%Y-%m-%dT%H:%M"),
        "checked_label": now.strftime("%a ") + now.strftime("%-I:%M %p"),
        "sites": n_sites, "read": len(districts) - len(failed),
        "failed": failed, "reports": reports, "seen": last_seen,
    }
    if idle:
        out["idle"] = True
    (HERE / "status.json").write_text(json.dumps(out, separators=(",", ":")))
    kept = sum(1 for v in last_seen.values() if v != stamp)
    print(f"read {out['read']} of {out['sites']} sites ({kept} from an earlier check); reports: " +
          (", ".join(f"{k}: {len(v)}" for k, v in sorted(reports.items())) or "none"))
    for f in failed:
        print("  could not read", f["id"], f["why"])


if __name__ == "__main__":
    main()

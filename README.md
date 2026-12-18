# NJ School Closing Index

Chance (0–10) that snow or ice closes or delays public schools, by school area, for
Burlington, Camden, Ocean and Atlantic counties.

## Files

| File | What it is |
|---|---|
| `index.html` | Forecast page: day picker, closing/delay switch, map, area list, 7-day table, "Your areas" (stars, any number, kept in the browser as `njsci-favs`; starring one offers alerts for it) |
| `how-it-works.html` | Plain-language explainer with a live "make your own storm" calculator |
| `zones.json` | The 27 school areas: every town in each, forecast point (average of its towns' Census centers), tipping point (`t50`), breaks. **Edit this to tune or expand.** |
| `build_index.py` | Pulls the forecasts and writes `data.json` |
| `extras.js` | Share button (area links like `index.html#bur-mtholly`), suggestion/problem form, tip jar. Set `FEEDBACK_KEY` (Web3Forms) and `TIPS` at the top; empty = hidden. Also keeps the page fresh: pull down to refresh in the Home Screen app, and after a minute away the page gets new numbers (or reloads itself if the site changed). Add `?setup-preview` to the URL to see the form before it's set up. After editing it, bump `?v=` on its `<script>` tag in both pages so browsers load the new copy. |
| `check_closings.py` | Reads district websites for posted closings and writes `status.json` |
| `districts.json` | The 124 districts: area, website |
| `data.json` | Live forecast the page reads |
| `sample.json` | Made-up storm for the "Show a sample storm" button (`--sample`) |
| `map.json` | Real town lines (U.S. Census), tagged with their area, merged into area and county outlines; built by `make_map.py` |
| `alerts.js` | The Alerts button and sign-up box (notifications on this device, or email, for up to 5 areas). `API`, `VAPID` and `MAX` at the top; empty `API` = hidden |
| `alerts.py` | Decides what's new and sends the alerts (run by the workflow); remembers what went out in `history/alerts.json` (no personal data) |
| `notify/` | The Cloudflare Worker that keeps the sign-ups (D1 database, never in this repo) |
| `sw.js`, `manifest.webmanifest`, `icons/` | What lets the page show notifications (and the red number on the Home Screen icon) and be added to a phone's Home Screen. Icons are drawn by `make_icons.py` |

## Run

```bash
python3 build_index.py            # live forecast -> data.json
python3 build_index.py --sample   # sample storm  -> sample.json
python3 make_map.py               # town lines    -> map.json (needs Node; rerun after changing the towns in zones.json)
```

Preview locally: `python3 -m http.server 8795`, then open http://localhost:8795.

Updates: `.github/workflows/update.yml` runs on a schedule and on every push (the Mac's closings check pushes every 30 minutes): the forecast build, then `check_closings.py`; it commits the new data and deploys GitHub Pages from `main`. To stay under Open-Meteo's free limits, scheduled and home-check runs use `build_index.py --if-due`: the forecast is rebuilt only when it is 50+ minutes old with snow or ice in sight, or 170+ minutes old in a quiet week (`FRESH_MINUTES`). If Open-Meteo refuses (HTTP 429), the build backs off, retries, and keeps the last forecast, however old, instead of failing the run; it marks it `"held"` with the time of the try, and the page says the weather service was busy and the forecast is still the one from its time. If the build fails for any other reason, the district check, alerts, save and deploy still run (`if: !cancelled()`) and the run shows as failed. District checks follow the storm (`check_closings.py`): every run when an area is wintry today or tomorrow, every 3 hours (`--if-due`, `SOON_MINUTES`) when it is only 2 to 3 days out, and none when nothing is wintry in the next `DAYS_AHEAD` days. Then status.json gets `"idle": true` once (so nothing more is pushed) and the page says checks are paused. The Pages deploy is retried once a minute later.

## The map

`index.html` draws a street map with MapLibre GL (loaded from unpkg, pinned to 4.7.1 with an integrity hash) and OpenFreeMap's free "positron" tiles (no key, no account). Our colors sit under the map's road and town labels: each town in `map.json` is filled with its area's color; area outlines, county outlines, and a numbered badge per area go on top. Pointing at a town shows its name, area and chance; clicking opens that area in the list beside it.

The search box finds towns and school districts as you type (from `map.json` and `districts.json`, no outside call). Anything else, such as a street address, goes to OpenStreetMap's Nominatim search when Enter is pressed (bounded to the four counties, one request per search). "Use my location" asks the browser; the spot is matched to a town in the page itself and never sent anywhere. The opened area then says which districts serve that town (its own district first, then where it sends students, from `also_from`). If the map library or tiles can't load, the list and the search still work.

## Alerts

People pick up to 5 areas (each with an optional town) under **Alerts**. With more than one, each area alert's title starts with the town or area it's for; a district serving two of them posts once. Two ways to get them:

- **Notifications** on a phone or computer (web push, free). On iPhone/iPad the site must be added to the Home Screen first (iOS 16.4+); the box explains how.
- **Email**, with a confirmation link first. Sent through Brevo's free plan (300 a day; `alerts.py` stops at 280).

What goes out, per area (`alerts.py`): the chance of a closing or delay reaching 5, 7 or 9 out of 10 for today (before 7 AM), tomorrow or the day after, between 6 AM and 10 PM; an evening outlook between 7 and 10 PM if tomorrow is 3 or more and hasn't been sent at those numbers; a "chances dropped" note when a day that was alerted falls to 2 or less; and posted closings, delays, virtual days and early dismissals from the districts that serve the town. Each thing goes out once. District posts and our forecast never look alike: district items are titled "<District> posted: Closed Wed" with the district's own words in quotes, forecast items start with "Forecast:", and emails put them in separate boxes (red "Posted by the school district", blue "NJ School Closing Index forecast"). `python3 alerts.py --dry-run` prints what would go out now.

Sign-ups live in the Cloudflare Worker `nj-closing-alerts` (`notify/`, D1 database `nj-closing-alerts`): `https://nj-closing-alerts.njsnowindex.workers.dev`. The workflow reads them with an admin token. A device that's gone (unsubscribed or uninstalled) is removed the next time an alert fails to reach it; unconfirmed emails are dropped after 7 days. Confirm and unsubscribe links open a page with a button (so mail scanners can't click them).

Keys and secrets (none in this repo; copies on the Mac in `~/.config/nj-closings/`):

| Name | Where |
|---|---|
| `NOTIFY_URL`, `NOTIFY_ADMIN_TOKEN`, `VAPID_PRIVATE_KEY` | GitHub secrets (Actions) |
| `ADMIN_TOKEN` | Worker secret (same value as `NOTIFY_ADMIN_TOKEN`) |
| `BREVO_KEY`, `FROM_EMAIL` | Both GitHub secrets and Worker secrets; email stays "coming soon" until they're set |

Deploy the Worker: `cd notify && npx wrangler deploy`. Set a Worker secret: `npx wrangler secret put NAME`. To test a sign-up: find its token in `/admin/list`; for a device, `python3 alerts.py --test TOKEN` with the three env vars set. For email (the Brevo key lives only in the secrets), run the **Send a test alert** workflow with the first 12 characters of the token's SHA-256 (`printf %s TOKEN | shasum -a 256 | cut -c1-12`). Never put a token or address in a workflow input: the logs are public. Tick **sample** to send that sign-up the made-up storm from `sample.json` instead (as if it were the evening before its big day, with its districts posting closings), marked as a sample.

## Reported closings

- `districts.json`: the 124 public districts in the four counties (NCES directory, 2022), each with its website, `towns` (from Census school district boundaries: elementary, high school or K-12), `also_from` (towns it takes students from by sending-receiving agreement, or towns with no schools of their own), `zones` (every area those towns are in) and `zone` (the area with most of its own towns). `"auto": false` = listed but not read automatically (KIPP and Mastery use network-wide websites).
- `check_closings.py` reads each home page (and, for Apptegy sites, their `alert_banners` feed, since those alerts load by JavaScript) and writes `status.json`.
- A notice counts when one sentence says what (closed, delayed opening, early dismissal, virtual) and when (a date, weekday, today/tomorrow), and there's a weather reason — or no reason but the forecast shows snow/ice for that area that day. Holidays, staff days and policy pages are filtered out.
- Home backup: about 40 sites (all Finalsite, two WordPress) refuse GitHub's servers. `mac_check.sh` runs the same check from a home computer (pm2 job `nj-closings`, :22 and :52 past each hour, 4 AM–11 PM) in its own clone (`~/.nj-closings-runner`) and pushes `status.json`; that push starts the workflow. A site a run can't read keeps its last good result for 90 minutes (`seen` in `status.json`), so the page shows all sites while the home check is running.
- Tested against 233 real past alert banners from the 24 Apptegy districts.
- Fix a wrong or missed report in `closings_manual.json`:
  `{"add": [{"date": "2027-01-26", "id": "3402940", "type": "closed", "note": "...", "url": "..."}], "remove": [{"date": "...", "id": "..."}]}`

## Checking the formula against real decisions

- `scorecard.py` (every update) saves the night-before forecast for each school day in `history/forecasts.json` and what districts posted in `history/outcomes.json`.
- `tune.py` (every update) compares them, together with past winters from `backtest/rows.json`, and writes **`history/tuning.md`**: storm days, how often closings happened at each forecast chance, and a suggested change to the tipping points once there are at least 3 storm days. Suggestions only; edit `zones.json` (and the calculator list in how-it-works.html) to apply one.
- `backtest/`: `get_alert_history.py` saves past alert banners from districts whose sites keep a history (Apptegy); `run_backtest.py` runs the formula on Open-Meteo's archived day-before forecasts (Previous Runs API) for the 2024-25 and 2025-26 winters and writes `backtest/rows.json` and `backtest/results.json`. Downloads are cached in `backtest/cache/` (not committed) and rate-limited.

## Scoring (keep in step with how-it-works.html)

- Sources: Open-Meteo GFS, HRRR, RRFS, ECMWF, AIFS (snow estimated from precip at ≤33°F, 10:1), ICON, GEM; NWS gridpoint snow/ice counts double.
- Window: noon the day before → 8 AM counts in full; 8 AM → 3 PM counts half.
- Freezing rain (WMO codes 56/57/66/67): 0.1" = 2.5" snow.
- Carry-over: previous day's snow ×0.5 if overnight max ≤32°F, ×0.25 if ≤36°F.
- 6 AM ≤20°F: ×1.15.
- Chance = E³ / (E³ + t50³) per forecast, averaged with weights. Delay bar = 0.4 × t50.
- Overnight rain ≥0.05" with 6 AM ≤30°F → at least 35% chance of a delay or closing.
- Confidence: High (≤2 days out and ≥80% agree), Low (≥6 days out or <60% agree), else Medium.

## Adding counties

Add the county FIPS to `counties` and its areas to `zones` in `zones.json`, run `--geo`, then the
live build. The map crops to the counties listed.

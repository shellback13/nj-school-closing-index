# NJ School Closing Index

Chance (0–10) that snow or ice closes or delays public schools, by school area, for
Burlington, Camden, Ocean and Atlantic counties.

## Files

| File | What it is |
|---|---|
| `index.html` | Forecast page: day picker, closing/delay switch, map, area list, 7-day table, "my area" star |
| `how-it-works.html` | Plain-language explainer with a live "make your own storm" calculator |
| `zones.json` | The 13 school areas: towns, forecast point, tipping point (`t50`), breaks. **Edit this to tune or expand.** |
| `build_index.py` | Pulls the forecasts and writes `data.json` |
| `data.json` | Live forecast the page reads |
| `sample.json` | Made-up storm for the "Show a sample storm" button (`--sample`) |
| `geo.json` | Map shapes (built once from `nj-counties.geojson`, Census TIGERweb) |

## Run

```bash
python3 build_index.py            # live forecast -> data.json
python3 build_index.py --sample   # sample storm  -> sample.json
python3 build_index.py --geo      # map shapes    -> geo.json (after adding counties)
```

Preview locally: `python3 -m http.server 8795`, then open http://localhost:8795.

Updates: `.github/workflows/update.yml` runs the build on GitHub seven times a day (about 4:30 AM to 10:30 PM Eastern) and commits the new data; GitHub Pages serves the site from `main`.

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

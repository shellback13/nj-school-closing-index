# Tuning report

What we forecast the night before vs. what districts posted. Written by tune.py on every update; suggestions only, nothing changes until zones.json is edited.

## Suggestion

Keep the current tipping points: changing them would fit past decisions only 1% better.

By county (only counties with storm days):

| County | Districts | Storm days | Best multiplier |
|---|---|---|---|
| Burlington | 5 | 8 | 1.40 |
| Camden | 4 | 8 | 1.05 |
| Ocean | 6 | 11 | 0.95 |
| Atlantic | 3 | 7 | 1.35 |

## This winter

No data yet.

## Past winters (backtest)

18 districts, 12 days with a closing or delay, 86 district closings/delays in all.

| Date | Districts | Closed | Delayed | Our closing chance | Our delay chance | Counties |
|---|---|---|---|---|---|---|
| Mon Jan 6, 2025 | 14 | 8 | 0 | 8% | 26% | Atlantic, Burlington, Camden, Ocean |
| Tue Jan 7, 2025 | 14 | 0 | 2 | 15% | 35% | Atlantic, Burlington, Camden, Ocean |
| Tue Jan 21, 2025 | 14 | 0 | 1 | 7% | 33% | Atlantic, Burlington, Camden, Ocean |
| Thu Feb 6, 2025 | 14 | 0 | 8 | 7% | 18% | Atlantic, Burlington, Camden, Ocean |
| Wed Feb 12, 2025 | 14 | 4 | 8 | 42% | 32% | Atlantic, Burlington, Camden, Ocean |
| Mon Dec 15, 2025 | 15 | 0 | 9 | 20% | 55% | Atlantic, Burlington, Camden, Ocean |
| Mon Jan 26, 2026 | 15 | 10 | 0 | 66% | 22% | Atlantic, Burlington, Camden, Ocean |
| Tue Jan 27, 2026 | 15 | 4 | 8 | 43% | 26% | Atlantic, Burlington, Camden, Ocean |
| Wed Jan 28, 2026 | 15 | 0 | 1 | 0% | 0% | Atlantic, Burlington, Camden, Ocean |
| Mon Feb 23, 2026 | 15 | 9 | 0 | 98% | 2% | Atlantic, Burlington, Camden, Ocean |
| Tue Feb 24, 2026 | 15 | 10 | 3 | 46% | 25% | Atlantic, Burlington, Camden, Ocean |
| Wed Feb 25, 2026 | 15 | 0 | 1 | 0% | 1% | Atlantic, Burlington, Camden, Ocean |

How often a closing happened, by what we said:

| We said (closing) | District-days | Actually closed |
|---|---|---|
| 0% to 10% | 360 | 2% |
| 10% to 30% | 45 | 11% |
| 30% to 60% | 29 | 34% |
| 60% to 100% | 35 | 66% |

## Notes

- Past winters use archived model forecasts from about a day before (GFS, ECMWF, AIFS, ICON, GEM); HRRR, RRFS and the National Weather Service keep no archive, so this winter's live forecasts are a better test.
- A district counts only on days its website was read (this winter) or in winters when it posted at least one weather notice (past winters). Nothing posted = open. Virtual days count as closings; early dismissals as open.
- Only some districts keep an alert history, so past winters cover about 20 districts, mostly in Burlington, Ocean and Camden.

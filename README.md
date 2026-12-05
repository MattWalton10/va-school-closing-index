# Virginia School Closing Index

A free public page with a 0 to 10 chance that snow or ice closes schools in each
of Virginia's 133 counties and independent cities, 7 days out.

* `site/` is the whole website (index.html, localities.json, data.json).
* `scripts/update_index.py` downloads the forecasts and rewrites `site/data.json`.
* `scripts/build_geo.py` rebuilds the map outlines and closing thresholds.
* `.github/workflows/update.yml` runs the update at 5:50 AM, 1:50 PM and 7:50 PM Eastern
  (so fresh numbers are up by 6, 2 and 8) and publishes `site/` with GitHub Pages.
* `data/calendar.json` lists school breaks for divisions whose calendars have been checked
  (keyed by FIPS code, `days_off` list). Add more divisions here.
* `data/closure-history-template.csv` is the format for logging real closures, to check
  and tune the thresholds later. Every forecast is kept in the git history of `site/data.json`.
* `archive/sci-v2/` holds the earlier SCI v2 prototype; its delayed-opening score and
  calendar ideas were merged into the main model.

Change a threshold: edit `REGIONS` in `scripts/build_geo.py`, run it, commit.
Test without internet: `python3 scripts/update_index.py --sample` (made-up storm).

Data: Open-Meteo (CC BY 4.0, non-commercial free tier), National Weather Service,
US Census boundaries via us-atlas (ISC licence).

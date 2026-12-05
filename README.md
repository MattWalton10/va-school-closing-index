# Virginia School Closing Index

A free public page with a 0 to 10 chance that snow or ice closes schools in each
of Virginia's 133 counties and independent cities, 7 days out.

* `site/` is the whole website (index.html, localities.json, data.json).
* `scripts/update_index.py` downloads the forecasts and rewrites `site/data.json`.
* `scripts/build_geo.py` rebuilds the map outlines and closing thresholds.
* `.github/workflows/update.yml` runs the update at about 6 AM, 2 PM and 8 PM Eastern
  and publishes `site/` with GitHub Pages.

Change a threshold: edit `REGIONS` in `scripts/build_geo.py`, run it, commit.
Test without internet: `python3 scripts/update_index.py --sample` (made-up storm).

Data: Open-Meteo (CC BY 4.0, non-commercial free tier), National Weather Service,
US Census boundaries via us-atlas (ISC licence).

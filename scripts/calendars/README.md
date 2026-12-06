# How data/calendar.json was built (2026-27)

Run once a year, in GitHub Actions (the pages are public; robots.txt allows them):

1. `collect_pages.py` reads Virginia calendars from Agenda Hero (event lists) and lists CalendarStates pages.
2. `download_ics.py` downloads each CalendarStates page's `calendar.ics`.
3. `parse_days_off.py` keeps days with no school for all students (breaks, holidays, teacher workdays) from mid-November to mid-April. Early releases, make-up days and elementary-only days are left out.
4. `merge_by_division.py` matches the calendars to divisions (Agenda Hero wins where both exist) and lists the divisions still missing.

The paths at the top of the last two scripts point at local copies of the downloaded files; adjust them before reuse.
Henrico's result matched its official calendar exactly. Divisions with no calendar on either site are listed on the page as "not yet".

`read_by_hand.json` holds divisions not on those sites, read from each division's own calendar
(PDF rendered to an image and checked by eye) or from AutoCal's school-level event lists (a date counts
when most of the division's schools list it). Merge it into data/calendar.json after rebuilding.

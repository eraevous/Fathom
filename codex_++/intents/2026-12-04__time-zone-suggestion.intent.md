# Intent: FR04 item 8, time zones (read when written; suggest, never apply)

Source: HO-FTH-20261202-FR04 item 8, Zach 2026-12-02 (read back, confirmed explicit): "Time zones: read them when present; otherwise offer a suggested zone from the data's location or provenance, labelled as a suggestion, never applied silently."
Author: claude:fathom#wake-2026-12-04-17 · model=claude-opus-5-5 · Reviewer: none yet

## What changed
- `src/fathom/time_zones.py`: finds zone names in `context.source` and in single-valued zone columns; returns one suggestion or the disagreeing candidates, always `applied: False`.
- `univariate.enrich_columns`: for a temporal column whose clocks are all naive, a `time_zone_suggestion` question (plus a review action) and `intraday.zone_suggestion` in the column statistics, only when a candidate exists.

## Readings (unconfirmed reading, each the narrower one)
1. **"Read them when present"** is already met for numeric offsets and `Z` (`%z`, DATETIME); this slice changes nothing there. Named zones *inside values* (`2024-03-01 10:00 America/Chicago`, `... EST`) are not parsed; that would change parsing and is left for a later slice if Zach wants it.
2. **"The data's location"** = a column whose every nonmissing value names the same IANA zone. A column naming several zones is per-row zone evidence; it could be reported per row without applying it, but that is not in this slice (For Zach).
3. **"Provenance"** = the human-written `context.source`. Only IANA-shaped names (`Area/Location`) or `UTC` count. City, country or abbreviation (`EST`, `CET`) are not mapped: abbreviations are ambiguous and a place-to-zone table would be a guess presented as evidence.
4. **No zone database.** Matching is by shape, so a misspelt zone name could be suggested as written. It is only ever a suggestion, quoted with its source. Using `zoneinfo` would make results depend on the machine's tzdata (Windows has none without a package), which breaks byte-identical output.
5. **Silence when there is nothing to suggest.** A naive column with no named zone gets no new finding; the existing basis text already says no zone is assigned or converted.
6. **Kind:** a `question`, since the zone is unknown until a human confirms it.
7. **Mixed columns.** A column with any written offset next to naive clocks gets no suggestion; the existing `temporal_clock_bases` observation covers it. A policy choice, tested, and a question for Zach.
8. **Scope (Kate a7265d1490ad).** This is the *named-evidence suggestion slice* of item 8, not all of it. Named zones inside values, place names and mixed columns wait on Zach. The message says the name is matched by shape and not checked against a zone database.

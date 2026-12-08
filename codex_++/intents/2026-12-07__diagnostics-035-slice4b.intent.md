# Intent: spec 035 slice 4b (time-series family S1, S2, S3; forecast task T5)

Author: claude:fathom#wake-2026-12-07-01 · Reviewer: none yet · model=claude-opus-5-5

Where the spec is silent, I took the narrower reading. Each item is the implementer's reading (unconfirmed), for Zach to adjust:

1. **Stacked on #98** (035 slice 4a, head 58ee4f3), under DEC-261: #98 has Codex's review with no blocking findings and API Kate's verification. Both slices add registry rows and branches to the same functions, so a branch from main would conflict with #98 on every hunk.
2. **"Reused from `time_series`" means a declared entry is required.** S1 and S3 read the `time_series` entry whose `time` is the diagnostics time and whose `by` is the diagnostics entity (or no `by` when no entity is declared). Without one they are `not_applicable` and a `series` question asks for it. They don't parse the clock or build periods themselves, so the series' own choices (granularities, top_n, max_lag) apply, and only its analysed groups are reported (rows in other groups are counted).
3. **S1's gaps** are periods in the span with no value (values mode) or no recorded event (events mode), named separately; in events mode an empty period can be a true zero, which the limitation says.
4. **S3 signals** when a supported lag's ACF is outside time_series' own family-wise band. It reports lags only up to the entry's max_lag and gives no stationarity verdict.
5. **S2 recomputes W4** and shows the same detail.
6. **T5 needs a threshold the spec doesn't give.** It signals an entity whose first-to-last history spans fewer periods (in the horizon's unit, counted as time_series counts periods) than the horizon's value. History is per declared entity, else one overall series; dates are read as W4 reads them.
7. **T5 without a horizon** still reports history, in days (the spec names no unit for this case), with `status: not_applicable` for the comparison and a `horizon` question.

## After Codex's review of f2a00bd (2026-12-07)

- S3 counts a correlogram only when time_series found an estimable supported lag; a computed correlogram whose signal is "not estimable" no longer yields `no_signal` (R2, R6).
- T5 reads the time column with its declared `date_format` (and `frame_rate`) through time_series' own parser, so a DMY column isn't dropped. W4 (and so S2) still read dates with the unhinted parser, as merged in slice 2; changing W4 is outside this slice and is noted for a follow-up.
- T5 keeps every entity's first and last date, history length and horizon comparison in the artifact (`per_entity`); the finding text stays bounded to five examples.

## After API Kate's review (asks dc40129c4974, 67df483b9a15; 2026-12-07)

- T5's horizon question is asked whenever no horizon is declared, also when no date parses (her blocking finding on part 1).
- S3's contract now states the analysed-groups limit, as S1's does.
- **S2/W4 date parsing:** Kate dissented from treating it as harmless follow-up. S2's contract now names it as unresolved: W4 reads dates without the declared date_format, so a spelling only that format disambiguates counts as undated in W4 and S2. Changing W4 itself (slice 2, merged) is left for Zach to place; it is listed under `## For Zach` in HO-FTH-20261121-0ETR's output.
- Tests added for each boundary she named: S1 with no parseable time and with top_n truncation; S2's signal and insufficient_data matching W4; S3's noise decoy at no_signal (the earlier "flat" fixture had a 13-day cycle, so it was never a decoy); T5 with no parseable dates; nine entities with eight short.
- T5's comparison is a literal history-versus-horizon comparison, not a minimum-history rule from the spec and not evidence of forecast adequacy.

## After Codex's review of 078b75a (2026-12-07)

- T5 applies time_series' clock-basis eligibility: an entity whose rows mix UTC offsets (or offsets and naive times) is left out of the comparison and named (`mixed_clock_entities`), and a declared `frame_rate` makes T5 `insufficient_data`, as time_series declines frame-based chronology. With no eligible entity, T5 is `insufficient_data`.
- (Codex P2 on 9135780) T5 applies time_series' precision eligibility: a YEAR column resolves only a horizon in years (without a horizon it shows years), and date-only values don't resolve a horizon in hours; either case is `insufficient_data` with the reason.
- Kate's round 3 (ask e93d2aade4a4) found the clock-basis fix resolved, no new blocker, and suggested non-blocking tests (aware plus naive, a declared frame_rate, different but consistent offsets across entities); not yet added.
- (Codex P2 on 0ba4a92) Hourly precision is judged per entity, as time_series judges each group: a date-only entity is left out and named (`date_only_entities`); T5 is `insufficient_data` only when no entity remains.

## After API Kate's verification of 2bf82c4 (2026-12-08, HO-FTH-20261208-3593)

- Kate found both Codex precision fixes resolved and one blocker: T5 counted a standalone time of day as an undated row and read the entity from its dated rows, while time_series declines such a group. T5 now leaves that entity out and names it (`time_only_entities`); with none left, T5 is `insufficient_data` with the reason.
- Her non-blocking points, done: FT-DX35-C5@7 says years for a YEAR column and lists the exclusions; the all-date-only early return now names its entities.

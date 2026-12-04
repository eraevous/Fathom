# Spec 040 (draft): adjust a column's treatment from the report, then rerun

**Status:** spec draft for Zach's review. **Don't build until he says yes** (HO-FTH-20261202-FR04 item 11: "Permits: … a spec draft for item 11"; "Doesn't cover: building item 11").
**Serves:** P0@2, DG-RB@1 (inferred stays labelled until a human says otherwise), DG-RE@1 (the report is derived from the artifact), FT-SERVE24-R1@1 (loopback rerun).
**Builds on:** spec 012 (configurator page), spec 024 (`guide serve` loopback rerun), spec 038 (rerun opens a new tab).
**Author:** claude:fathom#wake-2026-12-03-17 (implementer), model=claude-opus-5-5. **Reviewer:** API Kate, dissent review 91944001bf47 (cross-family; her points marked "blocking" mean before a build, not before Zach reads this). Revised after it.

## What Zach asked for

Zach, live, 2026-12-02 ~13:15 CT (handoff HO-FTH-20261202-FR04, read back, "Yes, send it"):

> "I would really like to be able to look at the data in the analysis piece and make changes there … I would be surprised if it's a one and done every time and not something iterative."

The handoff's wording: a sidebar or dropdown where Zach can say "this column isn't what I thought", apply a different treatment (type, role, ordering, binning, threshold), and re-run.

## What exists today, and the gap

- `guide configure` (012) writes a separate configurator page: per-column type, `date_format`, `exclude_from_target`, target, bins, sections, series. It produces YAML; it doesn't rerun.
- `guide serve` (024, 038) shows the configurator controls with **Rerun with this configuration**, reruns in process on the fixed data and output paths, and opens the updated report in a new tab.
- **The gap:** the controls live on one page and the findings on another. Reading a finding about column X, Zach has to find X again in the configurator table. Some treatments he named don't exist as config keys yet: ordering (FR04 item 2), opt-in "missing as a level" (item 9), thresholds (item 10). Binning a numeric column (item 1) is explicitly open, not built.

## Proposal (unconfirmed reading)

### A. A "Treat this column" panel, reached from the column

- In `guide serve` only, each column heading in the report (Dictionary entry and each finding that names a column) gets a small **Adjust** control. It opens a side panel for that column.
- The panel shows what Fathom currently believes about the column, each item labelled with its state, as 012 does: **inferred** (with its reason), **declared** (from the config), or **default**.
- The panel offers only treatments that map to a config key. The report is never edited directly; the configuration is the only input (DG-RE).

| Treatment | Config key | Exists? |
|---|---|---|
| Type (numeric, categorical, boolean, temporal, string, …) | `columns.<c>.type` | yes |
| Date format | `columns.<c>.date_format` | yes |
| Role (identifier, quantity) | `columns.<c>.role` | yes |
| Leave out of target screening | `columns.<c>.exclude_from_target` | yes |
| Level order (ordinal) | `columns.<c>.order` (list of levels) | **no**: FR04 item 2 proposes it |
| Missing as its own level (opt-in, off by default) | `columns.<c>.missing_as_level` | **no**: FR04 item 9 |
| Bins for a numeric column, used as categorical | `columns.<c>.bins` | **no**: FR04 item 1 leaves this open; listed so the panel has a place for it later, not built here |
| Check thresholds (A3 minimum cases, …) | `thresholds.<name>` within bounds | **no**: FR04 item 10 |

### B. Iterate, with a visible trail

- **Rerun** applies the panel's pending edits on top of the configuration of the last successful run. The updated report opens in the tab 038 already uses.
- **Three states, kept apart:** pending edits (in the panel, not yet run), the last successful run, and the configuration each report was made from (shown in that report).
- **Each snapshot is a whole configuration,** not a patch: `adjustments/NN.yaml` (NN = 01, 02, …) can be passed to `guide profile --config` on its own. Beside it, a one-line note of what changed, and the data file's identity (name, size, hash) and Fathom's version.
- **Stale edits:** every edit carries the run number it was made against. An edit against an older run than the latest is refused with a reason (for example, from a report tab left open), never merged silently.
- **A failed rerun** writes no snapshot and leaves the last successful run as current; the panel shows the error and keeps the pending edits.
- **Undo last** makes a new snapshot equal to the one before the latest (history only grows). After a server restart the history is read back from `adjustments/`.
- **Opening or saving the panel never turns an inferred or default value into a declaration.** Only a value the reader changes is written.
- The report carries a short **Adjustments this session** list: the column, the treatment, from what to what, against which baseline. What is kept is every configuration; earlier report files are overwritten as today (keeping them is question 2).
- A treatment the reader sets is labelled **configured**, not verified: it says how the reader asked Fathom to read the column, not what the column means.
- **Download YAML** gives the current configuration.

### C. Boundaries that don't change

- Loopback only, token, Host/Origin checks, fixed data and output paths, no uploads (024). The saved report never contains the server controls (038).
- **No direct suppression.** No control turns a finding or warning off. A treatment changes how Fathom reads the data, and every run reports all findings that apply under its recorded configuration. A reading change can legitimately make a finding no longer apply (a column declared an identifier isn't screened as a predictor); when it does, the Adjustments list names the change, and the earlier run's configuration is kept to compare.
- **Thresholds are run-wide.** Reached from a column, a `thresholds.<name>` control still says it applies to the whole run.
- Thresholds stay within logical bounds so the analysis still runs (FR04 item 10). The bounds are the lane's proposal in item 10's PR, not this spec's.

## Conflict to record (not settled here)

Spec 012 US4 says contrast thresholds are "shown read-only … nothing evidentiary is a knob". Zach's 2026-12-02 words ("a lot of thresholds … should be customizable, as long as they don't interfere with does it run at all") are later and more specific. Reading: thresholds become configurable within bounds; findings can't be turned off directly. **The consequence, stated plainly:** a configurable evidentiary threshold can change which findings appear (raise A3's minimum and some partial results become "skipped"). So the distinction is between direct suppression (never) and changed analytical criteria (allowed, recorded and shown). **For Zach to confirm that distinction**, since it reverses a recorded reading.

## Questions for Zach

1. **Where:** in the served report (this draft), or in the configurator page with a link from each finding? The served report is closer to "look at the data in the analysis piece".
2. **Trail:** keep every round's YAML in the output folder (this draft), or only the latest?
3. **Order of build:** the panel can start with the keys that exist today (type, date format, role, target screening) and take ordering, missing-as-level and thresholds as each lands under items 2, 9 and 10. (Recommended; Kate's suggestion, so the panel doesn't wait on them.)
4. **Thresholds vs 012 US4:** confirm the reading above.

## Out of scope

- Building any of this before Zach's yes.
- Numeric binning itself (FR04 item 1: explore later).
- Editing cell values, dropping rows, or any transformation of the data beyond how a column is read. Those would be a separate spec (spec 039 covers declared long ↔ wide reshapes).
- Anything that leaves the PC.

## Checks (when built)

- Every panel control round-trips to the same YAML key as the configurator (one control schema, as 012 FR-002).
- A rerun from the panel and `guide profile --config adjustments/NN.yaml` on the same data and Fathom version give the same analytical output (`guide-profile.json` findings and results). The served report differs only in its Adjustments list, which has its own deterministic test.
- No control can suppress a finding directly; the violating fixture tries to.
- Opening and saving the panel untouched writes a configuration equal to the current one (no inferred value becomes declared).
- Invalid edits, a failed rerun, a stale edit, a snapshot-number collision, and undo after further edits each have a test.
- The saved report contains no controls and no token.

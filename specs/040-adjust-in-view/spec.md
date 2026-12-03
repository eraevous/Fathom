# Spec 040 (draft): adjust a column's treatment from the report, then rerun

**Status:** spec draft for Zach's review. **Don't build until he says yes** (HO-FTH-20261202-FR04 item 11: "Permits: … a spec draft for item 11"; "Doesn't cover: building item 11").
**Serves:** P0@2, DG-RB@1 (inferred stays labelled until a human says otherwise), DG-RE@1 (the report is derived from the artifact), FT-SERVE24-R1@1 (loopback rerun).
**Builds on:** spec 012 (configurator page), spec 024 (`guide serve` loopback rerun), spec 038 (rerun opens a new tab).
**Author:** claude:fathom#wake-2026-12-03-17 (implementer), model=claude-opus-5-5. **Reviewer:** none yet (API Kate asked for a dissent review, cross-family).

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

- **Rerun** applies the panel's changes and every earlier one. The updated report opens in the tab 038 already uses.
- Each rerun's configuration is written to the fixed output directory as `adjustments/NN.yaml` (NN = 01, 02, …), with a one-line note of what changed. The report carries a short **Adjustments this session** list: the column, the treatment, from what to what. Nothing is applied silently and nothing is lost between rounds.
- **Undo last** reverts to the previous file. **Download YAML** gives the current configuration to reuse with `guide profile --config`.

### C. Boundaries that don't change

- Loopback only, token, Host/Origin checks, fixed data and output paths, no uploads (024). The saved report never contains the server controls (038).
- A treatment changes how Fathom reads the data. It never hides a finding or a warning (012 US4). A column read differently shows its findings under the new reading, and the Adjustments list says why.
- Thresholds stay within logical bounds so the analysis still runs (FR04 item 10). The bounds are the lane's proposal in item 10's PR, not this spec's.

## Conflict to record (not settled here)

Spec 012 US4 says contrast thresholds are "shown read-only … nothing evidentiary is a knob". Zach's 2026-12-02 words ("a lot of thresholds … should be customizable, as long as they don't interfere with does it run at all") are later and more specific. Reading: thresholds become configurable within bounds; warnings and findings still can't be turned off. **For Zach to confirm**, since it reverses a recorded reading.

## Questions for Zach

1. **Where:** in the served report (this draft), or in the configurator page with a link from each finding? The served report is closer to "look at the data in the analysis piece".
2. **Trail:** keep every round's YAML in the output folder (this draft), or only the latest?
3. **Order of build:** this panel needs items 2, 9 and 10's config keys first. Build those as ordinary config keys (usable from YAML) before the panel? (Recommended.)
4. **Thresholds vs 012 US4:** confirm the reading above.

## Out of scope

- Building any of this before Zach's yes.
- Numeric binning itself (FR04 item 1: explore later).
- Editing cell values, dropping rows, or any transformation of the data beyond how a column is read. Those would be a separate spec (spec 039 covers declared long ↔ wide reshapes).
- Anything that leaves the PC.

## Checks (when built)

- Every panel control round-trips to the same YAML key as the configurator (one control schema, as 012 FR-002).
- A rerun from the panel and `guide profile --config adjustments/NN.yaml` give byte-identical artifacts.
- A treatment that would hide a finding is refused with a reason; the violating fixture tries it.
- The saved report contains no controls and no token.

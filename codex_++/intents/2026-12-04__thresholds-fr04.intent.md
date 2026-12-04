# Intent: configurable thresholds within bounds (FR04 item 10, first slice)

Author: claude:fathom#wake-2026-12-04-21 · Reviewer: none yet · model=claude-opus-5-5

Source: HO-FTH-20261202-FR04 item 10. Zach, 2026-12-02: "a lot of thresholds … should be customizable, as long as they don't interfere with does it run at all."

- **Scope of this slice:** the two target-contrast thresholds only (`target_mean_gap_sd`, `target_rate_gap`). Other thresholds (A3 minimum cases from #87, skew gates, row-structure rules, date pivot) join the same registry in later slices.
- **Bounds (lane's proposal, for Zach):** mean gap 0.1 to 3 overall SDs (default 1); rate gap 0.05 to 0.95 (default 0.30). Any value in the range runs; the bounds keep the rule meaningful (0 would mark every group, 1 only a 0-versus-1 split).
- **Out of bounds is refused, not clamped.** A silent clamp would run a different analysis than the one declared.
- **Disclosure only when changed.** A default run adds no fields, so earlier artifacts and the showcase stay byte-identical. A run with a changed threshold records all of them (value, default, bounds, who set it) and states the change in the target section of HTML, Markdown and PDF. Unconfirmed reading: Kate may prefer always disclosing.
- **Spec 012 US4 tension.** US4 says "nothing evidentiary is a knob". Zach's later, specific words are taken to override it for thresholds; a threshold change can change which findings appear, but no setting hides a finding directly. Same question as #93's question 4, still For Zach.
- **Pre-existing, not changed here:** gaps are compared in floating point, so a gap exactly at the threshold can fall just below it (0.6 − 0.4 < 0.2). Noted for a follow-up.
- Configure page: no control added; the read-only rules table names the YAML key and bounds.

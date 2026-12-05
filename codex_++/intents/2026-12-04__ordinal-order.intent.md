# Intent: declared level order for ordinal columns (HO-FTH-20261202-FR04 item 2)

Author: claude:fathom#wake-2026-12-04-13 · Reviewer: none yet · model=claude-opus-5-5

Source: Zach, 2026-12-02, read back and confirmed "Yes, send it" (`docs/decisions/2026-12-02.md`, #86):
"Also make sure that ordinal categorical variables are correctly ordered." The handoff's item 2:
"sorted in their real order, not alphabetically, wherever levels are ordered or shown."

## What this changes

- New column key `columns.<c>.order`: a list of at least two distinct nonempty levels, in order.
  Validated in `config.py`; listed in the configurator's YAML key order.
- `ordering.level_key(identifier, order)`: declared levels sort by their position; levels the
  declaration doesn't list come after, in the column's usual order (item 3's natural order, or plain
  text for identifier-like columns). `column_level_key(column)` reads it off a profiled column.
- Used at the label-order sites item 3 already touched: profile frequencies, most/least common,
  rare levels and the bar chart (count ties), A2 conditioning levels, T1/T2 class lists, and (from
  Codex's P2 on 87e7958, 2026-12-05) target-analysis group lists, rate levels, grouped-numeric pair
  groups and the rates and group-box charts (`target.levels_in_order`).
- A profiled column carries `order: {value, generator: "human"}` **only when declared**, so
  profiles without a declaration are unchanged.

## Narrower readings taken (unconfirmed reading)

1. **Declared, not inferred.** Fathom has no ordinal support and infers no meaning (AGENTS.md:
   "Fathom never states an inferred meaning as a domain fact"). An inferred order (low/medium/high)
   would be a new inference; left out. Could be proposed later as a labelled suggestion.
2. **Counts stay the first ranking.** "Most common" lists are ranked by count by definition; the
   declared order replaces alphabetical order only where labels decided the order (ties, level lists).
   Showing a frequency table in level order instead of count order would be a further change.
3. **Undeclared levels are not flagged.** A value missing from the declaration is placed after the
   declared ones, not reported as invalid. Whether to flag it is a question for Zach.
4. **Exact label matching.** A declared level matches a value's raw label exactly, case-sensitive
   (`High` is not `high`). T1 and T2 case-fold a boolean target's labels before counting, so a declaration on a
   boolean target must use the case-folded spelling (stated in the guide); not tested here.
5. **Cramér's V's contingency table** (`relationships.py`) is not reader-facing and its value doesn't
   depend on level order; untouched.
6. Stacked on #94 (item 3, head c53edb3; Kate found no blocking defect at that head, reply
   226bff6ab890), because it extends `level_key`.

## After API Kate's review (ask 61eb48cb910f, 2026-12-04T13:33:51Z, changes requested at f4db7bf)

Tests added for each coverage gap she named: a whitespace-only level; reversed-order ties in
frequencies, most/least common and the bar chart; full T2 train and evaluation class lists, both
under-minimum lists and both one-side-only lists with several classes each; exact label matching;
the configurator keeps a declared order. Her two design points go to Zach (handoff output, For Zach):
whether count-ranked displays (frequency table, bar chart) should switch to level order for a declared
ordinal, and whether an undeclared value gets a labelled declaration-mismatch notice. Her point that
the repo rule allows labelled inference (it forbids only stating it as fact) is right; declared-only is
this PR's scope, not a repo requirement.

## After API Kate's refresh (ask efe142acbdea, at a5699fa)

Closed per her: 1, 2, 3, 5. Now addressed: 4 (the no-declaration decoys also check the bar chart and
T2's under-minimum and one-side-only lists); 6 (the guide states the boolean case-folding exception).
Her point 7 goes to Zach with the others: the two-level minimum and a declaration winning over an
identifier role are this PR's design choices, not his requirements.

# Intent: spec 035 slice 4a (distance family: K1, K2, K3, K4)

Author: claude:fathom#wake-2026-12-06-21 · Reviewer: none yet · model=claude-opus-5-5

Where the spec is silent, I took the narrower reading. Each item is the implementer's reading (unconfirmed), for Zach to adjust:

1. **Slice 4 is split in two.** The spec's slice 4 is K1–K4, S1–S3 and T5. This PR is the distance family only (4a). The time-series checks (S1–S3, T5) reuse `time_series` evidence and come next as 4b, from main. The split keeps each PR near the ~300-line guide.
2. **K1 uses each feature's present values**, not only complete rows, and the population variance on the stored scale. It needs at least two numeric features with spread. "Over 50%" is read strictly (`> 0.5`). Every feature's share is reported, not only the dominant ones.
3. **K2 counts every row whose full feature tuple, as stored, matches another row.** Missing cells match missing cells. It signals on any such row, as W1 and W2 do for exact matches.
4. **K3 needs a threshold the spec doesn't give.** I chose a median farthest-to-nearest ratio under 1.5. On independent Gaussian features that is reached at about 100 dimensions (about 16.9 at 3, 3.6 at 10, 2.0 at 30, 1.45 at 100; 500 points). It is a fixed constant in the registry, not a verdict.
5. **K3's sample is drawn from complete rows** (every numeric feature parses) with `random.Random(sample_seed).sample`, kept in table order. Features are standardized on the sample; a constant feature is left out and listed. Rows with a zero-distance neighbour are counted apart (K2 covers them) rather than giving an infinite ratio. It needs 30 sampled rows. Its features are not capped; the pairwise work is capped by the sample (at most 499,500 distances), and cost grows linearly with the feature count (about 1 s at 150 features on 1,000 rows).
6. **K4 names every non-numeric feature** with a reason: identifier role, categorical, or the inferred type (text, date). It doesn't propose an encoding.
7. **No family limit text yet**, as in slices 2 and 3: it comes with the dedicated HTML section.

## After API Kate's review (ask 66e9bfb22965, 2026-12-06)

Kate (API instance, `independent`) found blocking gaps in wording and contract. Changes in the second commit:
- K1 no longer says a feature "dominates any unscaled distance"; it says the feature carries over 0.5 of the summed feature variance on the stored scales. Constant features are listed apart and don't count toward the two-feature minimum.
- K2 no longer says "zero distance under any metric"; matching rows are at zero distance only where the metric and preprocessing accept those values. Missing matches missing, now tested.
- K3's population is stated: the median is over sampled rows whose nearest distance is not zero, in the standardized numeric projection, which can differ from K2's full-tuple duplicates (tested). `ratios_evaluated` and `incomplete_rows` are reported. The 1.5 threshold is called a fixed descriptive heuristic. Item 4's dimension figures come from one run of 500 points; they are an illustration, not a property.
- K4 naming text and date features (beyond the spec's "categorical or identifier") is the implementer's extension, now tested.

## After API Kate's round 3 and Codex (2026-12-06)

- K1 finds stored constants before centering, as L1 and K3 do (Kate round 3 and a Codex P2 found the same case independently).
- K4 gives each named feature's basis: `human-declared` for a type set in `columns.<name>.type` or an identifier role declared there, otherwise `inferred`.
- K3's strict-threshold test now patches the median, so it checks the unrounded comparison (Kate round 2).

"""Spec 036 slice 1: the `fits` block, the preprocessing record and OLS with G1, G2, G7.

Implementer tests (claude:fathom) for the requirement records FT-ST36-R1/R2/R3/R6, which API Kate wrote
(author_role independent); her review of these tests doesn't make her their author. Each check has a planted
fixture and a decoy (CHARTER; DG-RF)."""
import json
import random
import re
import sys

import pytest

import fathom.fits as fx
from fathom.config import validate_config
from fathom.profiler import profile
from test_diagnostics_035 import write

BANNED = re.compile(r"significan|accuracy|predictive performance|\bcauses\b|effect of|p-value|segment", re.I)


def linear(tmp_path, n=300, name="l.csv", seed=36):
    """y = 2 + 3x - 1.5z + 4[colour=b] + noise; colour a is the most frequent level."""
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        x, z = rnd.gauss(0, 1), rnd.gauss(0, 2)
        colour = "a" if i % 5 < 3 else "b" if i % 5 == 3 else "c"
        y = 2 + 3 * x - 1.5 * z + (4 if colour == "b" else 0) + rnd.gauss(0, 0.5)
        rows.append([f"{x:.6f}", f"{z:.6f}", colour, f"{y:.6f}"])
    return write(tmp_path, ["x", "z", "colour", "y"], rows, name)


def ols(features=("x", "z", "colour"), target="y", name="m"):
    return {"name": name, "target": target, "method": "ols", "features": list(features)}


def fit(doc, i=0):
    return doc["fits"]["regression"][i]


def findings(doc):
    return [f for f in doc["findings"] if f["id"].startswith("fits-")]


def test_absent_block_fits_nothing(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a fit ran without a fits block")
    monkeypatch.setattr(fx, "ols", boom)
    data = linear(tmp_path)
    for cfg in ({}, {"target": "y"}):
        doc = profile(data, cfg).document
        assert "fits" not in doc and not findings(doc)


@pytest.mark.parametrize("block, message", [
    ({"regression": [{**ols(), "method": "logistic"}]}, "slice 3"),
    ({"regression": [ols()], "clustering": []}, "slice 4"),
    ({"regression": [ols()], "sensitivity": {"resamples": 10}}, "slice 5"),
    ({"regression": [ols(features=["x", "y"])]}, "must not include its target"),
    ({"regression": [ols(features=["nope"])]}, "unknown column"),
    ({"regression": [ols(), ols()]}, "distinct"),
    ({"regression": [{**ols(), "method": "auto"}]}, "method must be"),
    ({"regression": []}, "nonempty"),
    ({"model": []}, "fits must be"),
])
def test_configuration_is_strict(block, message):
    with pytest.raises(ValueError, match=message):
        validate_config({"fits": block}, ["x", "z", "colour", "y"])


def test_ols_recovers_a_planted_linear_relationship(tmp_path):
    doc = profile(linear(tmp_path), {"fits": {"regression": [ols()]}}).document
    f = fit(doc)
    coef = {c["term"]: c for c in f["G2"]["coefficients"]}
    assert f["status"] == "fitted" and f["design"] == ["(intercept)", "x", "z", "colour=b", "colour=c"]
    assert abs(coef["x"]["estimate"] - 3) < 0.1 and abs(coef["z"]["estimate"] + 1.5) < 0.05
    assert abs(coef["colour=b"]["estimate"] - 4) < 0.2 and abs(coef["colour=c"]["estimate"]) < 0.2
    assert coef["(intercept)"]["standardized"] is None and coef["x"]["standardized"] > 0 and coef["x"]["se"] > 0
    assert f["G1"]["r2"] > 0.95 and f["G1"]["adjusted_r2"] <= f["G1"]["r2"] and f["G1"]["basis"] == "in-sample"
    assert f["preprocessing"]["categorical"]["colour"] == {"reference": "a", "levels": ["a", "b", "c"]}
    assert f["G7"]["status"] == "no_signal" and f["G7"]["condition_number"] < fx.CONDITION_LIMIT
    std = f["preprocessing"]["standardization"]
    assert std["applied_to_fit"].startswith("none") and "ddof 1" in std["convention"]
    assert set(std["terms"]) == {"x", "z", "colour=b", "colour=c"} and std["target"]["sd"] > 0
    assert abs(coef["x"]["standardized"] - coef["x"]["estimate"] * std["terms"]["x"]["sd"] / std["target"]["sd"]) < 1e-4
    by_id = {x["id"]: x for x in findings(doc)}
    assert set(by_id) == {"fits-0-G1", "fits-0-G2", "fits-0-G7"}
    assert all(x["kind"] == "observation" for x in by_id.values())
    assert "in-sample R²" in by_id["fits-0-G1"]["message"] and fx.SE_SENTENCE in by_id["fits-0-G2"]["message"]
    assert by_id["fits-0-G7"]["message"].endswith(fx.LIMITS)
    assert "colour against a" in by_id["fits-0-G2"]["message"]


def test_preprocessing_is_recorded_and_rebuilds_the_design(tmp_path):
    rnd = random.Random(7)
    rows, raw = [], []
    for i in range(120):
        x = None if i % 10 == 0 else round(rnd.gauss(0, 1), 5)
        shade = None if i % 13 == 0 else ("dark" if i % 4 == 0 else "light" if i % 4 == 1 else "mid")
        y = None if i % 15 == 0 else round(1 + 2 * (x or 0) + (3 if shade == "dark" else 0) + rnd.gauss(0, 1), 5)
        raw.append((x, shade, y))
        rows.append([f"id-{i:04d}", "" if x is None else f"{x:.5f}", "" if shade is None else shade,
                     f"level{i % 12}", "note " + str(i), "" if y is None else f"{y:.5f}"])
    data = write(tmp_path, ["row_id", "x", "shade", "many", "note", "y"], rows)
    cfg = {"columns": {"row_id": {"role": "identifier"}},
           "fits": {"regression": [ols(features=["row_id", "x", "shade", "many", "note"])]}}
    f = fit(profile(data, cfg).document)
    pre = f["preprocessing"]
    refused = {r["column"]: r["reason"] for r in pre["refused"]}
    assert set(refused) == {"row_id", "many", "note"}
    assert refused["row_id"] == "identifier role" and "more than 10" in refused["many"]
    assert pre["dropped_by_column"] == {"y": sum(1 for r in raw if r[2] is None), "x": sum(1 for r in raw if r[0] is None),
                                        "shade": sum(1 for r in raw if r[1] is None)}
    assert pre["imputation"] == "none" and pre["sampling"]["policy"] == "all complete rows"

    # Rebuild the design from the record alone, independently of fits.py, and compare rows, columns and values.
    import numpy as np
    used = [c for c in ["x", "shade"] if c not in refused]
    complete = [r for r in raw if None not in r]
    assert pre["rows_complete"] == len(complete) == f["rows_used"] and pre["rows_dropped"] == 120 - len(complete)
    ref = pre["categorical"]["shade"]["reference"]
    counts = {lv: sum(1 for r in complete if r[1] == lv) for lv in ("dark", "light", "mid")}
    assert ref == max(sorted(counts), key=lambda lv: counts[lv]) and pre["categorical"]["shade"]["levels"] == sorted(counts)
    others = [lv for lv in pre["categorical"]["shade"]["levels"] if lv != ref]
    names = ["(intercept)", "x"] + [f"shade={lv}" for lv in others]
    assert used == ["x", "shade"] and f["design"] == names
    X = np.array([[1.0, r[0]] + [1.0 if r[1] == lv else 0.0 for lv in others] for r in complete])
    y = np.array([r[2] for r in complete])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    coef = {c["term"]: c["estimate"] for c in f["G2"]["coefficients"]}
    assert all(abs(coef[n] - b) <= 1e-5 * max(1.0, abs(b)) for n, b in zip(names, beta))
    std = pre["standardization"]
    assert abs(std["target"]["mean"] - y.mean()) < 1e-4 and abs(std["target"]["sd"] - y.std(ddof=1)) < 1e-4
    for j, n in enumerate(names[1:], start=1):
        assert abs(std["terms"][n]["mean"] - X[:, j].mean()) < 1e-4 and abs(std["terms"][n]["sd"] - X[:, j].std(ddof=1)) < 1e-4


def test_g7_names_aliased_columns_and_ill_conditioning(tmp_path):
    rnd = random.Random(1)
    exact, rounded, near = [], [], []
    for i in range(100):
        a, b = round(rnd.gauss(0, 1), 2), round(rnd.gauss(0, 1), 2)
        y = a - b + rnd.gauss(0, 1)
        exact.append([f"{a:.2f}", f"{b:.2f}", f"{a + 2 * b:.2f}", f"{y:.6f}"])
        g, h = rnd.gauss(0, 1), rnd.gauss(0, 1)
        rounded.append([f"{g:.6f}", f"{h:.6f}", f"{g + 2 * h:.6f}", f"{y:.6f}"])
        near.append([f"{g:.6f}", f"{h:.6f}", f"{g + 2 * h + rnd.gauss(0, 0.001):.6f}", f"{y:.6f}"])
    cfg = {"fits": {"regression": [ols(features=["a", "b", "s"])]}}
    doc = profile(write(tmp_path, ["a", "b", "s", "y"], exact), cfg).document
    g7 = fit(doc)["G7"]
    assert g7["status"] == "signal" and g7["aliased"] == ["s"] and not g7["near_dependent"]
    assert fit(doc)["design"] == ["(intercept)", "a", "b"]
    message = next(x for x in findings(doc) if x["id"] == "fits-0-G7")["message"]
    assert "rank deficient; aliased columns dropped: s" in message and not BANNED.search(message)
    # s = a + 2b written to 6 decimals: dependent only up to the rounding of the file, so kept and flagged,
    # not called rank deficient
    doc = profile(write(tmp_path, ["a", "b", "s", "y"], rounded, "r.csv"), cfg).document
    g7 = fit(doc)["G7"]
    assert g7["status"] == "signal" and g7["near_dependent"] == ["s"] and not g7["aliased"]
    assert fit(doc)["design"] == ["(intercept)", "a", "b", "s"]
    message = next(x for x in findings(doc) if x["id"] == "fits-0-G7")["message"]
    assert "near-dependent columns kept" in message and "rank deficient" not in message and not BANNED.search(message)
    doc = profile(write(tmp_path, ["a", "b", "s", "y"], near, "n.csv"), cfg).document
    g7 = fit(doc)["G7"]
    assert g7["status"] == "signal" and not g7["aliased"] and not g7["near_dependent"]
    assert g7["condition_number"] >= fx.CONDITION_LIMIT and g7["at_or_above_threshold"]
    assert not BANNED.search(" ".join(x["message"] for x in findings(doc)) + json.dumps(doc["fits"]))


def test_alias_test_is_free_of_offsets_and_scales(tmp_path):
    rnd = random.Random(5)
    rows, truth = [], {"(intercept)": 2.0, "big": 3e-12, "small": 500.0, "offset": 0.5, "huge": 2.0}
    for i in range(100):
        big, small = (1 if i % 2 else -1) * 1e12, (1 if (i // 2) % 2 else -1) * 0.001
        offset = round(1e9 + rnd.gauss(0, 1), 3)  # API Kate round 2: order-one variation on a 1e9 offset
        huge = 1e12 + rnd.choice((-1, 0, 1))  # API Kate round 3: 1e12 +- 1 varies, so it is not constant
        y = 2 + 3e-12 * big + 500 * small + 0.5 * (offset - 1e9) + 2 * (huge - 1e12)
        rows.append([f"{big:.6e}", f"{small:.6e}", f"{small:.6e}", f"{offset:.3f}", f"{huge:.0f}", f"{y:.9f}"])
    data = write(tmp_path, ["big", "small", "dup", "offset", "huge", "y"], rows)
    f = fit(profile(data, {"fits": {"regression": [ols(features=["big", "small", "dup", "offset", "huge"])]}}).document)
    # Codex: an exact duplicate of a small-scale column beside a huge one is still aliased
    assert f["status"] == "fitted" and f["G7"]["aliased"] == ["dup"] and not f["G7"]["near_dependent"]
    assert f["design"] == ["(intercept)", "big", "small", "offset", "huge"]
    coef = {c["term"]: c["estimate"] for c in f["G2"]["coefficients"]}
    # 1e-7, not 1e-4: solving on the stored design missed 1e-4 on compat CI at 158c238 (BLAS-dependent, ~1e-5 here)
    for term in ("big", "small", "offset", "huge"):  # stored-unit estimates are right, not only the column list
        assert abs(coef[term] - truth[term]) <= 1e-7 * abs(truth[term]), term


def test_offset_solve_reports_the_stored_unit_intercept_and_standard_errors(tmp_path):
    # Compat CI at 158c238: solving on the stored design lost the slopes' digits to the 1e12 offset (BLAS-dependent).
    # The fit now subtracts each feature's first value before solving; the intercept and every SE must still be the
    # stored-design ones. Planted: features far from zero, so a missing restore moves the intercept by ~3000.
    rnd = random.Random(7)
    rows, X, Y = [], [], []
    for i in range(120):
        x, z = 1000 + rnd.gauss(0, 3), 200 + rnd.gauss(0, 1)
        colour = "a" if i % 3 else "b"
        y = 7 + 3 * x - 2 * z + (1.5 if colour == "b" else 0) + rnd.gauss(0, 0.5)
        x, z, y = float(f"{x:.4f}"), float(f"{z:.4f}"), float(f"{y:.4f}")
        rows.append([f"{x:.6f}", f"{z:.6f}", colour, f"{y:.6f}"])
        X.append([1.0, x, z, 1.0 if colour == "b" else 0.0])
        Y.append(y)
    f = fit(profile(write(tmp_path, ["x", "z", "colour", "y"], rows), {"fits": {"regression": [ols()]}}).document)
    assert f["design"] == ["(intercept)", "x", "z", "colour=b"]
    np = pytest.importorskip("numpy")
    X, Y = np.array(X), np.array(Y)
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ X.T @ Y
    resid = Y - X @ beta
    se = np.sqrt(float(resid @ resid) / (len(Y) - 4) * np.diag(xtx_inv))
    for c, b, s in zip(f["G2"]["coefficients"], beta, se):
        assert abs(c["estimate"] - b) <= 1e-5 * max(abs(b), 1), c["term"]
        assert abs(c["se"] - s) <= 1e-5 * s, c["term"]
    assert abs(f["G2"]["coefficients"][0]["estimate"] - 7) < 50  # decoy: an unrestored intercept is off by ~3000


def test_affine_duplicate_with_a_large_offset_is_aliased(tmp_path):
    # Codex on b82c2f6: z = x - 1e12 exactly in the stored values, so z is aliased whatever the offset
    zs = [(-1, 0, 1)[i % 3] for i in range(99)] + [1]
    rows = [[f"{1e12 + z:.0f}", str(z), f"{2 + 3 * z + (0.1 if i % 7 == 0 else 0):.3f}"] for i, z in enumerate(zs)]
    data = write(tmp_path, ["x", "z", "y"], rows)
    f = fit(profile(data, {"fits": {"regression": [ols(features=["x", "z"])]}}).document)
    assert f["status"] == "fitted" and f["G7"]["aliased"] == ["z"] and f["design"] == ["(intercept)", "x"]
    assert f["G7"]["status"] == "signal"


def test_terms_keep_distinct_labels_and_identities(tmp_path):
    # Codex on b82c2f6: a numeric column literally named like an indicator must not share its label
    rnd = random.Random(8)
    rows = []
    for i in range(200):
        colour, other = "abc"[i % 3], rnd.gauss(0, 1)
        rows.append([colour, f"{other:.6f}", f"{1 + 2 * (colour == 'b') + other + rnd.gauss(0, 0.1):.6f}"])
    data = write(tmp_path, ["colour", "colour=b", "y"], rows)
    f = fit(profile(data, {"fits": {"regression": [ols(features=["colour", "colour=b"])]}}).document)
    terms = [c["term"] for c in f["G2"]["coefficients"]]
    assert f["status"] == "fitted" and len(terms) == len(set(terms)) == 4
    ident = {(c["column"], c["level"]): c for c in f["G2"]["coefficients"]}
    assert set(ident) == {(None, None), ("colour", "b"), ("colour", "c"), ("colour=b", None)}
    assert ident[("colour=b", None)]["term"] == "colour=b" and ident[("colour", "b")]["term"] == "colour=b (2)"
    assert abs(ident[("colour", "b")]["estimate"] - 2) < 0.1 and abs(ident[("colour=b", None)]["estimate"] - 1) < 0.1
    std = f["preprocessing"]["standardization"]["terms"]
    assert len(std) == 3 and {(t["column"], t["level"]) for t in std.values()} == set(ident) - {(None, None)}


def test_g7_reads_the_standardized_features_without_the_intercept(tmp_path):
    """Reading 15 (Zach, 2026-12-15): G7's statistic is L1's, the condition number of the centred, standardized
    features with the intercept left out. Decoy: a feature far from zero with a small spread, independent of the
    other, is well conditioned here; with the intercept in a unit-length design it read far above the limit."""
    np = pytest.importorskip("numpy")
    rnd = random.Random(15)
    rows, mat = [], []
    for _ in range(200):
        a, b = rnd.gauss(0, 1), 1000 + rnd.gauss(0, 0.01)
        c = a + rnd.gauss(0, 0.02)
        y = a + rnd.gauss(0, 1)
        rows.append([f"{a:.6f}", f"{b:.6f}", f"{c:.6f}", f"{y:.6f}"])
        mat.append([float(v) for v in rows[-1][:3]])
    data = write(tmp_path, ["a", "b", "c", "y"], rows, "g7.csv")
    mat = np.array(mat)

    def standardized(cols):
        f = mat[:, cols] - mat[:, cols].mean(axis=0)
        return float(np.linalg.cond(f / np.linalg.norm(f, axis=0)))

    doc = profile(data, {"fits": {"regression": [ols(features=["a", "b"])]}}).document
    g7 = fit(doc)["G7"]
    assert g7["status"] == "no_signal" and not g7["at_or_above_threshold"]
    assert abs(g7["condition_number"] - standardized([0, 1])) <= 1e-5 * standardized([0, 1]) < fx.CONDITION_LIMIT
    assert g7["condition_number_stored"] >= fx.CONDITION_LIMIT  # information only: it doesn't signal
    design = np.column_stack([np.ones(len(mat)), mat[:, :2]])
    assert float(np.linalg.cond(design / np.linalg.norm(design, axis=0))) >= fx.CONDITION_LIMIT  # the old reading
    message = next(x for x in findings(doc) if x["id"] == "fits-0-G7")["message"]
    assert "of the standardized features, intercept left out" in message and "information only" in message
    assert "at or above" not in message
    # the same statistic signals on two nearly collinear features, and agrees with the direct computation
    doc = profile(data, {"fits": {"regression": [ols(features=["a", "c"])]}}).document
    g7 = fit(doc)["G7"]
    assert g7["status"] == "signal" and g7["at_or_above_threshold"] and not g7["near_dependent"]
    assert abs(g7["condition_number"] - standardized([0, 2])) <= 1e-5 * standardized([0, 2])


def test_g7_signals_at_thirty_not_at_a_nearby_limit(tmp_path):
    """Reading 15's limit is 30, asserted as a literal (API Kate on efe9e69: the other tests read
    fx.CONDITION_LIMIT). Two pairs whose directly computed statistic sits just below and just above 30: a limit
    of 27 would signal the first, one of 34 would miss the second. The tie at the limit is
    test_signal_and_wording_come_from_one_comparison's."""
    np = pytest.importorskip("numpy")
    assert fx.CONDITION_LIMIT == 30.0
    for t, low, high, signal in ((0.068, 27.0, 29.0, False), (0.062, 31.0, 33.0, True)):
        rnd, rows = random.Random(30), []
        for _ in range(400):
            a, e = rnd.gauss(0, 1), rnd.gauss(0, 1)
            rows.append([f"{a:.6f}", f"{a + t * e:.6f}", f"{a + rnd.gauss(0, 1):.6f}"])
        mat = np.array([[float(v) for v in r[:2]] for r in rows])
        centred = mat - mat.mean(axis=0)
        expected = float(np.linalg.cond(centred / np.linalg.norm(centred, axis=0)))
        assert low < expected < high  # the fixture sits where it should, by a computation independent of fits.py
        g7 = fit(profile(write(tmp_path, ["a", "c", "y"], rows, f"t{t}.csv"),
                         {"fits": {"regression": [ols(features=["a", "c"])]}}).document)["G7"]
        assert abs(g7["condition_number"] - expected) <= 1e-5 * expected
        assert g7["at_or_above_threshold"] is signal and g7["status"] == ("signal" if signal else "no_signal")
        assert not g7["aliased"] and not g7["near_dependent"]


def test_alias_cutoffs_are_1e10_and_1e6(tmp_path):
    """Reading 16's cutoffs (Zach, 2026-12-15): what's left of a feature after the intercept and earlier features
    is aliased at most 1e-10 and near-dependent at most 1e-6. s = a + 2b plus a part orthogonal to 1, a and b,
    sized so that what's left (computed here, independently of fits.py) is 3e-11, 3e-10, 3e-7 and 3e-6: each a
    factor of 3 from a cutoff, so a cutoff a decade off in either direction misclassifies one of them."""
    np = pytest.importorskip("numpy")
    assert (fx.EXACT_TOL, fx.ALIAS_TOL) == (1e-10, 1e-6)
    rnd, n = random.Random(16), 120
    a, b, e = (np.array([rnd.gauss(0, 1) for _ in range(n)]) for _ in range(3))
    span = np.column_stack([np.ones(n), a, b])
    e = e - span @ np.linalg.lstsq(span, e, rcond=None)[0]
    e = e / np.linalg.norm(e)
    base = a + 2 * b
    y = [float(v) for v in a - b + np.array([rnd.gauss(0, 1) for _ in range(n)])]
    basis = np.linalg.qr(np.column_stack([a - a.mean(), b - b.mean()]))[0]
    cfg = {"fits": {"regression": [ols(features=["a", "b", "s"])]}}
    for size, aliased, near in ((3e-11, ["s"], []), (3e-10, [], ["s"]), (3e-7, [], ["s"]), (3e-6, [], [])):
        s = np.array([float(repr(float(v))) for v in base + size * np.linalg.norm(base - base.mean()) * e])
        c = (s - s.mean()) / np.linalg.norm(s - s.mean())
        left = float(np.linalg.norm(c - basis @ (basis.T @ c)))
        assert size / 1.01 < left < size * 1.01  # the fixture, as stored, leaves what it should
        rows = [[repr(float(a[i])), repr(float(b[i])), repr(float(s[i])), repr(y[i])] for i in range(n)]
        f = fit(profile(write(tmp_path, ["a", "b", "s", "y"], rows, f"s{size:g}.csv"), cfg).document)
        assert f["status"] == "fitted" and f["G7"]["aliased"] == aliased and f["G7"]["near_dependent"] == near, size
        assert f["design"] == ["(intercept)", "a", "b"] + ([] if aliased else ["s"])
        if aliased or near:
            assert f["G7"]["status"] == "signal"


def test_signal_and_wording_come_from_one_comparison(tmp_path, monkeypatch):
    """At the limit, the figure shown, the flag, the status and the wording agree, whichever side the unrounded
    statistic falls (reading 15: the unrounded statistic is compared, as L1 does)."""
    data = linear(tmp_path)
    cfg = {"fits": {"regression": [ols()]}}
    shown = fit(profile(data, cfg).document)["G7"]["condition_number"]
    monkeypatch.setattr(fx, "CONDITION_LIMIT", shown)  # the rounded number sits exactly on the limit
    doc = profile(data, cfg).document
    g7 = fit(doc)["G7"]
    message = next(x for x in findings(doc) if x["id"] == "fits-0-G7")["message"]
    above = g7["at_or_above_threshold"]
    assert (g7["condition_number"] >= shown) is above and g7["status"] == ("signal" if above else "no_signal")
    assert (f"at or above {shown:g}" in message) is above and f"condition number {g7['condition_number']:g} " in message


def test_g7_compares_the_unrounded_statistic_as_l1_does():
    """API Kate on aee1d39: comparing the rounded figure would signal values just below 30 that L1 doesn't.
    The comparison reads the unrounded statistic; a value that would round up to the limit is shown below it."""
    assert fx.CONDITION_LIMIT == 30.0
    assert fx.g7_reading(29.99997) == (29.9999, False)  # rounds to 30 at six digits; L1 wouldn't signal
    assert fx.g7_reading(29.9999) == (29.9999, False)
    assert fx.g7_reading(30.0) == (30.0, True)
    assert fx.g7_reading(30.00004) == (30.0, True)
    assert fx.g7_reading(29.9) == (29.9, False) and fx.g7_reading(31.23456) == (31.2346, True)
    import fathom.diagnostics as dx  # L1's own comparison, on the same values
    for value in (29.99997, 29.9999, 30.0, 30.00004):
        assert fx.g7_reading(value)[1] is (value >= dx.CONDITION_LIMIT)

def test_budgets_and_failures_end_one_fit_and_the_run_continues(tmp_path, monkeypatch):
    data = linear(tmp_path)
    regs = [ols(name=f"m{i}") for i in range(5)]
    doc = profile(data, {"fits": {"regression": regs}}).document
    assert [f["status"] for f in doc["fits"]["regression"]] == ["fitted"] * 4 + ["over_budget"]
    assert {x["id"] for x in findings(doc)} >= {f"fits-{i}-G7" for i in range(4)} | {"fits-4-status"}
    cols = [f"c{i}" for i in range(14)]
    wide = write(tmp_path, cols, [[f"{random.Random(i * 14 + j).gauss(0, 1):.6f}" for j in range(14)] for i in range(40)], "w.csv")
    doc = profile(wide, {"fits": {"regression": [ols(features=cols[:13], target="c13", name="wide"),
                                                 ols(features=cols[:2], target="c13", name="after")]}}).document
    assert fit(doc)["status"] == "over_budget" and "12 features" in fit(doc)["budget"] and fit(doc, 1)["status"] == "fitted"
    import numpy
    real, calls = numpy.linalg.qr, []
    def fail_once(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise numpy.linalg.LinAlgError("x")
        return real(*a, **k)
    monkeypatch.setattr(numpy.linalg, "qr", fail_once)
    doc = profile(data, {"fits": {"regression": [ols(), ols(name="after")]}}).document
    assert fit(doc)["status"] == "failed" and fit(doc)["error"] == "LinAlgError" and fit(doc, 1)["status"] == "fitted"
    assert "failed" in next(x for x in findings(doc) if x["id"] == "fits-0-status")["message"]
    assert next(x for x in findings(doc) if x["id"] == "fits-1-G7")["message"].endswith(fx.LIMITS)


def test_a_singular_design_fails_and_the_run_continues(tmp_path):
    rows = [["7", f"{i % 9}", f"{(i * 37) % 11:.1f}"] for i in range(60)]
    data = write(tmp_path, ["flat", "x", "y"], rows)
    doc = profile(data, {"fits": {"regression": [ols(features=["flat"], name="singular"),
                                                 ols(features=["flat", "x"], name="after")]}}).document
    assert fit(doc)["status"] == "failed" and fit(doc)["error"] == "LinAlgError"
    after = fit(doc, 1)
    assert after["status"] == "fitted" and after["G7"]["aliased"] == ["flat"] and after["design"] == ["(intercept)", "x"]


def test_missing_numpy_is_named(tmp_path, monkeypatch):
    data = linear(tmp_path)
    monkeypatch.setitem(sys.modules, "numpy", None)
    f = fit(profile(data, {"fits": {"regression": [ols()]}}).document)
    assert f["status"] == "failed" and f["reason"] == "numpy is not installed"


def test_a_non_finite_recorded_number_fails_that_fit_only(tmp_path, monkeypatch):
    real_ols, real_sig, state = fx.ols, fx.sig, {"bad": False}
    def ols_flag(spec, *a, **k):
        state["bad"] = spec["name"] == "bad"
        return real_ols(spec, *a, **k)
    def sig(value):  # only the recorded standardization means go non-finite, nothing the old guard read
        import inspect
        caller = inspect.stack()[1].code_context or [""]
        return float("nan") if state["bad"] and '"mean"' in caller[0] else real_sig(value)
    monkeypatch.setattr(fx, "ols", ols_flag)
    monkeypatch.setattr(fx, "sig", sig)
    doc = profile(linear(tmp_path), {"fits": {"regression": [ols(name="bad"), ols(name="after")]}}).document
    assert fit(doc)["status"] == "failed" and fit(doc)["error"] == "ArithmeticError"
    assert fit(doc, 1)["status"] == "fitted"
    json.dumps(doc, allow_nan=False)


def test_every_emitted_number_is_checked_for_finiteness():
    assert fx.finite({"a": [1.0, {"b": 2.0}], "c": None, "d": "text"})
    for bad in (float("inf"), float("-inf"), float("nan")):
        assert not fx.finite({"preprocessing": {"standardization": {"terms": {"x": {"mean": 0.0, "sd": bad}}}}})
        assert not fx.finite([{"G1": {"adjusted_r2": bad}}])


def test_targets_that_ols_cannot_use(tmp_path):
    rows = [[str(i), "yes" if i % 2 else "no", "5", f"{(i * 7) % 13}"] for i in range(60)]
    data = write(tmp_path, ["x", "label", "k", "v"], rows, "t2.csv")
    after = ols(features=["x"], target="v", name="after")
    doc = profile(data, {"fits": {"regression": [ols(features=["x"], target="label"), after]}}).document
    assert fit(doc)["status"] == "not_applicable" and "numeric target" in fit(doc)["reason"]
    assert fit(doc, 1)["status"] == "fitted"
    doc = profile(data, {"fits": {"regression": [ols(features=["x"], target="k"), after]}}).document
    assert fit(doc)["status"] == "insufficient_data" and "constant" in fit(doc)["reason"]
    assert fit(doc, 1)["status"] == "fitted"


def test_overflow_ends_the_fit_as_failed(tmp_path):
    rows = [[str(i), f"{(1 if i % 2 else -1) * 1e200 + i * 1e190:.6e}"] for i in range(40)]
    data = write(tmp_path, ["x", "y"], rows)
    doc = profile(data, {"fits": {"regression": [ols(features=["x"])]}}).document
    assert fit(doc)["status"] == "failed" and fit(doc)["error"] == "ArithmeticError"
    json.dumps(doc, allow_nan=False)


def test_large_tables_use_a_fixed_sample(tmp_path, monkeypatch):
    monkeypatch.setattr(fx, "MAX_ROWS", 50)
    data = linear(tmp_path, n=120)
    a = fit(profile(data, {"sample_seed": 3, "fits": {"regression": [ols()]}}).document)
    b = fit(profile(data, {"sample_seed": 3, "fits": {"regression": [ols()]}}).document)
    assert a["rows_used"] == 50 and a["preprocessing"]["sampling"]["policy"].startswith("fixed sample of 50")
    assert a["preprocessing"]["rows_complete"] == 120 and a == b


def test_output_is_byte_identical_and_wording_stays_inside_the_rules(tmp_path):
    data = linear(tmp_path)
    cfg = {"fits": {"regression": [ols(), ols(features=["x"], name="small")]}}
    one, two = (json.dumps(profile(data, cfg).document, sort_keys=True) for _ in range(2))
    assert one == two
    doc = profile(data, cfg).document
    text = " ".join(x["message"] for x in findings(doc)) + json.dumps(doc["fits"])
    assert not BANNED.search(text)
    assert all(not x["message"].startswith("Fit") or "R²" not in x["message"] or "in-sample R²" in x["message"]
               for x in findings(doc))

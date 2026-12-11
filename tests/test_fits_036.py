"""Spec 036 slice 1: the `fits` block, the preprocessing record and OLS with G1, G2, G7.

FT-ST36-R1/R2/R3/R6 (Kate, independent). Each check has a planted fixture and a decoy (CHARTER; DG-RF)."""
import json
import random
import re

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
    rows = []
    for i in range(120):
        x = "" if i % 10 == 0 else f"{rnd.gauss(0, 1):.5f}"
        y = "" if i % 15 == 0 else f"{rnd.gauss(0, 1):.5f}"
        many = f"level{i % 12}"
        rows.append([f"id-{i:04d}", x, many, "note " + str(i), y])
    data = write(tmp_path, ["row_id", "x", "many", "note", "y"], rows)
    cfg = {"columns": {"row_id": {"role": "identifier"}},
           "fits": {"regression": [ols(features=["row_id", "x", "many", "note"])]}}
    f = fit(profile(data, cfg).document)
    pre = f["preprocessing"]
    refused = {r["column"]: r["reason"] for r in pre["refused"]}
    assert refused["row_id"] == "identifier role" and "more than 10" in refused["many"] and "note" in refused
    missing_x = sum(1 for i in range(120) if i % 10 == 0)
    missing_y = sum(1 for i in range(120) if i % 15 == 0)
    both = sum(1 for i in range(120) if i % 10 == 0 and i % 15 == 0)
    assert pre["dropped_by_column"] == {"y": missing_y, "x": missing_x}
    assert pre["rows_complete"] == 120 - missing_x - missing_y + both == f["rows_used"]
    assert pre["rows_dropped"] == 120 - pre["rows_complete"] and pre["imputation"] == "none"
    assert f["design"] == ["(intercept)", "x"]


def test_g7_names_aliased_columns_and_ill_conditioning(tmp_path):
    rnd = random.Random(1)
    exact, near = [], []
    for i in range(100):
        a, b = rnd.gauss(0, 1), rnd.gauss(0, 1)
        y = a - b + rnd.gauss(0, 1)
        exact.append([f"{a:.6f}", f"{b:.6f}", f"{a + 2 * b:.6f}", f"{y:.6f}"])
        near.append([f"{a:.6f}", f"{b:.6f}", f"{a + 2 * b + rnd.gauss(0, 0.001):.6f}", f"{y:.6f}"])
    cfg = {"fits": {"regression": [ols(features=["a", "b", "s"])]}}
    doc = profile(write(tmp_path, ["a", "b", "s", "y"], exact), cfg).document
    g7 = fit(doc)["G7"]
    assert g7["status"] == "signal" and g7["aliased"] == ["s"] and fit(doc)["design"] == ["(intercept)", "a", "b"]
    assert "aliased columns dropped: s" in next(x for x in findings(doc) if x["id"] == "fits-0-G7")["message"]
    g7 = fit(profile(write(tmp_path, ["a", "b", "s", "y"], near, "n.csv"), cfg).document)["G7"]
    assert g7["status"] == "signal" and not g7["aliased"] and g7["condition_number"] >= fx.CONDITION_LIMIT


def test_budgets_and_failures_end_one_fit_and_the_run_continues(tmp_path, monkeypatch):
    data = linear(tmp_path)
    regs = [ols(name=f"m{i}") for i in range(5)]
    doc = profile(data, {"fits": {"regression": regs}}).document
    assert [f["status"] for f in doc["fits"]["regression"]] == ["fitted"] * 4 + ["over_budget"]
    wide = write(tmp_path, [f"c{i}" for i in range(14)], [[str(i + j) for j in range(14)] for i in range(40)], "w.csv")
    f = fit(profile(wide, {"fits": {"regression": [ols(features=[f"c{i}" for i in range(13)], target="c13")]}}).document)
    assert f["status"] == "over_budget" and "12 features" in f["budget"]
    import numpy
    monkeypatch.setattr(numpy.linalg, "qr", lambda *a, **k: (_ for _ in ()).throw(numpy.linalg.LinAlgError("x")))
    doc = profile(data, {"fits": {"regression": [ols()]}}).document
    assert fit(doc)["status"] == "failed" and fit(doc)["error"] == "LinAlgError"
    assert "failed" in next(x for x in findings(doc) if x["id"] == "fits-0-status")["message"]


def test_targets_that_ols_cannot_use(tmp_path):
    rows = [[str(i), "yes" if i % 2 else "no", "5"] for i in range(60)]
    data = write(tmp_path, ["x", "label", "k"], rows)
    f = fit(profile(data, {"fits": {"regression": [ols(features=["x"], target="label")]}}).document)
    assert f["status"] == "not_applicable" and "numeric target" in f["reason"]
    f = fit(profile(data, {"fits": {"regression": [ols(features=["x"], target="k")]}}).document)
    assert f["status"] == "insufficient_data" and "constant" in f["reason"]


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

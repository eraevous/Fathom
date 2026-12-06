"""Spec 035 slice 4a: the distance family (K1, K2, K3, K4). FT-DX35-R1..R6 (Kate, independent).

Every check has a planted fixture and a clean decoy (CHARTER; DG-RF)."""
import json
import random

from fathom.profiler import profile

import fathom.diagnostics as dx
from test_diagnostics_035 import BANNED, results, write

DISTANCE_IDS = ("K1", "K2", "K3", "K4")


def cfg(families=("distance",), **extra):
    return {"target": "label", "diagnostics": {"task": "classification", "families": list(families)}, **extra}


def decoy(tmp_path, n=200, dims=3, name="d.csv"):
    """Numeric features on comparable scales, no duplicates, low dimension: none of K1 to K4 fires."""
    rnd = random.Random(354)
    rows = [[f"{rnd.gauss(0, 1):.6f}" for _ in range(dims)] + ["yes" if i % 2 else "no"] for i in range(n)]
    return write(tmp_path, [f"x{j}" for j in range(dims)] + ["label"], rows, name)


def test_clean_decoy_fires_no_distance_check(tmp_path):
    r = results(profile(decoy(tmp_path), cfg()).document)
    assert {k: r[k]["status"] for k in DISTANCE_IDS} == dict.fromkeys(DISTANCE_IDS, "no_signal")
    assert r["K3"]["median_ratio"] >= dx.CONTRAST_LIMIT and r["K3"]["sample_rows"] == 200
    assert abs(sum(s["variance_share"] for s in r["K1"]["shares"]) - 1) < 1e-3
    assert "farthest-to-nearest" in dx.describe(r["K3"])


def test_distance_family_is_gated(tmp_path):
    r = results(profile(decoy(tmp_path), cfg(families=["linear"])).document)
    assert {r[k]["status"] for k in DISTANCE_IDS} == {"not_applicable"}


def test_k1_names_a_feature_that_dominates_the_stored_scale(tmp_path):
    rnd = random.Random(1)
    rows = [[f"{rnd.gauss(0, 1):.5f}", f"{rnd.gauss(0, 1000):.2f}", "yes" if i % 2 else "no"] for i in range(80)]
    k1 = results(profile(write(tmp_path, ["small", "income", "label"], rows), cfg()).document)["K1"]
    assert k1["status"] == "signal" and [h["feature"] for h in k1["features"]] == ["income"]
    assert k1["features"][0]["variance_share"] > dx.SCALE_SHARE and "dominate" in dx.describe(k1)


def test_k1_needs_two_numeric_features_with_spread(tmp_path):
    rows = [[f"{i}", "a" if i % 2 else "b", "yes" if i % 2 else "no"] for i in range(40)]
    k1 = results(profile(write(tmp_path, ["x", "colour", "label"], rows), cfg()).document)["K1"]
    assert k1["status"] == "insufficient_data" and "colour" in k1["not_evaluated"]


def test_k2_exact_duplicates_sit_at_zero_distance(tmp_path):
    rows = [[f"{i % 50}", f"{(i % 50) * 3}", "yes" if i % 2 else "no"] for i in range(60)]
    k2 = results(profile(write(tmp_path, ["a", "b", "label"], rows), cfg()).document)["K2"]
    assert k2["status"] == "signal" and k2["rows_with_duplicate"] == 20 and k2["groups"] == 10
    assert k2["share_of_rows"] == round(20 / 60, 4) and "zero distance" in dx.describe(k2)


def test_k3_concentrates_in_many_dimensions_on_a_fixed_sample(tmp_path):
    data = decoy(tmp_path, n=1100, dims=150, name="wide.csv")
    one = results(profile(data, cfg(sample_seed=7)).document)["K3"]
    assert one["status"] == "signal" and one["median_ratio"] < dx.CONTRAST_LIMIT
    assert one["sample_rows"] == dx.DISTANCE_SAMPLE and one["complete_rows"] == 1100 and one["seed"] == 7
    assert "close to equally far apart" in dx.describe(one)
    assert results(profile(data, cfg(sample_seed=7)).document)["K3"] == one


def test_k3_counts_rows_at_zero_distance_apart(tmp_path):
    rnd = random.Random(5)
    base = [[f"{rnd.gauss(0, 1):.5f}", f"{rnd.gauss(0, 1):.5f}"] for _ in range(40)]
    rows = [b + ["yes" if i % 2 else "no"] for i, b in enumerate(base + base[:4])]
    k3 = results(profile(write(tmp_path, ["a", "b", "label"], rows), cfg()).document)["K3"]
    assert k3["rows_at_zero_distance"] == 8 and k3["status"] == "no_signal"
    few = write(tmp_path, ["a", "b", "label"], rows[:10], "few.csv")
    assert results(profile(few, cfg()).document)["K3"]["status"] == "insufficient_data"


def test_k4_names_features_a_numeric_metric_cannot_use(tmp_path):
    rows = [[f"{i * 0.5}", ["red", "blue"][i % 2], f"{1000 + i}", "yes" if i % 2 else "no"] for i in range(60)]
    c = cfg()
    c["columns"] = {"order": {"role": "identifier"}}
    k4 = results(profile(write(tmp_path, ["x", "colour", "order", "label"], rows), c).document)["K4"]
    reasons = {h["feature"]: h["reason"] for h in k4["features"]}
    assert k4["status"] == "signal" and reasons == {"colour": "categorical", "order": "identifier role"}


def test_distance_checks_label_inferred_types_wording_and_bytes(tmp_path):
    data = decoy(tmp_path, n=150)
    one, two = profile(data, cfg()).to_json(), profile(data, cfg()).to_json()
    assert one == two
    d = json.loads(one)["diagnostics"]
    assert {"x0", "x1", "x2"} <= set(d["type_basis"]["inferred_columns"]) and dx.TYPE_NOTE in d["uncertainty"]
    found = [f for f in json.loads(one)["findings"] if f.get("rule", "").startswith("diagnostic")]
    assert not any(BANNED.search(f["message"] + f["uncertainty"]) for f in found)
    assert all(dx.describe(r) for r in d["results"])

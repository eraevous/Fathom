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
    assert k1["features"][0]["variance_share"] > dx.SCALE_SHARE and "summed feature variance" in dx.describe(k1)


def test_k1_needs_two_numeric_features_with_spread(tmp_path):
    rows = [[f"{i}", "a" if i % 2 else "b", "yes" if i % 2 else "no"] for i in range(40)]
    k1 = results(profile(write(tmp_path, ["x", "colour", "label"], rows), cfg()).document)["K1"]
    assert k1["status"] == "insufficient_data" and "colour" in k1["not_evaluated"]


def test_k2_exact_duplicates_sit_at_zero_distance(tmp_path):
    rows = [[f"{i % 50}", f"{(i % 50) * 3}", "yes" if i % 2 else "no"] for i in range(60)]
    k2 = results(profile(write(tmp_path, ["a", "b", "label"], rows), cfg()).document)["K2"]
    assert k2["status"] == "signal" and k2["rows_with_duplicate"] == 20 and k2["groups"] == 10
    assert k2["share_of_rows"] == round(20 / 60, 4) and "identical stored feature values" in dx.describe(k2)


def test_k3_concentrates_in_many_dimensions_on_a_fixed_sample(tmp_path):
    data = decoy(tmp_path, n=1100, dims=150, name="wide.csv")
    one = results(profile(data, cfg(sample_seed=7)).document)["K3"]
    assert one["status"] == "signal" and one["median_ratio"] < dx.CONTRAST_LIMIT
    assert one["sample_rows"] == dx.DISTANCE_SAMPLE and one["complete_rows"] == 1100 and one["seed"] == 7
    assert "times the nearest" in dx.describe(one) and one["ratios_evaluated"] == 1000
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


def test_k1_boundaries_constant_exact_half_missingness_and_overflow(tmp_path):
    """Kate on #98: constants are not features with spread; exactly 0.5 is not over it; failures are their own status."""
    rows = [["1" if i % 2 else "-1", "2" if i % 2 else "0", "7", "" if i % 3 == 0 else ("1" if i % 2 else "-1"),
             "yes" if i % 2 else "no"] for i in range(60)]
    data = write(tmp_path, ["a", "b", "k", "m", "label"], rows)
    k1 = results(profile(data, cfg()).document)["K1"]
    assert k1["constant"] == ["k"] and {s["feature"] for s in k1["shares"]} == {"a", "b", "m"}
    half = write(tmp_path, ["a", "b", "label"], [r[:2] + [r[4]] for r in rows], "half.csv")
    k1 = results(profile(half, cfg()).document)["K1"]
    assert [s["variance_share"] for s in k1["shares"]] == [0.5, 0.5] and k1["status"] == "no_signal"
    one = write(tmp_path, ["a", "k", "label"], [[r[0], r[2], r[4]] for r in rows], "one.csv")
    k1 = results(profile(one, cfg()).document)["K1"]
    assert k1["status"] == "insufficient_data" and k1["numeric_features_with_spread"] == 1 and k1["constant"] == ["k"]
    huge = write(tmp_path, ["a", "b", "label"], [["1e200" if i % 2 else "-1e200", str(i), "no"] for i in range(40)], "h.csv")
    assert results(profile(huge, cfg()).document)["K1"]["status"] == "failed"


def test_k2_missing_matches_missing_and_needs_two_rows(tmp_path):
    rows = [["", f"{i}" if i else "", "yes" if i % 2 else "no"] for i in range(40)]
    rows[1][1] = ""
    k2 = results(profile(write(tmp_path, ["a", "b", "label"], rows), cfg()).document)["K2"]
    assert k2["status"] == "signal" and k2["rows_with_duplicate"] == 2 and k2["groups"] == 1
    one = write(tmp_path, ["a", "b", "label"], [["1", "2", "no"]], "one.csv")
    assert results(profile(one, cfg()).document)["K2"]["status"] == "insufficient_data"


def test_k3_population_is_its_numeric_projection(tmp_path):
    """Kate on #98: rows distinct in K2 (a text feature differs) can coincide in K3's numeric projection."""
    rnd = random.Random(8)
    base = [[f"{rnd.gauss(0, 1):.5f}", f"{rnd.gauss(0, 1):.5f}"] for _ in range(40)]
    rows = [b + [f"note {i}", "yes" if i % 2 else "no"] for i, b in enumerate(base + base[:3])]
    r = results(profile(write(tmp_path, ["a", "b", "note", "label"], rows), cfg()).document)
    assert r["K2"]["status"] == "no_signal" and r["K3"]["rows_at_zero_distance"] == 6 and r["K3"]["ratios_evaluated"] == 37
    twice = [b + ["yes" if i % 2 else "no"] for i, b in enumerate(base + base)]
    k3 = results(profile(write(tmp_path, ["a", "b", "label"], twice, "t.csv"), cfg()).document)["K3"]
    assert k3["status"] == "insufficient_data" and k3["ratios_evaluated"] == 0 and k3["rows_at_zero_distance"] == 80
    flat = write(tmp_path, ["a", "b", "label"], [["1", "2", "no"]] * 40, "flat.csv")
    k3 = results(profile(flat, cfg()).document)["K3"]
    assert k3["status"] == "insufficient_data" and k3["non_constant_numeric_features"] == 0
    gaps = [b + ["yes" if i % 2 else "no"] for i, b in enumerate(base)] + [["", "1.0", "no"]] * 5
    k3 = results(profile(write(tmp_path, ["a", "b", "label"], gaps, "g.csv"), cfg()).document)["K3"]
    assert k3["complete_rows"] == 40 and k3["incomplete_rows"] == 5


def test_k3_threshold_is_strict(tmp_path, monkeypatch):
    """Kate round 2 on #98: test the unrounded statistic. A median exactly at the limit is not under it."""
    rnd = random.Random(9)
    columns = [{"name": n, "effective_type": "numeric"} for n in ("a", "b")]
    rows = [[f"{rnd.gauss(0, 1):.5f}", f"{rnd.gauss(0, 1):.5f}"] for _ in range(40)]
    index = {"a": 0, "b": 1}
    monkeypatch.setattr(dx.statistics, "median", lambda xs: dx.CONTRAST_LIMIT)
    assert dx.k3(rows, index, columns, ["a", "b"], 0)[0] == "no_signal"
    monkeypatch.setattr(dx.statistics, "median", lambda xs: dx.CONTRAST_LIMIT - 1e-12)
    assert dx.k3(rows, index, columns, ["a", "b"], 0)[0] == "signal"


def test_k4_names_text_and_date_features_and_numeric_identifiers(tmp_path):
    rows = [[f"{i * 0.5}", f"2026-01-{1 + i % 28:02d}", f"free text number {i} with words", f"{5000 + i}", "yes" if i % 2 else "no"]
            for i in range(60)]
    c = cfg()
    c["columns"] = {"id": {"role": "identifier"}}
    k4 = results(profile(write(tmp_path, ["x", "when", "note", "id", "label"], rows), c).document)["K4"]
    reasons = {h["feature"]: h["reason"] for h in k4["features"]}
    assert reasons["id"] == "identifier role" and "x" not in reasons
    assert reasons["when"].endswith("type") and reasons["note"].endswith("type")


def test_k1_stored_constants_found_before_centering(tmp_path):
    """Codex P2 and API Kate round 3 on #98: 0.1 on 41 rows has an fsum mean that rounds away from 0.1."""
    rows = [["0.1", "1", "yes" if i % 2 else "no"] for i in range(41)]
    k1 = results(profile(write(tmp_path, ["x", "y", "label"], rows), cfg()).document)["K1"]
    assert k1["status"] == "insufficient_data" and k1["constant"] == ["x", "y"] and k1["numeric_features_with_spread"] == 0


def test_k4_says_whether_each_type_is_inferred_or_declared(tmp_path):
    """API Kate round 3 on #98: K4's reasons rest on types; each names its basis."""
    rows = [[f"{i * 0.5}", ["red", "blue"][i % 2], f"{i % 3}", f"{1000 + i}", "yes" if i % 2 else "no"] for i in range(60)]
    c = cfg()
    c["columns"] = {"grade": {"type": "categorical"}, "order": {"role": "identifier"}}
    k4 = results(profile(write(tmp_path, ["x", "colour", "grade", "order", "label"], rows), c).document)["K4"]
    basis = {h["feature"]: (h["reason"], h["basis"]) for h in k4["features"]}
    assert basis == {"colour": ("categorical", "inferred"), "grade": ("categorical", "human-declared"),
                     "order": ("identifier role", "human-declared")}
    assert "colour (categorical, inferred)" in dx.describe(k4)

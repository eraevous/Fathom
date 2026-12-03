"""Spec 034 slice 2a (A2 conditional, A3 partial). FT-REL34-R3/R4/R5 (Kate, independent)."""
import csv
import json
import random
import re
from pathlib import Path

import pytest

from fathom.config import validate_config
from fathom.connectors import CSVConnector
from fathom.profiler import profile

BANNED = re.compile(r"\b(significant|significance|causes?|drives?|important)\b", re.I)


def write(tmp_path, header, rows, name="t.csv"):
    path = tmp_path / name
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return CSVConnector(path).load()


def confounded(tmp_path, n=400, seed=11):
    """X and Y both follow Z (four levels, and its numeric code); no direct X-Y link."""
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        level = i % 4
        z = level * 2.0
        rows.append([f"{z + rnd.gauss(0, 1):.5f}", f"{z + rnd.gauss(0, 1):.5f}", f"{z:.1f}", f"L{level}"])
    return write(tmp_path, ["x", "y", "zcode", "zlevel"], rows)


CFG = {"target": "y", "columns": {"zlevel": {"type": "categorical"}},
       "relationships": {"condition_on": ["zlevel"], "controls": ["zcode"]}}


def test_r4_confounded_marginal_vs_within_level_and_partial(tmp_path):
    doc = profile(confounded(tmp_path), CFG).document
    rel = doc["relationships"]
    cond = next(c for c in rel["conditional"] if c["left"] == "x")
    assert cond["status"] == "computed" and cond["marginal"]["pearson_r"] > 0.7
    assert len(cond["levels"]) == 4 and all(abs(lv["measures"]["pearson_r"]) < 0.2 for lv in cond["levels"])
    part = next(p for p in rel["partial"] if p["left"] == "x")
    assert part["status"] == "computed" and part["marginal_pearson_r"] > 0.7 and abs(part["partial_r"]) < 0.15
    assert cond["declared_as"] == "relationships.condition_on" and part["declared_as"] == "relationships.controls"
    assert "estimand" in cond and "estimand" in part
    assert rel["selection_route"].startswith("target pairs already selected by pair_budget")
    messages = [f["message"] for f in doc["findings"] if f.get("rule") in {"conditional_association", "partial_correlation"}]
    assert any("within levels of zlevel" in m for m in messages)
    assert any("with zcode held linear" in m for m in messages)


def test_r3_counts_reconcile_with_planted_missingness(tmp_path):
    rnd = random.Random(5)
    rows = []
    for i in range(200):
        x, y, z = rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)
        rows.append(["" if i % 10 == 0 else f"{x:.4f}", f"{y:.4f}", "" if i % 7 == 0 else f"{z:.4f}",
                     "" if i % 13 == 0 else ("a" if i % 2 else "b")])
    data = write(tmp_path, ["x", "y", "z", "g"], rows)
    doc = profile(data, {"target": "y", "relationships": {"condition_on": ["g"], "controls": ["z"]}}).document
    rel = doc["relationships"]
    cond = next(c for c in rel["conditional"] if c["left"] == "x")
    assert cond["n"] + cond["excluded_rows"] == 200
    assert sum(lv["n"] for lv in cond["levels"]) + cond["condition_missing"] == cond["n"]
    part = next(p for p in rel["partial"] if p["left"] == "x")
    assert part["n"] + part["excluded_rows"] == 200
    assert part["n"] == sum(1 for i in range(200) if i % 10 and i % 7)


def test_small_levels_are_reported_not_measured(tmp_path):
    rnd = random.Random(2)
    rows = [[f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}", "big" if i < 80 else "small"] for i in range(100)]
    doc = profile(write(tmp_path, ["x", "y", "g"], rows), {"target": "y", "relationships": {"condition_on": ["g"]}}).document
    cond = next(c for c in doc["relationships"]["conditional"] if c["left"] == "x")
    small = next(lv for lv in cond["levels"] if lv["level"] == "small")
    assert small["n"] == 20 and small["measures"] is None and "reported, not measured" in small["reason"]
    assert next(lv for lv in cond["levels"] if lv["level"] == "big")["measures"]


def test_level_bounds_and_collinear_controls_are_named_skips(tmp_path):
    rnd = random.Random(4)
    rows = []
    for i in range(120):
        z = rnd.gauss(0, 1)
        rows.append([f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}", f"{z:.4f}", f"{2 * z + 1:.4f}", f"g{i % 12}"])
    data = write(tmp_path, ["x", "y", "z", "z2", "many"], rows)
    doc = profile(data, {"target": "y", "relationships": {"condition_on": ["many"], "controls": ["z", "z2"]}}).document
    rel = doc["relationships"]
    cond = next(c for c in rel["conditional"] if c["left"] == "x")
    assert cond["status"] == "skipped" and "12 levels" in cond["reason"]
    part = next(p for p in rel["partial"] if p["left"] == "x")
    assert part["status"] == "skipped" and "collinear" in part["reason"]


def test_validation_happens_before_data_is_read():
    cols = ["x", "y", "z", "a", "b", "c", "d", "e"]
    with pytest.raises(ValueError, match="needs a declared target"):
        validate_config({"relationships": {"controls": ["z"]}}, cols)
    with pytest.raises(ValueError, match="cannot include the target"):
        validate_config({"target": "y", "relationships": {"condition_on": ["y"]}}, cols)
    with pytest.raises(ValueError, match="1 to 5"):
        validate_config({"target": "y", "relationships": {"controls": ["x", "z", "a", "b", "c", "d"]}}, cols)
    with pytest.raises(ValueError, match="unknown column"):
        validate_config({"target": "y", "relationships": {"condition_on": ["nope"]}}, cols)
    with pytest.raises(ValueError, match="at least one"):
        validate_config({"relationships": {}}, cols)
    cfg = validate_config({"target": "y", "relationships": {"controls": ["z"]}}, cols)
    assert cfg["relationships"] == {"controls": ["z"]}


def test_undeclared_has_no_new_keys_and_runs_are_byte_identical(tmp_path):
    data = confounded(tmp_path)
    plain = profile(data, {"target": "y"}).document
    assert "relationships" not in plain
    sets_only = profile(data, {"target": "y", "relationships": {"sets": [{"name": "s", "columns": ["x", "y"]}]}}).document
    assert not {"conditional", "partial"} & set(sets_only["relationships"])
    one = json.dumps(profile(data, CFG).document, sort_keys=True)
    two = json.dumps(profile(confounded(tmp_path), CFG).document, sort_keys=True)
    assert one == two


def test_r5_no_banned_wording(tmp_path):
    strings = re.findall(r'"([^"\n]*)"', Path("src/fathom/adjusted.py").read_text())
    assert not [s for s in strings if BANNED.search(s)]
    doc = profile(confounded(tmp_path), CFG).document
    found = [f for f in doc["findings"] if f.get("rule") in {"conditional_association", "partial_correlation"}]
    assert found and all(f["kind"] == "observation" for f in found)
    assert not any(BANNED.search(f["message"] + f["uncertainty"]) for f in found)
    assert not any("confound" in f["message"].lower() or "effect of" in f["message"].lower() for f in found)


def test_partial_is_unchanged_by_a_large_exact_offset(tmp_path):
    """Codex on #80: rounding the mean at a 1e16 offset must not flip the partial r."""
    x, y, z = [0, 2, 0, 0, 2, 2, 2, 0], [2, 0, 0, 2, 2, 0, 0, 2], [7, 6, 6, 4, 6, 3, 0, 0]
    results = []
    for offset in (0, 10**16):
        # Repeated 4 times to clear A3's 30-case floor (FR04 item 4); repeating every row leaves the partial r unchanged.
        rows = [[str(a + offset), str(b + offset), str(c)] for a, b, c in zip(x, y, z)] * 4
        doc = profile(write(tmp_path, ["x", "y", "z"], rows, f"o{offset}.csv"),
                      {"target": "y", "relationships": {"controls": ["z"]}}).document
        results.append(next(p for p in doc["relationships"]["partial"] if p["left"] == "x")["partial_r"])
    assert results[0] == pytest.approx(-0.4953271028, abs=1e-9)
    assert results[1] == pytest.approx(results[0], abs=1e-9)


def test_inferred_types_are_labelled_on_results_and_findings(tmp_path):
    data = confounded(tmp_path)
    doc = profile(data, CFG).document
    cond = next(c for c in doc["relationships"]["conditional"] if c["left"] == "x")
    assert cond["semantics"] == "inferred" and cond["inferred_columns"] == ["x", "y"]
    msgs = [f["message"] for f in doc["findings"] if f.get("rule") in {"conditional_association", "partial_correlation"}]
    assert msgs and all("inferred, not declared" in m for m in msgs)
    declared = {n: {"type": t} for n, t in (("x", "numeric"), ("y", "numeric"), ("zcode", "numeric"), ("zlevel", "categorical"))}
    doc = profile(confounded(tmp_path), {**CFG, "columns": declared}).document
    part = next(p for p in doc["relationships"]["partial"] if p["left"] == "x")
    assert part["semantics"] == "human-declared" and part["inferred_columns"] == []


def test_a3_minimum_is_ten_cases_per_coefficient_with_a_floor_of_30(tmp_path):
    """HO-FTH-20261202-FR04 item 4 (proposal): stricter than controls + 3. Violating fixture and clean decoy."""
    from fathom.adjusted import partial_minimum
    from fathom.adjusted import MAX_CONTROLS
    assert [partial_minimum(["c"] * k) for k in range(1, MAX_CONTROLS + 1)] == [30, 30, 40, 50, 60]
    assert all(partial_minimum(["c"] * k) > k + 3 for k in range(1, MAX_CONTROLS + 1))  # stricter than #80's rule
    rnd = random.Random(8)

    def run(n, controls):
        rows = [[f"{rnd.gauss(0, 1):.4f}" for _ in range(2 + len(controls))] for _ in range(n)]
        doc = profile(write(tmp_path, ["x", "y", *controls], rows, name=f"m{n}_{'-'.join(controls)}.csv"),
                      {"target": "y", "pair_budget": 10, "relationships": {"controls": controls}}).document
        return doc["relationships"]

    rel = run(20, ["c1"])  # the old rule (controls + 3 = 4) would have computed this
    part = next(p for p in rel["partial"] if p["left"] == "x")
    assert part["status"] == "skipped" and part["reason"] == "fewer than 30 complete cases"
    assert rel["bounds"]["min_partial_cases"] == 30
    rel = run(39, ["c1", "c2", "c3"])
    assert next(p for p in rel["partial"] if p["left"] == "x")["reason"] == "fewer than 40 complete cases"
    rel = run(40, ["c1", "c2", "c3"])  # decoy: exactly at the floor computes
    assert next(p for p in rel["partial"] if p["left"] == "x")["status"] == "computed"
    for k in range(1, MAX_CONTROLS + 1):  # Codex on #87: every supported control count, below, at and displayed
        controls = [f"k{i}" for i in range(k)]
        need = partial_minimum(controls)
        below, at = run(need - 1, controls), run(need, controls)
        assert next(p for p in below["partial"] if p["left"] == "x")["reason"] == f"fewer than {need} complete cases", k
        assert next(p for p in at["partial"] if p["left"] == "x")["status"] == "computed", k
        assert below["bounds"]["min_partial_cases"] == at["bounds"]["min_partial_cases"] == need, k
    # API Kate on #87: the floor counts complete cases, not rows. 35 rows with 6 missing x leave 29: skipped;
    # 36 rows with the same 6 missing leave 30: computed.
    for total, status in ((35, "skipped"), (36, "computed")):
        rows = [["" if i < 6 else f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}"]
                for i in range(total)]
        doc = profile(write(tmp_path, ["x", "y", "c1"], rows, name=f"gap{total}.csv"),
                      {"target": "y", "relationships": {"controls": ["c1"]}}).document
        part = next(p for p in doc["relationships"]["partial"] if p["left"] == "x")
        assert part["status"] == status and part["n"] == total - 6 and part["excluded_rows"] == 6, total

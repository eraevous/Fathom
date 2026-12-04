"""FR04 item 2 (Zach 2026-12-02: "make sure that ordinal categorical variables are correctly ordered"):
a column with a declared level order (``columns.<c>.order``) shows its levels in that order wherever
levels are ordered by label. Fathom infers no order; without a declaration nothing changes."""
import csv
import random

import pytest

from fathom.config import validate_config
from fathom.connectors import CSVConnector
from fathom.ordering import level_key
from fathom.profiler import profile

ORDER = ["low", "medium", "high"]


def write(tmp_path, header, rows, name="t.csv"):
    path = tmp_path / name
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return CSVConnector(path).load()


def test_level_key_declared_order_first_then_undeclared_levels_in_usual_order():
    key = level_key(False, ORDER)
    assert sorted(["high", "x_10", "low", "x_9", "medium"], key=key) == ["low", "medium", "high", "x_9", "x_10"]
    # A declared order also wins over an identifier role; undeclared levels then keep plain text order.
    assert sorted(["high", "x_10", "low", "x_9"], key=level_key(True, ORDER)) == ["low", "high", "x_10", "x_9"]
    assert level_key(False, None)("a") == level_key(False)("a")  # no declaration: item 3's key, unchanged


@pytest.mark.parametrize("bad", [["low"], [], "low,high", ["low", ""], ["low", 3], ["low", "low"]])
def test_order_must_list_two_or_more_distinct_nonempty_levels(bad):
    with pytest.raises(ValueError, match="order"):
        validate_config({"columns": {"grade": {"order": bad}}}, ["grade"])


def _grades(tmp_path, cfg):
    # high 5, low 3, medium 3, unrated 3 (not declared), rare 1: count stays first, ties follow the declared order.
    rows = [[g, g] for g, n in [("high", 5), ("low", 3), ("medium", 3), ("unrated", 3), ("rare", 1)] for _ in range(n)]
    return {c["name"]: c for c in profile(write(tmp_path, ["grade", "plain"], rows), cfg).document["columns"]}


def test_declared_order_breaks_count_ties_and_is_recorded_as_human(tmp_path):
    cols = _grades(tmp_path, {"columns": {"grade": {"order": ORDER}}})
    grade, plain = cols["grade"], cols["plain"]
    expected = ["high", "low", "medium", "unrated", "rare"]  # high leads on count; low, medium (declared) before unrated
    stats = grade["univariate"]["statistics"]
    assert [f["value"] for f in grade["frequencies"]] == expected
    assert [x["value"] for x in stats["most_common"]] == expected
    assert [x["value"] for x in stats["least_common"]] == ["rare", "low", "medium", "unrated", "high"]
    bar = next(ch for ch in grade["univariate"]["charts"] if ch["kind"] == "bar")
    assert [x["label"] for x in bar["data"]] == expected
    assert grade["order"] == {"value": ORDER, "generator": "human"}
    # The same labels with no declaration keep item 3's natural tie order (here alphabetical, which happens to
    # match; the next test is the decoy where it doesn't), and carry no order field.
    assert [f["value"] for f in plain["frequencies"]] == ["high", "low", "medium", "unrated", "rare"]
    assert [x["value"] for x in plain["univariate"]["statistics"]["least_common"]] == ["rare", "low", "medium", "unrated", "high"]
    assert "order" not in plain


def test_declared_order_reverses_alphabetical_ties(tmp_path):
    # Decoy against a coincidence: with this declaration the declared order is the reverse of alphabetical.
    rows = [[g] for g in ["a_low", "b_mid", "c_high"] for _ in range(3)]
    doc = profile(write(tmp_path, ["level"], rows), {"columns": {"level": {"order": ["c_high", "b_mid", "a_low"]}}}).document
    col = doc["columns"][0]
    assert [f["value"] for f in col["frequencies"]] == ["c_high", "b_mid", "a_low"]
    assert [x["value"] for x in col["univariate"]["statistics"]["rare_levels"]] == []
    undeclared = profile(write(tmp_path, ["level"], rows, "u.csv")).document["columns"][0]
    assert [f["value"] for f in undeclared["frequencies"]] == ["a_low", "b_mid", "c_high"]


def test_rare_levels_follow_declared_order(tmp_path):
    rows = [["common"]] * 20 + [["z_first"], ["a_second"], ["m_third"]]
    col = profile(write(tmp_path, ["level"], rows), {"columns": {"level": {"order": ["z_first", "a_second", "m_third", "common"]}}}).document["columns"][0]
    assert [x["value"] for x in col["univariate"]["statistics"]["rare_levels"]] == ["z_first", "a_second", "m_third"]


def test_conditioning_levels_follow_declared_order(tmp_path):
    rnd = random.Random(7)
    rows = [[f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}", ORDER[i % 3]] for i in range(120)]
    data = write(tmp_path, ["x", "y", "g"], rows)
    base = {"target": "y", "relationships": {"condition_on": ["g"]}}
    declared = profile(data, {**base, "columns": {"g": {"order": ORDER}}}).document
    cond = next(c for c in declared["relationships"]["conditional"] if c["left"] == "x")
    assert [lv["level"] for lv in cond["levels"]] == ORDER
    plain = profile(data, base).document
    cond = next(c for c in plain["relationships"]["conditional"] if c["left"] == "x")
    assert [lv["level"] for lv in cond["levels"]] == ["high", "low", "medium"]


def _diag(tmp_path, cfg):
    # Classes low, medium, high tie at 40 rows; severe (2, train only) and trace (2, test only) are under the minimum.
    rows = [[f"{i % 7}", ORDER[i % 3], "test" if i % 4 == 0 else "train"] for i in range(120)]
    rows += [["0", "severe", "train"]] * 2 + [["0", "trace", "test"]] * 2
    cfg = {"target": "grade", "diagnostics": {"task": "classification",
                                              "split": {"column": "fold", "train": ["train"], "evaluation": ["test"]}}, **cfg}
    doc = profile(write(tmp_path, ["x", "grade", "fold"], rows), cfg).document
    return {r["id"]: r for r in doc["diagnostics"]["results"]}


def test_t1_t2_class_lists_follow_declared_order(tmp_path):
    r = _diag(tmp_path, {"columns": {"grade": {"order": ["trace", "low", "medium", "high", "severe"]}}})
    assert [c["class"] for c in r["T1"]["classes"]] == ["low", "medium", "high", "trace", "severe"]
    assert r["T1"]["under_minimum"] == ["trace", "severe"]
    assert [c["class"] for c in r["T2"]["train"]["classes"]][:3] == ["low", "medium", "high"]
    plain = _diag(tmp_path, {})
    assert [c["class"] for c in plain["T1"]["classes"]] == ["high", "low", "medium", "severe", "trace"]
    assert plain["T1"]["under_minimum"] == ["severe", "trace"]

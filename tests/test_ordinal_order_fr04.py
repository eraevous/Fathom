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


@pytest.mark.parametrize("bad", [["low"], [], "low,high", ["low", ""], ["low", "   "], ["low", 3], ["low", "low"]])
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


def test_declared_order_reverses_alphabetical_ties_in_every_label_ordered_output(tmp_path):
    # Decoy against a coincidence: the declared order is the reverse of alphabetical (and of natural) order,
    # so each assertion fails if the declaration doesn't reach that output.
    rows = [[g] for g in ["a_low", "b_mid", "c_high"] for _ in range(3)] + [["d_odd"]]
    declared = ["c_high", "b_mid", "a_low"]
    doc = profile(write(tmp_path, ["level"], rows), {"columns": {"level": {"order": declared}}}).document
    col = doc["columns"][0]
    stats = col["univariate"]["statistics"]
    bar = next(ch for ch in col["univariate"]["charts"] if ch["kind"] == "bar")
    assert [f["value"] for f in col["frequencies"]] == declared + ["d_odd"]
    assert [x["value"] for x in stats["most_common"]] == declared + ["d_odd"]
    assert [x["value"] for x in stats["least_common"]] == ["d_odd"] + declared
    assert [x["label"] for x in bar["data"]] == declared + ["d_odd"]
    undeclared = profile(write(tmp_path, ["level"], rows, "u.csv")).document["columns"][0]
    alphabetical = ["a_low", "b_mid", "c_high"]
    assert [f["value"] for f in undeclared["frequencies"]] == alphabetical + ["d_odd"]
    assert [x["value"] for x in undeclared["univariate"]["statistics"]["most_common"]] == alphabetical + ["d_odd"]
    assert [x["value"] for x in undeclared["univariate"]["statistics"]["least_common"]] == ["d_odd"] + alphabetical
    plain_bar = next(ch for ch in undeclared["univariate"]["charts"] if ch["kind"] == "bar")
    assert [x["label"] for x in plain_bar["data"]] == alphabetical + ["d_odd"]
    assert "order" not in undeclared


def test_labels_match_the_declaration_exactly(tmp_path):
    # Matching is on the raw label, case-sensitive: "High" is not the declared "high", so it goes after the declared levels.
    rows = [[g] for g in ["high", "High", "low"] for _ in range(3)]
    col = profile(write(tmp_path, ["level"], rows), {"columns": {"level": {"order": ["high", "low"]}}}).document["columns"][0]
    assert [f["value"] for f in col["frequencies"]] == ["high", "low", "High"]


def test_declared_order_survives_the_configurator(tmp_path):
    from test_configure import page_for, roundtrip, unseen_csv
    from fathom.configure import schema_from_page
    csv_path = unseen_csv(tmp_path / "unseen.csv")
    existing = tmp_path / "existing.yaml"
    existing.write_text("columns:\n  zone: {order: [C, A, B]}\n", encoding="utf-8")
    _, page = page_for(tmp_path, csv_path, "--config", existing)
    schema = schema_from_page(page)
    cfg = roundtrip(tmp_path, schema, schema["initial"], [c["name"] for c in schema["columns"]])
    assert cfg["columns"]["zone"] == {"order": ["C", "A", "B"]}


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
    declared = ["trace", "low", "medium", "high", "severe"]  # contrary to alphabetical and natural order
    r = _diag(tmp_path, {"columns": {"grade": {"order": declared}}})
    assert [c["class"] for c in r["T1"]["classes"]] == ["low", "medium", "high", "trace", "severe"]
    assert r["T1"]["under_minimum"] == ["trace", "severe"]
    assert [c["class"] for c in r["T2"]["train"]["classes"]] == ["low", "medium", "high", "severe"]
    assert [c["class"] for c in r["T2"]["evaluation"]["classes"]] == ["low", "medium", "high", "trace"]
    # The evaluation side is small, so every class there is under the minimum: still listed in the declared order.
    assert r["T2"]["train"]["under_minimum"] == ["severe"] and r["T2"]["evaluation"]["under_minimum"] == ["trace", "low", "medium", "high"]
    assert r["T2"]["missing_from_evaluation"] == ["severe"] and r["T2"]["missing_from_train"] == ["trace"]
    plain = _diag(tmp_path, {})
    assert [c["class"] for c in plain["T1"]["classes"]] == ["high", "low", "medium", "severe", "trace"]
    assert plain["T1"]["under_minimum"] == ["severe", "trace"]
    assert [c["class"] for c in plain["T2"]["train"]["classes"]] == ["high", "low", "medium", "severe"]
    assert [c["class"] for c in plain["T2"]["evaluation"]["classes"]] == ["high", "low", "medium", "trace"]


def test_t2_lists_with_several_classes_follow_declared_order(tmp_path):
    # Several under-minimum and one-side-only classes, so a wrong order in those lists is detectable.
    rows = [[f"{i % 7}", ("mid", "top")[i % 2], "test" if i % 5 == 0 else "train"] for i in range(120)]
    rows += [["0", c, "train"] for c in ("a_tr", "z_tr")] + [["0", c, "test"] for c in ("b_ev", "y_ev")]
    cfg = {"target": "grade", "columns": {"grade": {"order": ["z_tr", "y_ev", "top", "mid", "b_ev", "a_tr"]}},
           "diagnostics": {"task": "classification", "split": {"column": "fold", "train": ["train"], "evaluation": ["test"]}}}
    t2 = {x["id"]: x for x in profile(write(tmp_path, ["x", "grade", "fold"], rows), cfg).document["diagnostics"]["results"]}["T2"]
    assert t2["missing_from_evaluation"] == ["z_tr", "a_tr"] and t2["missing_from_train"] == ["y_ev", "b_ev"]
    assert t2["train"]["under_minimum"] == ["z_tr", "a_tr"] and t2["evaluation"]["under_minimum"] == ["y_ev", "top", "mid", "b_ev"]
    # The same data with no declaration: item 3's natural order, unchanged.
    del cfg["columns"]
    plain = {x["id"]: x for x in profile(write(tmp_path, ["x", "grade", "fold"], rows, "p.csv"), cfg).document["diagnostics"]["results"]}["T2"]
    assert plain["missing_from_evaluation"] == ["a_tr", "z_tr"] and plain["missing_from_train"] == ["b_ev", "y_ev"]
    assert plain["train"]["under_minimum"] == ["a_tr", "z_tr"] and plain["evaluation"]["under_minimum"] == ["b_ev", "mid", "top", "y_ev"]


def test_target_summaries_and_charts_follow_declared_order(tmp_path):
    """Codex on #95 (87e7958): target-analysis group lists, rate levels and charts ignored the declaration.
    The declared order is contrary to both alphabetical and natural order; 'none' is undeclared."""
    levels = ["low", "medium", "high", "none"]
    rows = [[levels[i % 4], str(i % 5 + 3 * (i % 4)), ["b_2", "b_10", "b_1"][i % 3]] for i in range(96)]
    data = write(tmp_path, ["grade", "y", "lab"], rows)
    cols = {"grade": {"order": ORDER}, "lab": {"order": ["b_10", "b_2", "b_1"]}}
    expected = ORDER + ["none"]

    numeric = profile(data, {"target": "y", "columns": cols}).document["target_analysis"]
    summary = next(s for s in numeric["groups"] if s["group_column"] == "grade")
    assert [g["value"] for g in summary["groups"]] == expected
    box = next(c for c in numeric["charts"] if c["kind"] == "group_box" and c["data"][0]["label"] in levels)
    assert [g["label"] for g in box["data"]] == expected

    categorical = profile(data, {"target": "lab", "columns": cols}).document["target_analysis"]
    by_lab = next(s for s in categorical["groups"] if s["group_column"] == "lab" and s["value_column"] == "grade")
    assert [g["value"] for g in by_lab["groups"]] == ["b_10", "b_2", "b_1"]
    assert [r["value"] for r in by_lab["groups"][0]["statistics"]["rates"]] == expected
    chart = next(c for c in categorical["charts"] if c["kind"] == "rates" and c["data"][0]["label"] in levels)
    assert [g["label"] for g in chart["data"]] == expected
    assert chart["levels"] == ["b_10", "b_2", "b_1"]

    # Decoy: without declarations, the same outputs keep their prior order (alphabetical / natural).
    plain = profile(data, {"target": "y"}).document["target_analysis"]
    summary = next(s for s in plain["groups"] if s["group_column"] == "grade")
    assert [g["value"] for g in summary["groups"]] == ["high", "low", "medium", "none"]
    plain = profile(data, {"target": "lab"}).document["target_analysis"]
    chart = next(c for c in plain["charts"] if c["kind"] == "rates" and c["data"][0]["label"] in levels)
    assert chart["levels"] == ["b_1", "b_2", "b_10"]


def test_declared_order_in_pair_groups_binned_rates_chart_and_several_undeclared(tmp_path):
    """API Kate (8ba36c1d60bb): grouped-numeric pair groups and the numeric-predictor rates chart follow
    a declared order; several undeclared values, met in contrary order, follow it deterministically."""
    levels = ["zz_2", "high", "zz_10", "low", "aa", "medium"]  # input order contrary to the fallback
    rows = [[levels[i % 6], str(i % 7 + 2 * (i % 6)), ["b_2", "b_10", "b_1"][i % 3]] for i in range(144)]
    data = write(tmp_path, ["grade", "y", "lab"], rows)
    cols = {"grade": {"order": ORDER}, "lab": {"order": ["b_10", "b_2", "b_1"]}}
    expected = ORDER + ["aa", "zz_2", "zz_10"]  # undeclared after, in natural order

    doc = profile(data, {"target": "y", "columns": cols}).document
    found = []

    def walk(x):
        if isinstance(x, dict):
            st = x.get("statistics")
            if x.get("method") == "grouped_numeric" and isinstance(st, dict) and st.get("group_column") == "grade":
                found.append(st)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(doc)
    assert found and all([g["value"] for g in st["groups"]] == expected for st in found)
    summary = next(s for s in doc["target_analysis"]["groups"] if s["group_column"] == "grade")
    assert [g["value"] for g in summary["groups"]] == expected

    ta = profile(data, {"target": "lab", "columns": cols}).document["target_analysis"]
    binned = next(c for c in ta["charts"] if c["kind"] == "rates" and " to " in c["data"][0]["label"])
    assert binned["levels"] == ["b_10", "b_2", "b_1"]
    assert all(list(g["rates"]) == ["b_10", "b_2", "b_1"] for g in binned["data"])

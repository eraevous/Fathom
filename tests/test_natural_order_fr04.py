"""FR04 item 3 (Zach 2026-12-02: "test_102 should not come before test_21"): a number inside a level
sorts as one whole value wherever levels are ordered for the reader, unless the column is identifier-like."""
import csv
import random

from fathom.connectors import CSVConnector
from fathom.ordering import natural_key
from fathom.profiler import profile


def write(tmp_path, header, rows, name="t.csv"):
    path = tmp_path / name
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return CSVConnector(path).load()


def test_natural_key_reads_digit_runs_as_whole_numbers():
    assert sorted(["test_102", "test_21", "test_3"], key=natural_key) == ["test_3", "test_21", "test_102"]
    assert sorted(["x1y20", "x1y3", "x2"], key=natural_key) == ["x1y3", "x1y20", "x2"]
    # Equal numbers in different spellings stay distinct and keep a fixed order (raw text breaks the tie).
    assert sorted(["a021", "a21"], key=natural_key) == ["a021", "a21"]
    assert sorted(["b", "10", "9", "a"], key=natural_key) == ["9", "10", "a", "b"]


def test_level_ties_use_natural_order_but_identifier_columns_keep_text_order(tmp_path):
    levels = ["test_102", "test_21", "test_3"]
    rows = [[lv, lv] for lv in levels for _ in range(4)]  # every level ties on count
    doc = profile(write(tmp_path, ["batch", "batch_id"], rows)).document
    batch, batch_id = doc["columns"]
    natural, text = ["test_3", "test_21", "test_102"], ["test_102", "test_21", "test_3"]
    assert [f["value"] for f in batch["frequencies"]] == natural
    assert [x["value"] for x in batch["univariate"]["statistics"]["most_common"]] == natural
    assert [x["value"] for x in batch["univariate"]["statistics"]["least_common"]] == natural
    # batch_id is read as identifier-like from its name: its labels are codes, kept in plain text order.
    assert batch_id["univariate"]["role"] == "identifier"
    assert [f["value"] for f in batch_id["frequencies"]] == text
    assert [x["value"] for x in batch_id["univariate"]["statistics"]["most_common"]] == text


def test_conditioning_levels_are_listed_in_natural_order(tmp_path):
    rnd = random.Random(7)
    rows = [[f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}", f"site_{(2, 10, 1)[i % 3]}"] for i in range(120)]
    doc = profile(write(tmp_path, ["x", "y", "g"], rows), {"target": "y", "relationships": {"condition_on": ["g"]}}).document
    cond = next(c for c in doc["relationships"]["conditional"] if c["left"] == "x")
    assert [lv["level"] for lv in cond["levels"]] == ["site_1", "site_2", "site_10"]


def _mixed_counts(tmp_path):
    """One level of 5 rows, three tied at 3, three rare at 1; four columns hold the same labels under different roles."""
    rows = []
    for lv, n in [("test_102", 3), ("test_21", 3), ("test_3", 3), ("test_7", 5), ("r_20", 1), ("r_3", 1), ("r_100", 1)]:
        rows += [[lv] * 4] * n
    cfg = {"columns": {"b_decl": {"role": "identifier"}}, "schema": {"key": ["b_key"]}}
    return {c["name"]: c for c in profile(write(tmp_path, ["batch", "b_decl", "b_key", "batch_id"], rows), cfg).document["columns"]}


def test_count_stays_primary_and_every_text_output_uses_natural_ties(tmp_path):
    batch = _mixed_counts(tmp_path)["batch"]
    stats = batch["univariate"]["statistics"]
    order = ["test_7", "test_3", "test_21", "test_102", "r_3", "r_20", "r_100"]  # test_7 leads on count despite its label
    assert [f["value"] for f in batch["frequencies"]] == order
    assert [x["value"] for x in stats["most_common"]] == order
    assert [x["value"] for x in stats["least_common"]] == ["r_3", "r_20", "r_100", "test_3", "test_21", "test_102", "test_7"]
    assert [x["value"] for x in stats["rare_levels"]] == ["r_3", "r_20", "r_100"]
    bar = next(ch for ch in batch["univariate"]["charts"] if ch["kind"] == "bar")
    assert [x["label"] for x in bar["data"]] == order  # the chart follows most_common


def test_declared_schema_key_and_name_identifiers_all_keep_text_order(tmp_path):
    cols = _mixed_counts(tmp_path)
    text = ["test_7", "test_102", "test_21", "test_3", "r_100", "r_20", "r_3"]
    for name, basis in [("b_decl", "human"), ("b_key", "human (schema key)"), ("batch_id", "inferred from column name")]:
        col = cols[name]
        stats = col["univariate"]["statistics"]
        assert (col["univariate"]["role"], col["univariate"]["role_basis"]) == ("identifier", basis)
        assert [f["value"] for f in col["frequencies"]] == text, name
        assert [x["value"] for x in stats["most_common"]] == text, name
        assert [x["value"] for x in stats["least_common"]] == ["r_100", "r_20", "r_3", "test_102", "test_21", "test_3", "test_7"], name
        assert [x["value"] for x in stats["rare_levels"]] == ["r_100", "r_20", "r_3"], name


def test_identifier_conditioning_column_keeps_text_order(tmp_path):
    rnd = random.Random(7)
    rows = [[f"{rnd.gauss(0, 1):.4f}", f"{rnd.gauss(0, 1):.4f}", f"site_{(2, 10, 1)[i % 3]}"] for i in range(120)]
    doc = profile(write(tmp_path, ["x", "y", "site_code"], rows),
                  {"target": "y", "relationships": {"condition_on": ["site_code"]}}).document
    assert next(c for c in doc["columns"] if c["name"] == "site_code")["univariate"]["role"] == "identifier"
    cond = next(c for c in doc["relationships"]["conditional"] if c["left"] == "x")
    assert [lv["level"] for lv in cond["levels"]] == ["site_1", "site_10", "site_2"]


def _diag(doc):
    return {r["id"]: r for r in doc["diagnostics"]["results"]}


def _classes(tmp_path, target):
    """Classes c_2, c_10, c_1 tie at 40 rows; c_30 and c_4 have 2 each (under the minimum). Fold: c_30 only in train, c_4 only in test."""
    rows = []
    for i in range(120):
        rows.append([f"{i % 7}", ("c_2", "c_10", "c_1")[i % 3], "test" if i % 4 == 0 else "train"])
    rows += [["0", "c_30", "train"]] * 2 + [["0", "c_4", "test"]] * 2
    rows = [[x, lab, fold] for x, lab, fold in rows]
    cfg = {"target": target, "diagnostics": {"task": "classification",
                                             "split": {"column": "fold", "train": ["train"], "evaluation": ["test"]}}}
    return _diag(profile(write(tmp_path, ["x", target, "fold"], rows, target + ".csv"), cfg).document)


def test_t1_t2_class_lists_natural_for_labels_text_for_identifier_targets(tmp_path):
    r = _classes(tmp_path, "label")
    assert [c["class"] for c in r["T1"]["classes"]] == ["c_1", "c_2", "c_10", "c_4", "c_30"]
    assert r["T1"]["under_minimum"] == ["c_4", "c_30"]
    assert [c["class"] for c in r["T2"]["train"]["classes"]][:3] == ["c_1", "c_2", "c_10"]
    assert r["T2"]["missing_from_evaluation"] == ["c_30"] and r["T2"]["missing_from_train"] == ["c_4"]
    ident = _classes(tmp_path, "label_code")  # read as identifier-like from its name
    assert [c["class"] for c in ident["T1"]["classes"]] == ["c_1", "c_10", "c_2", "c_30", "c_4"]
    assert ident["T1"]["under_minimum"] == ["c_30", "c_4"]
    assert [c["class"] for c in ident["T2"]["train"]["classes"]][:3] == ["c_1", "c_10", "c_2"]


def _target_fixture(tmp_path, names=("batch", "y", "lab")):
    rows = [[g, str(i % 5 + (10 if g == "test_102" else 0)), lab]
            for i, (g, lab) in enumerate([("test_3", "k_2"), ("test_21", "k_10"), ("test_102", "k_1")] * 8)]
    return write(tmp_path, list(names), rows)


def _pairs(doc):
    found = []
    def walk(x):
        if isinstance(x, dict):
            if x.get("method") == "grouped_numeric" and isinstance(x.get("statistics"), dict) and "group_column" in x["statistics"]:
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(doc)
    return found


def test_target_analysis_groups_levels_and_charts_use_natural_order(tmp_path):
    """Codex on #94 (9fa422c): target summaries and charts still sorted levels as plain text."""
    data = _target_fixture(tmp_path)
    numeric = profile(data, {"target": "y"}).document
    ta = numeric["target_analysis"]
    batch = next(s for s in ta["groups"] if s["group_column"] == "batch")
    assert [g["value"] for g in batch["groups"]] == ["test_3", "test_21", "test_102"]
    box = next(c for c in ta["charts"] if c["kind"] == "group_box" and c["data"][0]["label"].startswith("test_"))
    assert [g["label"] for g in box["data"]] == ["test_3", "test_21", "test_102"]
    stats = [p["statistics"] for p in _pairs(numeric) if p["statistics"]["group_column"] == "batch"]
    assert stats and all([g["value"] for g in s["groups"]] == ["test_3", "test_21", "test_102"] for s in stats)

    categorical = profile(data, {"target": "lab"}).document["target_analysis"]
    rates = next(s for s in categorical["groups"] if s["group_column"] == "lab" and s["value_column"] == "batch")
    assert [g["value"] for g in rates["groups"]] == ["k_1", "k_2", "k_10"]
    assert [r["value"] for r in rates["groups"][0]["statistics"]["rates"]] == ["test_3", "test_21", "test_102"]
    chart = next(c for c in categorical["charts"] if c["kind"] == "rates" and c["data"][0]["label"] == "test_3")
    assert [g["label"] for g in chart["data"]] == ["test_3", "test_21", "test_102"]
    assert chart["levels"] == ["k_1", "k_2", "k_10"]


def test_target_analysis_keeps_text_order_for_an_identifier_like_column(tmp_path):
    """Decoy. Identifier-like columns never reach target summaries or charts (they are excluded from
    target ranking), so the text-order branch there is defensive: check it on the helper directly."""
    from fathom.target import levels_in_order
    data = _target_fixture(tmp_path, ("batch_id", "y", "lab_code"))
    ta = profile(data, {"target": "y"}).document["target_analysis"]
    assert {e["column"] for e in ta["excluded"] if "identifier" in e["reason"]} == {"batch_id", "lab_code"}
    assert not ta["groups"] and not ta["charts"]
    labels = ["k_2", "k_10", "k_1"]
    assert levels_in_order(labels, {"univariate": {"role": "identifier"}}) == ["k_1", "k_10", "k_2"]
    assert levels_in_order(labels, {"univariate": {}}) == ["k_1", "k_2", "k_10"]


def test_a_very_long_digit_run_sorts_without_int_conversion(tmp_path):
    """Codex on #94 (9fa422c): int() on a run past Python's 4300-digit limit raised ValueError."""
    long = "test_" + "1" * 4301
    assert sorted([long, "test_21", "test_" + "0" * 5 + "21"], key=natural_key) == ["test_0000021", "test_21", long]
    assert sorted(["a" + "9" * 5000, "a1" + "0" * 5000], key=natural_key) == ["a" + "9" * 5000, "a1" + "0" * 5000]
    data = write(tmp_path, ["label"], [[long], ["test_21"], ["test_21"], ["test_102"]])
    col = profile(data).document["columns"][0]
    assert [f["value"] for f in col["frequencies"]] == ["test_21", "test_102", long]


def test_unicode_decimal_digits_compare_by_value(tmp_path):
    """Codex on #94 (7a31cd1): a run of non-ASCII decimal digits compared as raw characters."""
    assert sorted(["test_3", "test_٠٢", "test_١٠"], key=natural_key) == ["test_٠٢", "test_3", "test_١٠"]
    assert sorted(["x_１０", "x_9"], key=natural_key) == ["x_9", "x_１０"]  # fullwidth 10 after 9
    data = write(tmp_path, ["batch"], [["test_3"], ["test_٠٢"]])
    col = profile(data).document["columns"][0]
    assert [f["value"] for f in col["frequencies"]] == ["test_٠٢", "test_3"]


def test_numeric_predictor_rates_chart_and_unicode_leading_zeros(tmp_path):
    """API Kate (8ba36c1d60bb): the numeric-predictor rates chart (binned x, categorical target) and its
    rate keys follow natural order; a non-ASCII leading zero ties on value and the raw label decides."""
    ta = profile(_target_fixture(tmp_path), {"target": "lab"}).document["target_analysis"]
    binned = next(c for c in ta["charts"] if c["kind"] == "rates" and " to " in c["data"][0]["label"])
    assert binned["levels"] == ["k_1", "k_2", "k_10"]
    assert all(list(g["rates"]) == ["k_1", "k_2", "k_10"] for g in binned["data"])
    two, zero_two = "a_2", "a_٠٢"
    assert natural_key(two)[0] == natural_key(zero_two)[0]
    assert sorted([zero_two, two, "a_۱"], key=natural_key) == ["a_۱", two, zero_two]


def test_long_run_label_keeps_count_priority(tmp_path):
    """Decoy for count priority: the most frequent label sorts last by value but still leads."""
    long = "test_" + "1" * 4301
    data = write(tmp_path, ["label"], [[long]] * 3 + [["test_21"], ["test_102"]])
    col = profile(data).document["columns"][0]
    assert [f["value"] for f in col["frequencies"]] == [long, "test_21", "test_102"]

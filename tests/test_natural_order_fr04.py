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

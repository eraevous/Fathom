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

"""Spec 035 slice 4b: the time-series family (S1, S2, S3) and the forecast task (T5). FT-DX35-R1..R6 (Kate, independent).

Every check has a planted fixture and a clean decoy (CHARTER; DG-RF)."""
import json
import math
import random
from datetime import date, timedelta

from fathom.profiler import profile

import fathom.diagnostics as dx
from test_diagnostics_035 import BANNED, results, write

START = date(2024, 1, 1)


def daily(tmp_path, n=120, skip=(), repeat=(), wave=False, entities=("a",), name="t.csv"):
    """One row per entity per day; `skip` drops days, `repeat` doubles them, `wave` plants a 7-day cycle."""
    rows = []
    for e in entities:
        for i in range(n):
            if i in skip:
                continue
            value = 10 + (5 * math.sin(2 * math.pi * i / 7) if wave else ((i * 7919) % 13) / 13)
            for _ in range(2 if i in repeat else 1):
                rows.append([e, (START + timedelta(days=i)).isoformat(), f"{value:.4f}", "train" if i < n * 0.8 else "test"])
    return write(tmp_path, ["shop", "day", "sales", "fold"], rows, name)


def cfg(series=True, by=None, **block):
    out = {"target": "sales", "diagnostics": {"task": "forecast", "families": ["time_series"], "time": "day", **block}}
    if series:
        out["time_series"] = [{"time": "day", "value": "sales", "granularities": ["day"], **({"by": by} if by else {})}]
    return out


def test_s1_reuses_time_series_evidence_for_repeats_and_gaps(tmp_path):
    clean = results(profile(daily(tmp_path), cfg()).document)["S1"]
    assert clean["status"] == "no_signal" and clean["groups"][0]["repeated_timestamp_rows"] == 0
    planted = results(profile(daily(tmp_path, skip={10, 11}, repeat={20}, name="p.csv"), cfg()).document)["S1"]
    grain = planted["groups"][0]["granularities"][0]
    assert planted["status"] == "signal" and planted["groups"][0]["repeated_timestamp_rows"] == 1
    assert grain["periods_without_value"] == 2 and grain["periods_in_span"] == 120
    assert "repeat a timestamp" in dx.describe(planted)


def test_s1_s3_need_a_matching_time_series_entry(tmp_path):
    doc = profile(daily(tmp_path), cfg(series=False)).document
    r = results(doc)
    assert r["S1"]["status"] == r["S3"]["status"] == "not_applicable" and r["S1"]["reason"] == "needs series"
    ask = next(q for q in doc["diagnostics"]["questions"] if q["role"] == "series")
    assert ask["unlocks"] == ["S1", "S3"] and "`time_series`" in ask["question"]
    grouped = profile(daily(tmp_path, entities=("a", "b"), name="g.csv"), cfg(entity="shop")).document
    assert results(grouped)["S1"]["status"] == "not_applicable"  # an ungrouped series doesn't stand in for a per-shop one
    assert results(profile(daily(tmp_path, entities=("a", "b"), name="h.csv"), cfg(by="shop", entity="shop")).document)["S1"]["status"] == "no_signal"


def test_s2_repeats_w4_in_the_time_series_section(tmp_path):
    split = {"column": "fold", "train": ["train"], "evaluation": ["test"]}
    r = results(profile(daily(tmp_path), cfg(split=split)).document)
    assert r["S2"]["status"] == r["W4"]["status"] == "no_signal"
    assert {k: v for k, v in r["S2"].items() if k not in ("id", "title")} == {k: v for k, v in r["W4"].items() if k not in ("id", "title")}
    missing = results(profile(daily(tmp_path), cfg()).document)["S2"]
    assert missing["status"] == "not_applicable" and missing["reason"] == "needs split"


def test_s3_reports_lags_within_max_lag_without_a_verdict(tmp_path):
    flat = results(profile(daily(tmp_path), cfg()).document)["S3"]
    wave = results(profile(daily(tmp_path, wave=True, name="w.csv"), cfg()).document)["S3"]
    assert wave["status"] == "signal" and 7 in wave["correlograms"][0]["lags_outside_family_band"]
    assert all(lag <= c["max_lag"] for c in wave["correlograms"] for lag in c["lags_outside_family_band"])
    assert flat["correlograms"][0]["max_lag"] == wave["correlograms"][0]["max_lag"]
    assert "not a stationarity test" in dx.describe(wave)
    short = results(profile(daily(tmp_path, n=12, name="s.csv"), cfg()).document)["S3"]
    assert short["status"] == "insufficient_data"


def test_t5_history_beside_the_declared_horizon(tmp_path):
    data = daily(tmp_path, n=40, entities=("a",))
    many = write(tmp_path, ["shop", "day", "sales", "fold"],
                 [[e, (START + timedelta(days=i)).isoformat(), "1", "train"] for e, n in (("long", 60), ("short", 5)) for i in range(n)], "e.csv")
    r = results(profile(many, cfg(series=False, entity="shop", horizon={"value": 2, "unit": "week"})).document)["T5"]
    assert r["status"] == "signal" and r["example_entities"] == ["short"] and r["unit"] == "week"
    assert r["history_periods"]["max"] == 9 and r["entities_shorter_than_horizon"] == 1
    ok = results(profile(data, cfg(series=False, horizon={"value": 1, "unit": "month"})).document)["T5"]
    assert ok["status"] == "no_signal" and ok["entities"] == 1 and "history 2 to 2 months" in dx.describe(ok)


def test_t5_without_horizon_reports_history_and_asks(tmp_path):
    doc = profile(daily(tmp_path, n=40), cfg(series=False)).document
    t5 = results(doc)["T5"]
    assert t5["status"] == "not_applicable" and t5["history_periods"] == {"min": 40, "max": 40, "median": 40}
    assert t5["unit"] == "day" and "horizon" not in t5
    ask = next(q for q in doc["diagnostics"]["questions"] if q["role"] == "horizon")
    assert ask["unlocks"] == ["T5"] and "never assumes" in ask["question"]


def test_time_checks_are_gated_and_worded_without_verdicts(tmp_path):
    data = daily(tmp_path, wave=True, skip={3}, repeat={5})
    regression = results(profile(data, {"target": "sales", "diagnostics": {"task": "regression"}}).document)
    assert regression["T5"]["status"] == "not_applicable" and regression["S1"]["reason"].startswith("family not declared")
    c = cfg(split={"column": "fold", "train": ["train"], "evaluation": ["test"]}, horizon={"value": 7, "unit": "day"})
    one, two = profile(data, c).to_json(), profile(data, c).to_json()
    assert one == two
    found = [f for f in json.loads(one)["findings"] if f.get("rule", "").startswith("diagnostic")]
    assert {"diagnostics-S1", "diagnostics-S3"} <= {f["id"] for f in found}
    assert not any(BANNED.search(f["message"] + f["uncertainty"]) or "stationary," in f["message"] for f in found)


def test_s3_counts_only_correlograms_with_an_estimable_supported_lag(tmp_path):
    """Codex P2 on f2a00bd: 30 rows 12 days apart, max_lag 5 -> time_series says 'not estimable'; S3 must not say no_signal."""
    rows = [["a", (START + timedelta(days=12 * i)).isoformat(), f"{i % 3}", "train"] for i in range(30)]
    data = write(tmp_path, ["shop", "day", "sales", "fold"], rows)
    c = cfg()
    c["time_series"][0]["max_lag"] = 5
    s3 = results(profile(data, c).document)["S3"]
    assert s3["status"] == "insufficient_data" and s3["correlograms_with_an_estimable_supported_lag"] == 0
    assert s3["correlograms"][0]["status"] == "not estimable"


def test_t5_reads_the_declared_date_format_and_keeps_every_entity(tmp_path):
    """Codex P2s on f2a00bd: DMY dates parse as time_series parses them; per-entity history stays in the artifact."""
    days = [START + timedelta(days=i) for i in range(0, 60, 3)]
    rows = [[e, d.strftime("%d/%m/%Y"), "1", "train"] for e, n in (("a", 20), ("b", 2), ("c", 1)) for d in days[:n]]
    data = write(tmp_path, ["shop", "day", "sales", "fold"], rows)
    c = cfg(series=False, entity="shop", horizon={"value": 7, "unit": "day"})
    c["columns"] = {"day": {"date_format": "DMY"}}
    t5 = results(profile(data, c).document)["T5"]
    assert t5["status"] == "signal" and t5["undated_rows"] == 0
    per = {p["entity"]: p for p in t5["per_entity"]}
    assert per["a"]["history_periods"] == 58 and not per["a"]["shorter_than_horizon"]
    assert per["b"]["history_periods"] == 4 and per["c"]["shorter_than_horizon"] and t5["entities_shorter_than_horizon"] == 2



def noise(tmp_path, n=120, name="n.csv"):
    rnd = random.Random(35)
    rows = [["a", (START + timedelta(days=i)).isoformat(), f"{rnd.gauss(10, 1):.4f}", "train"] for i in range(n)]
    return write(tmp_path, ["shop", "day", "sales", "fold"], rows, name)


def test_s3_clean_decoy_flags_no_lag(tmp_path):
    """Kate (API, part 2): the clean decoy must assert no_signal, not only the lag bound."""
    s3 = results(profile(noise(tmp_path), cfg()).document)["S3"]
    assert s3["status"] == "no_signal" and s3["correlograms"][0]["lags_outside_family_band"] == []
    assert "checked, not found" in dx.describe(s3)


def test_s1_boundaries_unusable_series_and_unanalysed_groups(tmp_path):
    """Kate (API, part 2): S1 insufficient_data on a declared series with no usable time; top_n truncation is counted."""
    bad = write(tmp_path, ["shop", "day", "sales", "fold"], [["a", "not a date", "1", "train"] for _ in range(20)], "bad.csv")
    assert results(profile(bad, cfg()).document)["S1"]["status"] == "insufficient_data"
    c = cfg(by="shop", entity="shop")
    c["time_series"][0]["top_n"] = 1
    s1 = results(profile(daily(tmp_path, entities=("a", "b", "c"), name="three.csv"), c).document)["S1"]
    assert len(s1["groups"]) == 1 and s1["rows_in_unanalysed_groups"] == 240
    assert "top_n" in next(row for row in dx.REGISTRY if row["id"] == "S1")["limitations"]


def test_s2_keeps_w4_status_and_evidence_on_overlap_and_empty_sides(tmp_path):
    """Kate (API, part 2): S2 must carry W4's signal and insufficient_data, not only the clean case."""
    def same(r):
        strip = lambda d: {k: v for k, v in d.items() if k not in ("id", "title")}
        return strip(r["S2"]) == strip(r["W4"])
    overlap = results(profile(daily(tmp_path), cfg(split={"column": "fold", "train": ["test"], "evaluation": ["train"]})).document)
    assert overlap["S2"]["status"] == "signal" and overlap["S2"]["evaluation_rows_before_latest_train"] == 96 and same(overlap)
    assert dx.describe(overlap["S2"]).startswith("S2 time series (as W4): 96 evaluation rows")
    empty = results(profile(daily(tmp_path), cfg(split={"column": "fold", "train": ["train"], "evaluation": ["holdout"]})).document)
    assert empty["S2"]["status"] == "insufficient_data" and same(empty)
    assert "unresolved" in next(row for row in dx.REGISTRY if row["id"] == "S2")["limitations"]


def test_t5_unusable_dates_still_ask_for_the_horizon(tmp_path):
    """Kate (API, part 1, blocking): the horizon question doesn't depend on history being computable."""
    bad = write(tmp_path, ["shop", "day", "sales", "fold"], [["a", "not a date", "1", "train"] for _ in range(20)], "bad.csv")
    doc = profile(bad, cfg(series=False)).document
    assert results(doc)["T5"]["status"] == "insufficient_data" and results(doc)["T5"]["dated_rows"] == 0
    assert next(q for q in doc["diagnostics"]["questions"] if q["role"] == "horizon")["unlocks"] == ["T5"]
    with_horizon = profile(bad, cfg(series=False, horizon={"value": 1, "unit": "day"})).document
    assert not any(q["role"] == "horizon" for q in with_horizon["diagnostics"]["questions"])


def test_t5_counts_every_short_entity_beyond_the_example_cutoff(tmp_path):
    """Kate (API, part 2): more than five short entities; counts and per_entity stay complete."""
    rows = [[f"e{k}", (START + timedelta(days=i)).isoformat(), "1", "train"] for k in range(9) for i in range(30 if k == 0 else 3)]
    data = write(tmp_path, ["shop", "day", "sales", "fold"], rows, "many.csv")
    t5 = results(profile(data, cfg(series=False, entity="shop", horizon={"value": 10, "unit": "day"})).document)["T5"]
    assert t5["entities_shorter_than_horizon"] == 8 and len(t5["example_entities"]) == dx.EXAMPLES
    assert len(t5["per_entity"]) == 9 and sum(p["shorter_than_horizon"] for p in t5["per_entity"]) == 8
    assert "8 of 9 entities" in dx.describe(t5)


def test_t5_leaves_out_entities_that_mix_clock_bases(tmp_path):
    """Codex P2 on 078b75a: mixed UTC offsets aren't ordered together, as time_series declines them."""
    rows = [["mixed", "2024-03-30T12:00:00+01:00", "1", "train"], ["mixed", "2024-03-31T12:00:00+02:00", "1", "train"],
            ["plain", "2024-03-01T12:00:00+01:00", "1", "train"], ["plain", "2024-03-05T12:00:00+01:00", "1", "train"]]
    data = write(tmp_path, ["shop", "day", "sales", "fold"], rows, "tz.csv")
    t5 = results(profile(data, cfg(series=False, entity="shop", horizon={"value": 2, "unit": "day"})).document)["T5"]
    assert t5["status"] == "no_signal" and t5["mixed_clock_entities"] == ["mixed"] and t5["entities"] == 1
    assert [p["entity"] for p in t5["per_entity"]] == ["plain"]
    only = write(tmp_path, ["shop", "day", "sales", "fold"], rows[:2], "tz1.csv")
    alone = results(profile(only, cfg(series=False, entity="shop", horizon={"value": 2, "unit": "day"})).document)["T5"]
    assert alone["status"] == "insufficient_data" and alone["mixed_clock_entity_count"] == 1


def test_t5_declines_a_unit_finer_than_the_column_resolves(tmp_path):
    """Codex P2 on 9135780: YEAR dates can't give monthly history; date-only values can't give hours."""
    years = write(tmp_path, ["shop", "day", "sales", "fold"], [["a", "2023", "1", "train"], ["a", "2024", "1", "train"]], "y.csv")
    c = cfg(series=False, horizon={"value": 12, "unit": "month"})
    c["columns"] = {"day": {"date_format": "YEAR"}}
    month = results(profile(years, c).document)["T5"]
    assert month["status"] == "insufficient_data" and "annual precision" in month["unsupported_unit_reason"]
    c["diagnostics"]["horizon"] = {"value": 1, "unit": "year"}
    assert results(profile(years, c).document)["T5"]["history_periods"]["max"] == 2
    del c["diagnostics"]["horizon"]
    assert results(profile(years, c).document)["T5"]["unit"] == "year"
    hours = results(profile(daily(tmp_path, n=5), cfg(series=False, horizon={"value": 3, "unit": "hour"})).document)["T5"]
    assert hours["status"] == "insufficient_data" and hours["rows_without_time_of_day"] == 5



def test_t5_hourly_precision_is_judged_per_entity(tmp_path):
    """Codex P2 on 0ba4a92: one date-only entity doesn't suppress another entity's hourly comparison."""
    rows = [["timed", "2024-01-01T10:00:00", "1", "train"], ["timed", "2024-01-01T11:00:00", "1", "train"],
            ["dated", "2024-01-01", "1", "train"]]
    data = write(tmp_path, ["shop", "day", "sales", "fold"], rows, "hr.csv")
    t5 = results(profile(data, cfg(series=False, entity="shop", horizon={"value": 3, "unit": "hour"})).document)["T5"]
    assert t5["status"] == "signal" and t5["date_only_entities"] == ["dated"] and [p["entity"] for p in t5["per_entity"]] == ["timed"]


def test_t5_declines_an_entity_holding_a_standalone_time_of_day(tmp_path):
    """API Kate on 2bf82c4 (HO-FTH-20261208-3593): time_series declines a group with a bare time; T5 leaves it out."""
    rows = [["clock", "2024-01-01", "1", "train"], ["clock", "2024-01-09", "1", "train"], ["clock", "10:30", "1", "train"],
            ["plain", "2024-01-01", "1", "train"], ["plain", "2024-01-03", "1", "train"]]
    data = write(tmp_path, ["shop", "day", "sales", "fold"], rows, "t.csv")
    t5 = results(profile(data, cfg(series=False, entity="shop", horizon={"value": 5, "unit": "day"})).document)["T5"]
    assert t5["status"] == "signal" and t5["time_only_entities"] == ["clock"] and t5["entities"] == 1
    assert [p["entity"] for p in t5["per_entity"]] == ["plain"]
    alone = write(tmp_path, ["shop", "day", "sales", "fold"], rows[:3], "t1.csv")
    a = results(profile(alone, cfg(series=False, entity="shop", horizon={"value": 5, "unit": "day"})).document)["T5"]
    assert a["status"] == "insufficient_data" and a["time_only_entities"] == ["clock"] and a["rows_with_time_only"] == 1

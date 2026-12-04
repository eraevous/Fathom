"""Strict human declarations; no inferred domain facts or executable config."""

from dataclasses import asdict
from datetime import date
from pathlib import Path

import yaml

from .models import SchemaContract, TYPES

# Optional report sections a configuration may omit (spec012). Findings, the dataset
# summary, "What the data cannot tell" and provenance are never optional.
OPTIONAL_SECTIONS = {"samples": "Sample rows", "missingness_patterns": "Missingness patterns"}
BINS_RANGE = (1, 50)


def text(value: object, name: str, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonempty text")


def mapping(value: object, name: str, allowed: set[str]) -> dict:
    if not isinstance(value, dict) or any(k not in allowed for k in value):
        raise ValueError(f"{name} must be a mapping with keys: {', '.join(sorted(allowed))}")
    return value


def validate_config(raw: dict | None = None, columns: list[str] | None = None) -> dict:
    cfg = dict(mapping({} if raw is None else raw, "config", {
        "question", "target", "pair_budget", "columns", "row_unit", "generating_process",
        "missingness_mechanism", "decisions", "context", "schema", "title", "description", "sample_rows", "sample_seed", "sample_text_limit", "group_by", "intervals", "time_series", "bins", "sections", "report", "relationships", "reshape", "diagnostics"}))
    from .summary_view import report_options
    report_options(cfg)
    cfg.pop("report",None)
    for key in ("question", "target", "row_unit", "generating_process", "missingness_mechanism", "title", "description", "group_by"):
        text(cfg.get(key), key, nullable=True)
    for key,default,low,high in (("sample_rows",20,0,100),("sample_seed",0,0,2**32-1),("sample_text_limit",120,20,1000)):
        value=cfg.get(key,default)
        if type(value) is not int or not low<=value<=high: raise ValueError(f"{key} must be an integer from {low} to {high}")
        cfg[key]=value
    budget = cfg.get("pair_budget", 5)
    if type(budget) is not int or not 0 <= budget <= 20:
        raise ValueError("pair_budget must be an integer from 0 to 20")
    cfg["pair_budget"] = budget
    from .reshape import validate as validate_reshape
    reshape = validate_reshape(cfg.pop("reshape", None))
    if reshape is not None:
        cfg["reshape"] = reshape
    from .relationships import validate as validate_relationships
    cfg["relationships"] = validate_relationships(cfg.get("relationships"), columns, cfg.get("target"))
    from .diagnostics import validate as validate_diagnostics
    cfg["diagnostics"] = validate_diagnostics(cfg.get("diagnostics"), columns, cfg.get("target"))
    bins = cfg.get("bins")
    if bins is not None and (type(bins) is not int or not BINS_RANGE[0] <= bins <= BINS_RANGE[1]):
        raise ValueError(f"bins must be an integer from {BINS_RANGE[0]} to {BINS_RANGE[1]}")
    cfg["bins"] = bins
    sections = mapping(cfg.get("sections", {}), "sections", set(OPTIONAL_SECTIONS))
    if any(type(v) is not bool for v in sections.values()):
        raise ValueError("sections values must be true or false")
    cfg["sections"] = {k: sections.get(k, True) for k in sorted(OPTIONAL_SECTIONS)}
    metadata = mapping(cfg.get("columns", {}), "columns", set(columns) if columns is not None else set(cfg.get("columns", {})) if isinstance(cfg.get("columns", {}), dict) else set())
    for name, item in metadata.items():
        text(name, "column name")
        mapping(item, f"columns.{name}", {"type", "meaning", "date_format", "frame_rate", "units", "role", "exclude_from_target", "order"})
        if "exclude_from_target" in item and type(item["exclude_from_target"]) is not bool:raise ValueError("exclude_from_target must be boolean")
        if "type" in item and (not isinstance(item["type"], str) or item["type"] not in TYPES):
            raise ValueError(f"columns.{name}.type is unsupported; use one of: {', '.join(sorted(TYPES))} (dates are temporal)")
        if "date_format" in item:
            from .temporal_formats import validate_format
            validate_format(item['date_format'])
        from .temporal_formats import validate_declaration
        validate_declaration(item.get('date_format'),item.get('frame_rate'))
        if "role" in item and (not isinstance(item["role"],str) or item["role"] not in {"identifier","quantity"}): raise ValueError("unsupported column role")
        if "order" in item:  # FR04 item 2: a declared level order for an ordinal column
            levels = item["order"]
            if not isinstance(levels, list) or len(levels) < 2 or any(not isinstance(v, str) or not v.strip() for v in levels):
                raise ValueError(f"columns.{name}.order must list at least two nonempty levels, in order")
            if len(set(levels)) != len(levels):
                raise ValueError(f"columns.{name}.order lists a level more than once")
        if "units" in item: text(item["units"], "column units")
        if "meaning" in item:
            text(item["meaning"], f"columns.{name}.meaning")
    cfg["columns"] = metadata
    if columns is not None and cfg.get("target") is not None and cfg["target"] not in columns:
        raise ValueError("target references an unknown column")
    intervals = cfg.get("intervals", [])
    if not isinstance(intervals, list):
        raise ValueError("intervals must be a list of {start, end} mappings")
    for item in intervals:
        mapping(item, "intervals item", {"start", "end"})
        for key in ("start", "end"):
            text(item.get(key), f"intervals.{key}")
        if item["start"] == item["end"]:
            raise ValueError("intervals start and end must be different columns")
        if columns is not None and (item["start"] not in columns or item["end"] not in columns):
            raise ValueError("intervals reference an unknown column")
    cfg["intervals"] = [{"start": i["start"], "end": i["end"]} for i in intervals]
    series = cfg.get("time_series", [])
    if not isinstance(series, list):
        raise ValueError("time_series must be a list of {time, value, by, granularities, max_lag, top_n} mappings")
    cleaned = []
    for item in series:
        mapping(item, "time_series item", {"time", "value", "by", "granularities", "max_lag", "top_n"})
        text(item.get("time"), "time_series.time")
        text(item.get("value"), "time_series.value", nullable=True)
        text(item.get("by"), "time_series.by", nullable=True)
        grains = item.get("granularities", ["auto"])
        if not isinstance(grains, list) or not grains or any(g not in {"auto", "hour", "day", "week", "month", "year"} for g in grains):
            raise ValueError("time_series.granularities must be a nonempty list of auto, hour, day, week, month, year")
        for key, low, high in (("max_lag", 1, 400), ("top_n", 1, 20)):
            if item.get(key) is not None and (type(item[key]) is not int or not low <= item[key] <= high):
                raise ValueError(f"time_series.{key} must be an integer from {low} to {high}")
        used = [item["time"]] + [item[k] for k in ("value", "by") if item.get(k)]
        if len(set(used)) != len(used):
            raise ValueError("time_series time, value and by must be different columns")
        if columns is not None and any(c not in columns for c in used):
            raise ValueError("time_series references an unknown column")
        cleaned.append({"time": item["time"], "value": item.get("value"), "by": item.get("by"),
                        "granularities": sorted(set(grains), key=["auto", "hour", "day", "week", "month", "year"].index),
                        "max_lag": item.get("max_lag"), **({"top_n": item["top_n"]} if "top_n" in item else {})})
    cfg["time_series"] = cleaned
    if columns is not None and cfg.get("group_by") is not None and cfg["group_by"] not in columns:raise ValueError("group_by references an unknown column")
    context = mapping(cfg.get("context", {}), "context", {"snapshot_date", "source", "transformations", "other_changes"})
    snapshot = context.get("snapshot_date")
    if snapshot is not None:
        text(snapshot, "snapshot_date")
        try:
            if date.fromisoformat(snapshot).isoformat() != snapshot:
                raise ValueError
        except ValueError as exc:
            raise ValueError("snapshot_date must be YYYY-MM-DD") from exc
    text(context.get("source"), "context.source", nullable=True)
    transforms = context.get("transformations", [])
    if not isinstance(transforms, list):
        raise ValueError("transformations must be a list")
    for item in transforms:
        mapping(item, "transformation", {"type", "description"})
        for key in ("type", "description"):
            text(item.get(key), f"transformation.{key}")
    changes = context.get("other_changes", [])
    if not isinstance(changes, list):
        raise ValueError("other_changes must be a list")
    for item in changes:
        text(item, "other_change")
    cfg["context"] = {"snapshot_date": snapshot, "source": context.get("source"),
                      "transformations": transforms, "other_changes": changes}
    decisions = cfg.get("decisions", [])
    if not isinstance(decisions, list):
        raise ValueError("decisions must be a list")
    for item in decisions:
        mapping(item, "decision", {"decision", "rationale"})
        for key in ("decision", "rationale"):
            text(item.get(key), key)
    cfg["decisions"] = decisions
    schema = mapping(cfg.get("schema", {}), "schema", set(asdict(SchemaContract())))
    for key in ("key", "context"):
        values = schema.get(key, [])
        if not isinstance(values, (list, tuple)):
            raise ValueError(f"schema.{key} must be a list")
        for item in values:
            text(item, f"schema.{key}")
    for key in ("metric", "value", "data_type"):
        text(schema.get(key), f"schema.{key}", nullable=True)
    if not isinstance(schema.get("mode", "unknown"), str) or schema.get("mode", "unknown") not in {"unknown", "wide", "long"}:
        raise ValueError("schema.mode must be unknown, wide or long")
    cfg["schema"] = schema
    if columns is not None:
        SchemaContract(**schema).resolve(columns)
    return cfg


def load_config(path: str | Path | None) -> dict:
    if path is None:
        return validate_config()
    return validate_config(read_config(path))


def read_config(path: str | Path) -> dict | None:
    """The raw YAML mapping (strict loader, unvalidated); `load_config` validates it."""
    return config_from_yaml(Path(path).read_text(encoding="utf-8"))


def config_from_yaml(contents: str) -> dict | None:
    """Parse config text with exactly the file loader rules; no executable YAML."""
    # BaseLoader keeps dates as strings; SafeLoader is used with its timestamp
    # resolver removed on a private subclass so ISO dates have the same wire type.
    class ConfigLoader(yaml.SafeLoader):
        pass
    ConfigLoader.yaml_implicit_resolvers = {
        k: [(tag, rx) for tag, rx in values if tag != "tag:yaml.org,2002:timestamp"]
        for k, values in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    def unique_mapping(loader, node, deep=False):
        pairs = loader.construct_pairs(node, deep=deep)
        result = {}
        for key, value in pairs:
            if not isinstance(key, str) or key in result:
                raise ValueError("configuration keys must be unique strings")
            result[key] = value
        return result
    ConfigLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)
    return yaml.load(contents, Loader=ConfigLoader)

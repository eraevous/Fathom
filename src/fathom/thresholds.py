"""Configurable evidentiary thresholds, each held inside fixed bounds (FR04 item 10).

Zach, 2026-12-02: thresholds "should be customizable, as long as they don't
interfere with does it run at all". A value outside its bounds is refused when
the configuration is read; it is never clamped silently. A run with any
non-default value records every threshold (value, default, bounds, default or
nondefault; a value equal to its default counts as default)
and states the change next to the findings it decides. A default run adds no
fields and keeps the earlier decision rules (default compatibility, a proposed contract). The bounds are the lane's policy proposal for Zach, not
proven limits: any value in range runs, and the bounds keep the rule meaningful.
"""

# name: (default, low, high, what it decides, recorded source)
REGISTRY = {
    "target_mean_gap_sd": (1.0, 0.1, 3.0,
        "a group's target mean is marked against the rest when the gap is at least this many overall population SDs",
        "FT-TA-R1@2"),
    "target_rate_gap": (0.30, 0.05, 0.95,
        "a group's level rate or missing share is marked against the rest when the absolute gap is at least this share",
        "FT-TA-R1@2"),
}


def validate(raw: object) -> dict:
    """Every registered threshold's value: declared ones checked against bounds, the rest defaulted."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or any(k not in REGISTRY for k in raw):
        raise ValueError("thresholds must be a mapping with keys: " + ", ".join(sorted(REGISTRY)))
    out = {}
    for name, (default, low, high, _, _) in REGISTRY.items():
        value = raw.get(name, default)
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"thresholds.{name} must be a number from {low} to {high} (default {default})")
        out[name] = float(value)
    return out


def disclosure(values: dict) -> list:
    """What each threshold was in this run, for the artifact."""
    return [{"name": n, "value": values[n], "default": d, "bounds": [lo, hi], "decides": what, "source": src,
             "status": "nondefault" if values[n] != d else "default"}
            for n, (d, lo, hi, what, src) in REGISTRY.items()]


def sentence(rows: list) -> str:
    changed = [r for r in rows if r["status"] == "nondefault"]
    return "Contrast thresholds differ from their defaults: " + "; ".join(
        f"{r['name']} {r['value']:g} (default {r['default']:g})" for r in changed) + "."

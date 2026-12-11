"""Declared fits as evidence about the data (spec 036; FT-ST36-R1..R6, Kate, independent).

Slice 1: the `fits` configuration block, the preprocessing record (R2), and ordinary least squares
with G1 (in-sample fit), G2 (coefficients) and G7 (collinearity in the design), each regression
ending with the fixed limits sentence (R3). Logistic regression, clustering and sensitivity are
later slices and are refused by the configuration until they exist.

Nothing is fitted unless `fits` is declared (R1). No model, coefficient file or prediction leaves
the run; the numbers describe these rows under this specification. numpy (installed with pandas)
is the only engine (R6); it is imported only when a fit runs.
"""

import random
import warnings
from collections import Counter

from .identifiers import is_identifier
from .parsing import finite_number
from .target import CATEGORY, NUMERIC, cell

METHODS = ("ols",)
LATER = {"logistic": "spec 036 slice 3", "clustering": "spec 036 slice 4", "sensitivity": "spec 036 slice 5"}
MAX_REGRESSIONS, MAX_FEATURES, MAX_LEVELS, MAX_ROWS = 4, 12, 10, 200_000
CONDITION_LIMIT, ALIAS_TOL = 30.0, 1e-6
STATUSES = ("fitted", "over_budget", "not_applicable", "insufficient_data", "failed")
SE_SENTENCE = ("Standard errors assume the model is correctly specified and the features were chosen "
               "before looking at the data.")
LIMITS = ("This fit describes these rows under this specification. It doesn't show that the relationship "
          "is causal, stable in other data, or useful for prediction.")
UNCERTAINTY = ("In-sample description of a declared fit on complete rows of this table. Column types used to "
               "build the design may be inferred; see each fit's type_basis.")
MESSAGE_TERMS = 12


def validate(raw, columns=None, target=None):
    """Return the cleaned `fits` block, or None; raise ValueError on anything undeclared or not built yet."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"regression", "clustering", "sensitivity"}:
        raise ValueError("fits must be a mapping with keys: regression (clustering and sensitivity come later)")
    for key in ("clustering", "sensitivity"):
        if key in raw:
            raise ValueError(f"fits.{key} is not built yet ({LATER[key]}); remove it for now")
    regressions = raw.get("regression", [])
    if not isinstance(regressions, list) or not regressions:
        raise ValueError("fits.regression must be a nonempty list of {name, target, method, features}")
    known = (lambda name: columns is None or name in columns)
    cleaned, names = [], set()
    for item in regressions:
        if not isinstance(item, dict) or set(item) != {"name", "target", "method", "features"}:
            raise ValueError("each fits.regression item must have exactly: name, target, method, features")
        name = item["name"]
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError("fits.regression names must be distinct nonempty text")
        names.add(name)
        if item["method"] in LATER:
            raise ValueError(f"fits.regression method {item['method']} is not built yet ({LATER[item['method']]})")
        if item["method"] not in METHODS:
            raise ValueError("fits.regression method must be one of: " + ", ".join(METHODS) + ", logistic")
        if not isinstance(item["target"], str) or not known(item["target"]):
            raise ValueError("fits.regression target must name a column in the table")
        features = item["features"]
        if (not isinstance(features, list) or not features or any(not isinstance(f, str) for f in features)
                or len(set(features)) != len(features)):
            raise ValueError("fits.regression features must list distinct column names")
        if any(not known(f) for f in features):
            raise ValueError("fits.regression features references an unknown column")
        if item["target"] in features:
            raise ValueError("fits.regression features must not include its target")
        cleaned.append({"name": name, "target": item["target"], "method": item["method"], "features": list(features)})
    return {"regression": cleaned}


def sig(value):
    """Six significant digits, so last-bit floating-point differences don't reach the artifact (R6)."""
    return float(f"{value:.6g}")


def kind(column):
    """'numeric', 'categorical', or the reason the column can't enter a design."""
    if is_identifier(column):
        return None, "identifier role"
    typ = column["effective_type"]
    if typ in NUMERIC:
        return "numeric", None
    if typ in CATEGORY:
        return "categorical", None
    return None, f"{typ} features are not used in a design"


def prepare(rows, columns, index, spec, seed):
    """R2: complete cases, refused columns, indicator levels and the sampling policy, all recorded."""
    used, refused, kinds = [], [], {}
    for f in spec["features"]:
        col = columns[index[f]]
        k, reason = kind(col)
        if k == "categorical":
            levels = {cell(row[index[f]], col["effective_type"]) for row in rows} - {None}
            if len(levels) > MAX_LEVELS:
                k, reason = None, f"{len(levels)} levels, more than {MAX_LEVELS}"
        if k is None:
            refused.append({"column": f, "reason": reason})
        else:
            used.append(f)
            kinds[f] = k
    tcol = columns[index[spec["target"]]]
    names = [spec["target"]] + used
    dropped = Counter()
    cases = []
    for row in rows:
        y = finite_number(row[index[spec["target"]]])
        values = {f: (finite_number(row[index[f]]) if kinds[f] == "numeric"
                      else cell(row[index[f]], columns[index[f]]["effective_type"])) for f in used}
        missing = ([spec["target"]] if y is None else []) + [f for f in used if values[f] is None]
        for name in missing:
            dropped[name] += 1
        if not missing:
            cases.append((y, values))
    complete = len(cases)
    sampling = {"policy": "all complete rows", "rows": complete}
    if complete > MAX_ROWS:
        keep = sorted(random.Random(seed).sample(range(len(cases)), MAX_ROWS))
        cases = [cases[i] for i in keep]
        sampling = {"policy": f"fixed sample of {MAX_ROWS} complete rows (seed {seed})", "rows": MAX_ROWS}
    levels = {}
    for f in used:
        if kinds[f] == "categorical":
            counts = Counter(v[f] for _, v in cases)
            order = sorted(counts, key=lambda level: (-counts[level], level))
            levels[f] = {"reference": order[0] if order else None, "levels": sorted(counts)}
    record = {"rows_available": len(rows), "rows_complete": complete, "rows_dropped": len(rows) - complete,
              "dropped_by_column": {n: dropped[n] for n in names if dropped[n]},
              "refused": refused, "categorical": levels, "sampling": sampling, "imputation": "none"}
    return used, kinds, levels, cases, record, tcol


def design(cases, used, kinds, levels):
    """Intercept, numeric features in stored units, one indicator per non-reference level, in feature order."""
    names, cols = ["(intercept)"], [[1.0] * len(cases)]
    for f in used:
        if kinds[f] == "numeric":
            names.append(f)
            cols.append([v[f] for _, v in cases])
        else:
            for level in levels[f]["levels"]:
                if level != levels[f]["reference"]:
                    names.append(f"{f}={level}")
                    cols.append([1.0 if v[f] == level else 0.0 for _, v in cases])
    return names, cols


def ols(spec, rows, columns, index, seed):
    out = {"name": spec["name"], "method": "ols", "target": spec["target"], "features": spec["features"]}
    if len(spec["features"]) > MAX_FEATURES:
        return {**out, "status": "over_budget", "budget": f"at most {MAX_FEATURES} features per fit"}
    used, kinds, levels, cases, record, tcol = prepare(rows, columns, index, spec, seed)
    out["preprocessing"] = record
    out["type_basis"] = {"inferred_columns": [c for c in [spec["target"]] + used if not columns[index[c]].get("override")]}
    if tcol["effective_type"] not in NUMERIC or is_identifier(tcol):
        return {**out, "status": "not_applicable",
                "reason": f"OLS needs a numeric target; {spec['target']} is read as {tcol['effective_type']}"}
    if not used:
        return {**out, "status": "insufficient_data", "reason": "no usable features"}
    import numpy as np

    names, cols = design(cases, used, kinds, levels)
    y = np.array([c[0] for c in cases], dtype=float)
    kept, aliased, basis = [], [], None
    for name, col in zip(names, cols):
        x = np.array(col, dtype=float)
        norm = float(np.linalg.norm(x))
        if basis is not None and norm > 0:
            resid = x - basis @ np.linalg.lstsq(basis, x, rcond=None)[0]
            independent = float(np.linalg.norm(resid)) > ALIAS_TOL * norm
        else:
            independent = norm > 0
        if independent:
            kept.append((name, x))
            basis = np.column_stack([k[1] for k in kept])
        else:
            aliased.append(name)
    n, p = len(y), len(kept)
    if n <= p:
        return {**out, "status": "insufficient_data", "rows_used": n, "parameters": p,
                "reason": "needs more complete rows than fitted parameters"}
    tss = float(((y - y.mean()) ** 2).sum())
    if tss == 0:
        return {**out, "status": "insufficient_data", "rows_used": n, "reason": "the target is constant on the rows used"}
    X = basis
    q, r = np.linalg.qr(X)
    beta = np.linalg.solve(r, q.T @ y)
    resid = y - X @ beta
    rss = float(resid @ resid)
    sigma2 = rss / (n - p)
    rinv = np.linalg.inv(r)
    se = np.sqrt(sigma2 * (rinv ** 2).sum(axis=1))
    sd_y = float(y.std(ddof=1))
    condition_stored = float(np.linalg.cond(X))
    condition = float(np.linalg.cond(X / np.linalg.norm(X, axis=0)))
    r2 = 1 - rss / tss
    coefficients, scaling = [], {"target": {"mean": sig(float(y.mean())), "sd": sig(sd_y)}, "terms": {}}
    for (name, x), b, s in zip(kept, beta, se):
        standardized = None if name == "(intercept)" else sig(float(b) * float(x.std(ddof=1)) / sd_y)
        if name != "(intercept)":
            scaling["terms"][name] = {"mean": sig(float(x.mean())), "sd": sig(float(x.std(ddof=1)))}
        coefficients.append({"term": name, "estimate": sig(float(b)), "standardized": standardized, "se": sig(float(s))})
    numbers = [r2, rss, condition, condition_stored, *beta.tolist(), *se.tolist()]
    if not all(np.isfinite(numbers)):  # R6: overflow or NaN ends this fit as failed, never as a number
        raise ArithmeticError("non-finite result")
    record["standardization"] = {
        "applied_to_fit": "none: OLS is fitted in stored units, without centring or scaling",
        "used_for": "standardized estimates only: estimate x sd(term) / sd(target)",
        "convention": "mean and sample standard deviation (ddof 1) over the rows used in this fit",
        **scaling}
    g7 = "signal" if aliased or condition >= CONDITION_LIMIT else "no_signal"
    return {**out, "status": "fitted", "rows_used": n, "parameters": p, "design": [k[0] for k in kept],
            "G1": {"r2": sig(r2), "adjusted_r2": sig(1 - (1 - r2) * (n - 1) / (n - p)), "basis": "in-sample"},
            "G2": {"coefficients": coefficients, "note": SE_SENTENCE},
            "G7": {"status": g7, "aliased": aliased, "condition_number_stored": sig(condition_stored),
                   "condition_number": sig(condition), "threshold": CONDITION_LIMIT,
                   "scaling": ("condition_number_stored is the fitted design as stored; condition_number, which the "
                               "threshold reads, is the same design with each column scaled to unit length, "
                               "intercept included, so units alone don't drive it")},
            "limits": LIMITS}


def run(rows, columns, cfg, block):
    """Fit each declared regression in declaration order; each ends in exactly one status and the run continues."""
    if block is None:
        return None
    index = {c["name"]: i for i, c in enumerate(columns)}
    out = []
    for i, spec in enumerate(block["regression"]):
        if i >= MAX_REGRESSIONS:
            out.append({"name": spec["name"], "method": spec["method"], "target": spec["target"],
                        "features": spec["features"], "status": "over_budget",
                        "budget": f"at most {MAX_REGRESSIONS} regressions per run"})
            continue
        try:
            with warnings.catch_warnings():  # overflow is caught as a non-finite result, not printed
                warnings.simplefilter("ignore", RuntimeWarning)
                out.append(ols(spec, rows, columns, index, cfg.get("sample_seed", 0)))
        except Exception as error:  # R6: a failed fit is its own status; the run continues
            out.append({"name": spec["name"], "method": spec["method"], "target": spec["target"],
                        "features": spec["features"], "status": "failed", "error": type(error).__name__})
    return {"regression": out, "statuses": list(STATUSES), "uncertainty": UNCERTAINTY}


def terms(fit):
    parts = [f"{c['term']} {c['estimate']:g}" + ("" if c["standardized"] is None else f" (standardized {c['standardized']:g})")
             + f", SE {c['se']:g}" for c in fit["G2"]["coefficients"]]
    more = len(parts) - MESSAGE_TERMS
    refs = [f"{f} against {v['reference']}" for f, v in fit["preprocessing"]["categorical"].items() if v["reference"] is not None]
    return ("; ".join(parts[:MESSAGE_TERMS]) + (f"; and {more} more in the evidence" if more > 0 else "")
            + (". Indicator levels are compared with the most frequent level: " + ", ".join(refs) if refs else ""))


def emit(fits, finding):
    """G1, G2 and G7 as observations per fitted regression, the last ending with the limits sentence."""
    if not fits:
        return
    for i, fit in enumerate(fits["regression"]):
        path = f"fits.regression.{i}"
        cols = [fit["target"]] + fit["features"]
        if fit["status"] != "fitted":
            why = fit.get("reason") or fit.get("budget") or fit.get("error", "")
            finding(f"fits-{i}-status", "observation", f"Fit {fit['name']} ({fit['method']}): {fit['status']}; {why}.",
                    [{"path": path, "value": {k: fit.get(k) for k in ("status", "reason", "budget", "error")}}],
                    fits["uncertainty"], "rule:fits-v1", rule="fit_status", columns=cols)
            continue
        pre = fit["preprocessing"]
        refused = "; ".join(f"{r['column']} not used ({r['reason']})" for r in pre["refused"])
        finding(f"fits-{i}-G1", "observation",
                f"Fit {fit['name']}: in-sample R² {fit['G1']['r2']:g}, in-sample adjusted R² {fit['G1']['adjusted_r2']:g}, "
                f"OLS of {fit['target']} on {fit['rows_used']} complete rows ({pre['rows_dropped']} rows dropped for "
                f"missing values; no imputation)" + (f". {refused}" if refused else "") + ".",
                [{"path": f"{path}.G1", "value": fit["G1"]}, {"path": f"{path}.preprocessing", "value": pre}],
                fits["uncertainty"], "rule:fits-v1", rule="fit_G1", columns=cols)
        finding(f"fits-{i}-G2", "observation",
                f"Fit {fit['name']} coefficients, in stored units: {terms(fit)}. {SE_SENTENCE}",
                [{"path": f"{path}.G2", "value": fit["G2"]}], fits["uncertainty"], "rule:fits-v1", rule="fit_G2", columns=cols)
        g7 = fit["G7"]
        if g7["aliased"]:
            text = f"the design is rank deficient; aliased columns dropped: {', '.join(g7['aliased'])}"
        else:
            text = "the design is full rank"
        text += (f"; condition number {g7['condition_number']:g} with columns scaled to unit length "
                 f"({g7['condition_number_stored']:g} in stored units)"
                 + (f", at or above {CONDITION_LIMIT:g}" if g7["condition_number"] >= CONDITION_LIMIT else ""))
        finding(f"fits-{i}-G7", "observation", f"Fit {fit['name']}: {text}. {LIMITS}",
                [{"path": f"{path}.G7", "value": g7}], fits["uncertainty"], "rule:fits-v1", rule="fit_G7", columns=cols)

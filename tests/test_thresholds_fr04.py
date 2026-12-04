"""FR04 item 10: the target-contrast thresholds are configurable within bounds."""
import json

import pytest

from fathom.config import validate_config
from fathom.models import ProfilingResult
from fathom.renderers import md_text, render_html, render_markdown
from fathom.target import summarize_groups
from fathom.thresholds import REGISTRY, validate

CS = [{'name': 'g', 'effective_type': 'categorical'}, {'name': 'y', 'effective_type': 'categorical'}]
NUM = [{'name': 'g', 'effective_type': 'categorical'}, {'name': 'y', 'effective_type': 'numeric'}]
# A 20-point rate gap: group A is 60% yes, group B 40% yes.
RATE_ROWS = [['A', 'yes']] * 6 + [['A', 'no']] * 4 + [['B', 'yes']] * 4 + [['B', 'no']] * 6


def rate_marks(rows, thresholds=None):
    s = summarize_groups(rows, CS, 0, 1, thresholds)
    return [g['value'] for g in s['groups'] if any(c['measure'].startswith('rate') for c in g['contrasts'])]


def test_defaults_are_the_recorded_rules():
    assert validate(None) == {'target_mean_gap_sd': 1.0, 'target_rate_gap': 0.3}
    assert validate_config({})['thresholds'] == validate(None)


@pytest.mark.parametrize('name', sorted(REGISTRY))
def test_values_outside_bounds_are_refused_not_clamped(name):
    default, low, high = REGISTRY[name][:3]
    for ok in (low, high, default):
        assert validate({name: ok})[name] == ok
    for bad in (low / 2, high + 1, 0, -1, float('nan'), float('inf'), True, '0.3', None):
        with pytest.raises(ValueError, match=f'thresholds.{name} must be a number from'):
            validate_config({'thresholds': {name: bad}})


def test_unknown_names_and_non_mappings_are_refused():
    for bad in ({'skew': 1}, [0.3], 'x'):
        with pytest.raises(ValueError, match='thresholds must be a mapping with keys'):
            validate_config({'thresholds': bad})


def test_lower_rate_gap_marks_a_contrast_the_default_does_not():
    # Violating fixture: a 20-point gap marks once the threshold is below it.
    assert rate_marks(RATE_ROWS) == []
    assert rate_marks(RATE_ROWS, validate({'target_rate_gap': 0.15})) == ['A', 'B']
    s = summarize_groups(RATE_ROWS, CS, 0, 1, validate({'target_rate_gap': 0.15}))
    basis = {c['basis'] for g in s['groups'] for c in g['contrasts']}
    assert basis == {'absolute gap >=15 percentage points'}
    gate = next(x for x in s['groups'][0]['gates'] if x['measure'] == 'rate: yes')
    assert gate['threshold'] == 0.15 and gate['marked'] is True
    # Clean decoy: raising it never adds a mark.
    assert rate_marks(RATE_ROWS, validate({'target_rate_gap': 0.5})) == []


def test_mean_gap_scales_with_the_sd_multiple():
    rows = [['A', '0']] * 10 + [['B', '1']] * 10 + [['C', '10']] * 10
    marked = lambda t: [g['value'] for g in summarize_groups(rows, NUM, 0, 1, t)['groups'] if g['contrasts']]
    # Overall population SD is about 4.5; group gaps to the rest are 5.5 (A), 4 (B), 9.5 (C).
    assert marked(None) == ['A', 'C']
    assert marked(validate({'target_mean_gap_sd': 1.5})) == ['C']
    assert marked(validate({'target_mean_gap_sd': 3.0})) == []
    s = summarize_groups(rows, NUM, 0, 1, validate({'target_mean_gap_sd': 0.5}))
    assert [g['value'] for g in s['groups'] if g['contrasts']] == ['A', 'B', 'C']
    assert {c['basis'] for g in s['groups'] for c in g['contrasts']} == {'gap >= 0.5 x overall population SD'}
    # The recorded gate carries the scaled threshold and the mark.
    gates = {g['value']: next(x for x in g['gates'] if x['measure'] == 'mean') for g in s['groups']}
    sd = summarize_groups(rows, NUM, 0, 1)['groups'][0]['gates'][0]['threshold']
    assert all(x['threshold'] == pytest.approx(sd * 0.5) for x in gates.values())
    assert [v for v, x in gates.items() if x['marked']] == ['A', 'B', 'C']
    high = summarize_groups(rows, NUM, 0, 1, validate({'target_mean_gap_sd': 1.5}))['groups']
    assert [g['value'] for g in high if g['gates'][0]['marked']] == ['C']
    assert high[0]['gates'][0]['threshold'] == pytest.approx(sd * 1.5)


def csv_text():
    return 'g,y\n' + ''.join(f'{g},{y}\n' for g, y in RATE_ROWS * 3)


def test_report_discloses_a_changed_threshold(make_profile):
    d = make_profile(csv_text(), {'target': 'y', 'thresholds': {'target_rate_gap': 0.15}}).document
    rows = {r['name']: r for r in d['target_analysis']['thresholds']}
    assert rows['target_rate_gap'] == {**rows['target_rate_gap'], 'value': 0.15, 'default': 0.3, 'bounds': [0.05, 0.95], 'status': 'nondefault'}
    assert rows['target_mean_gap_sd']['status'] == 'default'
    note = 'Contrast thresholds differ from their defaults: target_rate_gap 0.15 (default 0.3).'
    assert d['target_analysis']['contrast_rule'] == note
    assert any(f.get('rule') == 'target_group_contrast' for f in d['findings'])
    assert note in render_html(ProfilingResult(d))
    assert md_text(note) in render_markdown(ProfilingResult(d))


def test_default_run_adds_nothing_and_marks_nothing_here(make_profile):
    # A default run adds no fields (default compatibility; see the saved-artifact comparison at the end of this file).
    d = make_profile(csv_text(), {'target': 'y'}).document
    assert 'contrast_rule' not in d['target_analysis'] and 'thresholds' not in d['target_analysis']
    assert not any(f.get('rule') == 'target_group_contrast' for f in d['findings'])
    assert 'Contrast thresholds' not in render_html(ProfilingResult(d))
    # Declaring the default value is not a change.
    same = make_profile(csv_text(), {'target': 'y', 'thresholds': {'target_rate_gap': 0.3}}).document
    assert 'contrast_rule' not in same['target_analysis']


def test_output_is_byte_identical_across_runs(make_profile):
    cfg = {'target': 'y', 'thresholds': {'target_rate_gap': 0.2, 'target_mean_gap_sd': 2}}
    a, b = (make_profile(csv_text(), cfg).document for _ in range(2))
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    for render in (render_html, render_markdown):
        assert render(ProfilingResult(a)).encode() == render(ProfilingResult(b)).encode()


def test_missing_share_gap_follows_the_rate_threshold():
    # Group A is missing 50% of y, group B 25%: a 25-point gap.
    rows = [['A', '']] * 4 + [['A', '1']] * 4 + [['B', '']] * 2 + [['B', '2']] * 6
    def missing(t):
        s = summarize_groups(rows, NUM, 0, 1, t)
        gates = {g['value']: next(x for x in g['gates'] if x['measure'] == 'missing share') for g in s['groups']}
        marked = [g['value'] for g in s['groups'] if any(c['measure'] == 'missing share' for c in g['contrasts'])]
        return gates, marked
    gates, marked = missing(None)
    assert marked == [] and gates['A']['threshold'] == 0.3 and gates['A']['gap'] == 0.25
    gates, marked = missing(validate({'target_rate_gap': 0.2}))
    assert marked == ['A', 'B'] and gates['A']['threshold'] == 0.2 and gates['A']['marked'] is True


@pytest.mark.parametrize('name', sorted(REGISTRY))
@pytest.mark.parametrize('end', [1, 2])
def test_analysis_runs_at_each_bound(make_profile, name, end):
    value = REGISTRY[name][end]
    d = make_profile(csv_text(), {'target': 'y', 'thresholds': {name: value}}).document
    ta = d['target_analysis']
    assert ta['status'] == 'active' and ta['groups']
    row = next(r for r in ta['thresholds'] if r['name'] == name)
    assert row['value'] == value and row['status'] == 'nondefault'
    assert render_html(ProfilingResult(d)) and render_markdown(ProfilingResult(d))


def test_pdf_states_a_changed_threshold(make_profile):
    import importlib.util
    from fathom.exports import export_bundle
    p = make_profile(csv_text(), {'target': 'y', 'thresholds': {'target_rate_gap': 0.15}})
    files, status = export_bundle(p, ['pdf'])
    if importlib.util.find_spec('reportlab') is None:
        # Optional dependency absent: the export degrades, it doesn't crash (DG-RF).
        assert files == {} and status['formats']['pdf']['status'] == 'unavailable'
        return
    assert status['formats']['pdf']['status'] == 'written'
    pdf = files['report.pdf']  # line-wrapped PDF text runs; parentheses are escaped
    assert b'Contrast thresholds differ from their defaults: ' in pdf
    i = pdf.index(b'(target_rate_gap ) Tj')
    assert b'(0.15) Tj' in pdf[i:i + 120] and b'\\(default 0.3' in pdf[i:i + 120]
    plain, _ = export_bundle(make_profile(csv_text(), {'target': 'y'}), ['pdf'])
    assert b'Contrast thresholds' not in plain['report.pdf']


def test_configure_page_names_the_keys_and_says_they_change_which_contrasts_qualify():
    from fathom.configure import FIXED_RULES
    rules = {r['name']: r['rule'] for r in FIXED_RULES}
    assert rules['Target group contrast (rates, missing share)'].startswith('default: ')
    assert 'thresholds.target_rate_gap in YAML (0.05 to 0.95, default 0.3)' in rules['Target group contrast (rates, missing share)']
    assert 'thresholds.target_mean_gap_sd in YAML (0.1 to 3, default 1)' in rules['Target group contrast (numeric)']
    import inspect, fathom.configure as c
    src = inspect.getsource(c.render_page)
    assert 'changing one changes which contrasts qualify' in src and 'none can suppress' not in src


def gates_by(s, kind):
    """(group, measure) -> (threshold, marked) for gates of one kind."""
    return {(g['value'], x['measure']): (x.get('threshold'), x.get('marked'))
            for g in s['groups'] for x in g['gates'] if (x['measure'] == 'mean') == (kind == 'mean')}


def test_each_threshold_leaves_the_other_rules_unchanged():
    # A numeric target with missing cells has both a mean gate and a missing-share gate.
    rows = ([['A', '0']] * 6 + [['A', '']] * 4 + [['B', '1']] * 8 + [['B', '']] * 2
            + [['C', '10']] * 9 + [['C', '']] * 1)
    base = summarize_groups(rows, NUM, 0, 1)
    mean = summarize_groups(rows, NUM, 0, 1, validate({'target_mean_gap_sd': 0.5}))
    rate = summarize_groups(rows, NUM, 0, 1, validate({'target_rate_gap': 0.1}))
    # Changing the mean threshold changes mean gates but not missing-share gates.
    assert gates_by(mean, 'mean') != gates_by(base, 'mean')
    assert gates_by(mean, 'rate') == gates_by(base, 'rate')
    # Changing the rate threshold changes missing-share gates but not mean gates.
    assert gates_by(rate, 'rate') != gates_by(base, 'rate')
    assert gates_by(rate, 'mean') == gates_by(base, 'mean')
    # And for a categorical target, the mean threshold changes nothing at all.
    assert summarize_groups(RATE_ROWS, CS, 0, 1, validate({'target_mean_gap_sd': 3.0})) == summarize_groups(RATE_ROWS, CS, 0, 1)


@pytest.mark.parametrize('value', [REGISTRY['target_mean_gap_sd'][1], REGISTRY['target_mean_gap_sd'][2]])
def test_numeric_target_runs_at_each_mean_gap_bound(make_profile, value):
    text = 'g,y\n' + ''.join(f'{g},{y}\n' for g, y in [['A', '0']] * 10 + [['B', '1']] * 10 + [['C', '10']] * 10)
    d = make_profile(text, {'target': 'y', 'thresholds': {'target_mean_gap_sd': value}}).document
    ta = d['target_analysis']
    assert ta['status'] == 'active'
    gates = [x for s in ta['groups'] for g in s['groups'] for x in g['gates'] if x['measure'] == 'mean']
    assert gates and all(x['status'] == 'computed' for x in gates)
    # 0.1 marks every group (gaps 4 to 9.5 against about 0.45); 3 marks none (against about 13.5).
    assert [x['marked'] for x in gates] == ([True] * 3 if value == 0.1 else [False] * 3)
    assert next(r for r in ta['thresholds'] if r['name'] == 'target_mean_gap_sd')['value'] == value
    assert render_html(ProfilingResult(d)) and render_markdown(ProfilingResult(d))


@pytest.mark.parametrize('target', ['y', 'label'])
def test_default_run_matches_the_artifact_main_produced_before_this_change(target):
    """Default compatibility with a target active: main at 111620a (before #97) wrote these artifacts
    from tests/fixtures/thresholds/target.csv with only `target` declared; mean, rate and
    missing-share contrasts are all marked in them."""
    from pathlib import Path
    from fathom.connectors import CSVConnector
    from fathom.profiler import profile
    here = Path(__file__).parent / 'fixtures' / 'thresholds'
    saved = json.loads((here / f'target-{target}.main-111620a.json').read_text())
    now = json.loads(profile(CSVConnector(here / 'target.csv').load(), {'target': target}).to_json())
    assert sum(len(g['contrasts']) for s in saved['target_analysis']['groups'] for g in s['groups'])
    for doc in (saved, now):
        doc['source'].pop('origin')
    assert now == saved

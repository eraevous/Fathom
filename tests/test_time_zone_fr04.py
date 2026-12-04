"""FR04 item 8: read a written zone; otherwise suggest one from named provenance, never apply it."""
import csv
import io
import json

from fathom.renderers import render_html, render_markdown
from fathom.models import ProfilingResult


def csv_text(names, rows):
    f = io.StringIO(); w = csv.writer(f); w.writerow(names); w.writerows(rows); return f.getvalue()


STAMPS = ['2024-03-0%d 0%d:15:00' % (d, d) for d in range(1, 8)]


def zone_findings(doc):
    return [f for f in doc['findings'] if f.get('rule') == 'time_zone_suggestion']


def intraday(doc, name='at'):
    return next(c for c in doc['columns'] if c['name'] == name)['univariate']['statistics']['intraday']


def test_suggests_zone_named_in_provenance_and_does_not_apply_it(make_profile):
    doc = make_profile(csv_text(['at', 'n'], [[s, i] for i, s in enumerate(STAMPS)]),
                       {'context': {'source': 'Export from the depot log, clocks in America/Chicago'}}).document
    [f] = [f for f in zone_findings(doc) if f['kind'] == 'question']
    assert 'Suggested zone: America/Chicago, from America/Chicago (context.source)' in f['message']
    assert 'not applied' in f['message'] and 'no time zone or UTC offset is written' in f['message']
    z = intraday(doc)['zone_suggestion']
    assert z == {'zone': 'America/Chicago', 'candidates': [{'zone': 'America/Chicago', 'from': 'context.source'}], 'applied': False}
    # Nothing converted: the clocks stay naive and as written.
    assert [b['basis'] for b in intraday(doc)['bases']] == ['naive']
    assert intraday(doc)['bases'][0]['earliest'] == '01:15:00'
    assert any(f.get('rule') == 'time_zone_suggestion' and f['kind'] == 'action' for f in doc['findings'])


def test_suggests_zone_from_a_single_valued_zone_column(make_profile):
    doc = make_profile(csv_text(['at', 'tz'], [[s, 'Europe/Berlin'] for s in STAMPS])).document
    [f] = [f for f in zone_findings(doc) if f['kind'] == 'question']
    assert 'Suggested zone: Europe/Berlin, from Europe/Berlin (column tz)' in f['message']
    assert intraday(doc)['zone_suggestion']['zone'] == 'Europe/Berlin'


def test_disagreeing_evidence_suggests_nothing_and_lists_both(make_profile):
    doc = make_profile(csv_text(['at', 'tz'], [[s, 'Europe/Berlin'] for s in STAMPS]),
                       {'context': {'source': 'clocks in UTC'}}).document
    [f] = [f for f in zone_findings(doc) if f['kind'] == 'question']
    assert 'more than one zone (UTC (context.source), Europe/Berlin (column tz)), so none is suggested' in f['message']
    z = intraday(doc)['zone_suggestion']
    assert z['zone'] is None and z['applied'] is False and len(z['candidates']) == 2
    assert 'not checked against a zone database' in f['message']


def test_report_shows_the_suggestion_label(make_profile):
    result = make_profile(csv_text(['at'], [[s] for s in STAMPS]), {'context': {'source': 'Pacific/Auckland site'}})
    for text in (render_html(ProfilingResult(result.document)), render_markdown(ProfilingResult(result.document))):
        assert 'Suggested zone: Pacific/Auckland' in text and 'not applied' in text


def test_decoys_no_finding(make_profile):
    # Written offsets are read, so nothing is suggested even when provenance names a zone.
    written = make_profile(csv_text(['at'], [[s + '+01:00'] for s in STAMPS]), {'context': {'source': 'Europe/Berlin'}}).document
    assert not zone_findings(written) and 'zone_suggestion' not in intraday(written)
    assert [b['basis'] for b in intraday(written)['bases']] == ['+01:00']
    # Naive clocks with no named zone anywhere: nothing to offer.
    bare = make_profile(csv_text(['at', 'city'], [[s, 'Chicago'] for s in STAMPS]), {'context': {'source': 'depot log'}}).document
    assert not zone_findings(bare) and 'zone_suggestion' not in intraday(bare)
    # A zone column with several zones is per-row data, not one suggestion; date-only columns have no clock.
    several = make_profile(csv_text(['at', 'tz'], [[s, z] for s, z in zip(STAMPS, ['Europe/Berlin', 'Asia/Tokyo'] * 4)])).document
    assert not zone_findings(several)
    dates = make_profile(csv_text(['day'], [['2024-03-0%d' % d] for d in range(1, 8)]), {'context': {'source': 'America/Chicago'}}).document
    assert not zone_findings(dates)
    # Look-alikes are not zone names.
    lookalike = make_profile(csv_text(['at'], [[s] for s in STAMPS]), {'context': {'source': 'see docs/America and UTCX feed'}}).document
    assert not zone_findings(lookalike)


def test_output_is_byte_identical_across_runs(make_profile):
    text = csv_text(['at', 'tz'], [[s, 'Europe/Berlin'] for s in STAMPS])
    a = make_profile(text, {'context': {'source': 'UTC'}}).document
    b = make_profile(text, {'context': {'source': 'UTC'}}).document
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    for render in (render_html, render_markdown):
        assert render(ProfilingResult(a)).encode() == render(ProfilingResult(b)).encode()


def test_suggestion_leaves_temporal_statistics_unchanged(make_profile):
    text = csv_text(['at'], [[s] for s in STAMPS])
    plain = make_profile(text).document
    told = make_profile(text, {'context': {'source': 'America/Chicago'}}).document
    col = lambda d: next(c for c in d['columns'] if c['name'] == 'at')
    a, b = col(plain)['univariate']['statistics'], col(told)['univariate']['statistics']
    assert b['intraday'].pop('zone_suggestion')['zone'] == 'America/Chicago'
    assert a == b and col(plain)['univariate']['charts'] == col(told)['univariate']['charts']


def test_mixed_written_and_naive_clocks_get_no_suggestion(make_profile):
    rows = [[s + ('+01:00' if i % 2 else '')] for i, s in enumerate(STAMPS)]
    doc = make_profile(csv_text(['at'], rows), {'context': {'source': 'Europe/Berlin'}}).document
    assert not zone_findings(doc) and 'zone_suggestion' not in intraday(doc)
    assert any(f.get('rule') == 'temporal_clock_bases' for f in doc['findings'])


def test_z_suffix_is_read_and_time_only_naive_clocks_get_a_suggestion(make_profile):
    zulu = make_profile(csv_text(['at'], [[s.replace(' ', 'T') + 'Z'] for s in STAMPS]), {'context': {'source': 'UTC'}}).document
    assert not zone_findings(zulu) and [b['basis'] for b in intraday(zulu)['bases']] == ['+00:00']
    times = make_profile(csv_text(['at'], [['0%d:15' % h] for h in range(1, 8)]), {'context': {'source': 'Asia/Tokyo'}}).document
    [f] = [f for f in zone_findings(times) if f['kind'] == 'question']
    assert 'Suggested zone: Asia/Tokyo' in f['message'] and 'not checked against a zone database' in f['message']


def test_repeated_evidence_missing_cells_and_token_boundaries(make_profile):
    # The same zone in the source twice and in a column with blanks: one suggestion, both sources listed once.
    rows = [[s, '' if i % 3 == 0 else 'Europe/Berlin'] for i, s in enumerate(STAMPS)]
    doc = make_profile(csv_text(['at', 'tz'], rows), {'context': {'source': 'Europe/Berlin clocks; Europe/Berlin office'}}).document
    z = intraday(doc)['zone_suggestion']
    assert z['zone'] == 'Europe/Berlin' and z['candidates'] == [{'zone': 'Europe/Berlin', 'from': 'context.source'}, {'zone': 'Europe/Berlin', 'from': 'column tz'}]
    # Malformed or embedded tokens are not names.
    for source in ('Europe/', 'xEurope/Berlin', 'Europe/Berlin/x/y', 'UTC+1', 'UTC-1', 'UTC+01:00', 'UTC-0530', 'path/Europe/Berlin', 'Mars/Olympus'):
        bad = make_profile(csv_text(['at'], [[s] for s in STAMPS]), {'context': {'source': source}}).document
        assert not zone_findings(bad), source

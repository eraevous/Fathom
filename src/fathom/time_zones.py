"""Suggest a time zone for written local clocks; never apply one (HO-FTH-20261202-FR04 item 8).

A written UTC offset or Z is read where the value carries it (temporal_formats). When every clock in a
column is naive, the only evidence Fathom uses for a suggestion is a zone *named* in the human-written
provenance (context.source) or a column whose every nonmissing value names the same zone. Names are
matched by shape (IANA Area/Location, or UTC); no zone database is consulted and nothing is converted.
"""
import re

AREAS = ('Africa', 'America', 'Antarctica', 'Arctic', 'Asia', 'Atlantic', 'Australia', 'Europe', 'Indian', 'Pacific', 'Etc')
NAME = r'(?:(?:' + '|'.join(AREAS) + r')/[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z][A-Za-z0-9_+\-]*)?|UTC)'
WHOLE = re.compile(r'\A' + NAME + r'\Z')
INSIDE = re.compile(r'(?<![A-Za-z0-9_/])' + NAME + r'(?![A-Za-z0-9_/]|[+-]\d)')


def zone_columns(columns, raw_rows):
    """Columns whose nonmissing values all name one zone: {column name: zone}.

    A column naming several zones is per-row evidence; reporting it per row is not in this slice.
    """
    found = {}
    for i, col in enumerate(columns):
        if col.get('effective_type') in {'numeric', 'latitude', 'longitude', 'temporal'}:
            continue
        values = {v.strip() for v in (r[i] for r in raw_rows) if isinstance(v, str) and v.strip()}
        if len(values) == 1 and WHOLE.match(next(iter(values))):
            found[col['name']] = next(iter(values))
    return found


def suggestion(source, zone_cols):
    """One suggested zone with its evidence, or None with the candidates when the evidence disagrees."""
    candidates = [{'zone': z, 'from': 'context.source'} for z in dict.fromkeys(INSIDE.findall(source or ''))]
    candidates += [{'zone': z, 'from': 'column ' + name} for name, z in sorted(zone_cols.items())]
    zones = sorted({c['zone'] for c in candidates})
    return {'zone': zones[0] if len(zones) == 1 else None, 'candidates': candidates, 'applied': False}

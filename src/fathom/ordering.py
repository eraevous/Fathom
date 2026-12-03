"""Reader order for level labels (HO-FTH-20261202-FR04 item 3).

A run of digits inside a label sorts as one whole number, so ``test_21`` comes before ``test_102``.
Identifier-like columns keep plain text order: their digits are codes, not quantities.
"""
import re

_RUN = re.compile(r"(\d+)")


def natural_key(value):
    """Sort key: text parts compare as text, digit runs as whole numbers; the raw text breaks ties."""
    text = str(value)
    parts = _RUN.split(text)
    return [(0, int(p), "") if i % 2 else (1, 0, p) for i, p in enumerate(parts)], text


def level_key(identifier=False):
    """Key for a column's levels: plain text order for identifier-like columns, natural order otherwise."""
    return str if identifier else natural_key

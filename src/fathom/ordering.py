"""Reader order for level labels (HO-FTH-20261202-FR04 item 3).

A run of digits inside a label sorts as one whole number, so ``test_21`` comes before ``test_102``.
Identifier-like columns keep plain text order: their digits are codes, not quantities.
"""
import re
import unicodedata

_RUN = re.compile(r"(\d+)")


def natural_key(value):
    """Sort key: text parts compare as text, digit runs as whole numbers; the raw text breaks ties.

    A digit run compares by its length without leading zeros, then by its digits: the same order as
    its integer value, with no int() conversion, so a run of any length can't hit Python's
    integer-string limit. ``\\d`` matches any Unicode decimal digit, so each is read as its ASCII
    value first (``٠٢`` is 2).
    """
    text = str(value)
    parts = _RUN.split(text)
    return [_number(p) if i % 2 else (1, 0, p) for i, p in enumerate(parts)], text


def _number(run):
    digits = "".join(str(unicodedata.decimal(c)) for c in run).lstrip("0")
    return (0, len(digits), digits)


def level_key(identifier=False):
    """Key for a column's levels: plain text order for identifier-like columns, natural order otherwise."""
    return str if identifier else natural_key

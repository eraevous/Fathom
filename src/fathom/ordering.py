"""Reader order for level labels (HO-FTH-20261202-FR04 items 2 and 3).

A run of digits inside a label sorts as one whole number, so ``test_21`` comes before ``test_102`` (item 3).
Identifier-like columns keep plain text order: their digits are codes, not quantities.
A column with a declared order (``columns.<c>.order``, item 2) sorts its levels in that order; levels the
declaration doesn't list come after it, in the column's usual order. Fathom never infers an order.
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


def level_key(identifier=False, order=None):
    """Key for a column's levels: declared order first if any, then plain text for identifier-like columns, natural order otherwise."""
    base = str if identifier else natural_key
    if not order:
        return base
    rank = {level: i for i, level in enumerate(order)}
    return lambda value: (rank.get(str(value), len(rank)), base(value))


def column_level_key(column):
    """``level_key`` for a profiled column record: its declared order and its identifier role."""
    from .identifiers import is_identifier
    declared = (column.get("order") or {}).get("value")
    return level_key(is_identifier(column), declared)

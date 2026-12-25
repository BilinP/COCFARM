"""Is this the same account? Names and Supercell IDs compared the way OCR
misreads them, for :mod:`farmbot.accounts`.

A name is read a little differently from one look to the next: 0 and O, 1,
l and I, a dot or a space missed. A digit read as another digit isn't one of
those, and many people number their accounts ("Ava 1", "Ava 2"), so names a
digit apart always stay two."""

from __future__ import annotations

import re
import unicodedata

SAME, MARKS, LOOKS, OTHER = 3, 2, 1, 0  # how alike two names read: see names_alike

# Each digit made the letter it looks like, no two digits the same one.
_LOOKS = str.maketrans({"0": "o", "1": "i", "l": "i", "|": "i", "!": "i", "2": "z", "5": "s", "8": "b", "9": "g"})
_PAIRS = (("rn", "m"), ("vv", "w"))
_NUMBER = re.compile(r" \d+$")  # what a name already taken gets: "Ava 2"

KEY_PIECE = 4  # a Supercell ID read in part: at least this many of its letters


def _plain(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def _folded(text: str) -> str:
    text = text.translate(_LOOKS)
    for pair, one in _PAIRS:
        text = text.replace(pair, one)
    return text


def names_alike(a: str, b: str) -> int:
    """How alike two names read: SAME (spaces and case aside), MARKS (dots
    and such aside), LOOKS (with letters OCR mixes up made one), else OTHER."""
    a, b = _plain(a), _plain(b)
    if not a or not b:
        return OTHER
    if a == b:
        return SAME
    a, b = _folded(a), _folded(b)
    marks_a, marks_b = re.sub(r"[\W_]+", "", a), re.sub(r"[\W_]+", "", b)
    if not marks_a or marks_a != marks_b:
        return OTHER
    return LOOKS if a == b else MARKS


def without_number(name: str) -> str:
    """"Ava 2" as "Ava": the name a numbered profile was made for (or an
    account really called that: never enough by itself)."""
    return _NUMBER.sub("", name)


def keys_alike(a: str, b: str) -> bool:
    """Two Supercell IDs (as accounts.supercell_key) may be one, read
    differently: letters mixed up, one letter missed, or only a piece of it
    read. Never when it's a digit that differs or is missing."""
    if not a or not b:
        return False
    if _folded(a) == _folded(b):
        return True
    short, long = sorted((a, b), key=len)
    if len(long) == len(short) + 1 and len(short) > KEY_PIECE:
        for i, letter in enumerate(long):
            if long[:i] + long[i + 1:] == short:
                return letter.isalpha() and letter not in "io"  # (0 and 1 are kept as o and i)
    if len(short) >= KEY_PIECE and len(long) >= len(short) + 3 and (long.startswith(short) or long.endswith(short)):
        rest = long.removeprefix(short) if long.startswith(short) else long.removesuffix(short)
        return rest.isalpha() and bool(rest.strip("io"))
    return False

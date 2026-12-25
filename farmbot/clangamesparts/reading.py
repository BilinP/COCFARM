"""What's written on the board and in the note after a battle."""

from __future__ import annotations

import difflib
import re

import numpy as np

from farmbot.clangamesparts.timings import LOOK_POLL
from farmbot.game import Game, T
from farmbot.geometry import Rect


def _ocr(image: np.ndarray, zoom: float) -> list[str]:
    from farmbot import redact

    return [text for _, text in (redact.read_text(image, zoom) or [])]


MOST_NEEDED = 50_000_000  # the most a challenge (or the score) counts to: loot goes into the millions


def _fraction(lines: list[str]) -> tuple[int, int] | None:
    for line in lines:
        found = re.search(r"(\d[\d,. ]*)\s*/\s*(\d[\d,. ]*)", line)
        if found:
            a, b = (int(re.sub(r"\D", "", g)) for g in found.groups())
            if 0 < b <= MOST_NEEDED and a <= b:
                return a, b
    return None


# Digit pictures in the bars' typeface, and the "/" (in the first). The OCR leaves out a text as short as "1/2".
FRACTION_FONTS = ("fonts/request", "fonts/army", "fonts/count", "fonts/capital_count")
FRACTION_LIKENESS = 0.7  # each character's, at least (right ones: 0.79 and up)


def _glyph_fraction(part: np.ndarray, vision) -> tuple[int, int] | None:
    """The bar's "8/10" by the pictures of its digits, or None if any
    character is in doubt."""
    from farmbot import text

    glyphs = []
    for name in FRACTION_FONTS:
        try:
            glyphs += vision.font(name).glyphs
        except (FileNotFoundError, ValueError):
            continue
    if not glyphs:
        return None
    font = text.Font(glyphs)
    said = ""
    for _, mask in text._split_joined(text.pieces(part, Rect(0, 0, part.shape[1], part.shape[0]))):
        char, likeness = font.classify(mask)
        if likeness < FRACTION_LIKENESS:
            return None
        said += "/" if char == "slash" else char
    return _fraction([said]) if re.fullmatch(r"\d+/\d+", said) else None


# The note the home village shows for a few seconds after a battle that
# helped the challenge going (bottom right): "Challenge Progress" over its
# bar, "Completed!" on it once it's done (with "New Challenge" under it).
NOTE_WAIT = 2.0  # s after Return Home: the note slides in within ~1 s (and stays ~3 s)
NOTE_SETTLE = 0.4  # s: it slides in
NOTE_BAR = (-130, 6, 242, 30)  # its bar, from the title's middle: x, y, w, h


def _completed(lines: list[str]) -> bool:
    """ "Completed!" as read ("C0Mp1ete!")."""
    for line in lines:
        plain = re.sub(r"[^a-z]", "", line.lower().replace("0", "o").replace("1", "l"))
        if "complet" in plain or "mplete" in plain or (
                plain and difflib.SequenceMatcher(None, plain, "completed").ratio() >= 0.7):
            return True
    return False


def catch_note(game: Game, wait: float = NOTE_WAIT) -> np.ndarray | None:
    """Right after Return Home: the challenge's note, if one comes (it
    shows only a few seconds, when a challenge is completed): its bar,
    cut out to be read later (:func:`note_says`); ``None`` if none came."""
    if not game.has(T.CG_NOTE):
        return None
    deadline = game.clock() + wait
    while True:
        game.refresh()
        if game.find(T.CG_NOTE) is not None:
            break
        if game.clock() >= deadline:
            return None
        game.wait(LOOK_POLL, exact=True)
    game.wait(NOTE_SETTLE, exact=True)
    game.refresh()
    title = game.find(T.CG_NOTE)
    if title is None:
        return np.zeros((0, 0, 3), np.uint8)
    x, y, w, h = NOTE_BAR
    return game.screen[max(0, title.y + y):title.y + y + h, max(0, title.x + x):title.x + x + w].copy()

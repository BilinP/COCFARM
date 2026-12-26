"""Enemy buildings on a battle's base, from pictures the user taught.

Buildings change with every level and skin: each is a folder of pictures
(``buildings/air_defense/<level>.png``), cut in the Pictures tool from a
base kept in ``screens/bases`` (every war and ranked battle keeps its base
there). The Air Defense's ship with the bot; a user adds more, or others,
the same way.
With no picture of a building, it's simply never found, and the attack
plays as it would without it.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import numpy as np

from farmbot.geometry import Point

if TYPE_CHECKING:
    from farmbot.vision import Vision

log = logging.getLogger(__name__)

LIKENESS = 0.8  # a building's picture against the base: lower, and other buildings pass for it
# An Air Defense's launcher turns and its level changes its colours, so no one
# cut of it fits the next closely. The pictures that ship (m1-m24) are each the
# average of many Air Defenses that look alike: what is the building's stays,
# what stood behind it fades. On 60 bases kept aside, marked by eye: 213 of 222
# found and nothing else (21 single cuts at 0.65: 156). m13-m21 (24 Dec) are kinds
# only the bases fought live had (dark green, blue-striped, grey, red): on 45 of
# those none came from, 169 found, not 76. m22-m24 (25 Dec): yellow
# and black on red, and the blue ones with open tubes; on 50 newer bases 191 of
# 202 found, not 179 (66 of 72, not 62, on the 18 that no search began from), and nothing else. Walls and trees reach 0.6.
AIR_DEFENSE_LIKENESS = 0.62
# An Air Sweeper (m1-m8, averages too): its barrel turns, its drum stays the same. On 100 bases kept aside, marked by
# eye: 157 of 172 found and nothing else; most of the rest stand partly behind something. The lowest levels'
# (a dark drum, a blue barrel) are often missed. The likest other thing, a Dark Spell Factory, reached 0.66 once.
AIR_SWEEPER_LIKENESS = 0.65
# A Wizard Tower (m1-m17, averages, one or more per level): it doesn't turn, so they fit closely. On 50 bases kept
# aside, marked by eye: 212 of 227 found and nothing else, nor on the 651 they were cut from. Off the base a snowy
# tree or a rock passed for one 12 times there: ``zapspot`` takes only what stands on it.
WIZARD_TOWER_LIKENESS = 0.72
APART = 0.6  # matches nearer than this share of the picture's size are the same building


def find(vision: Vision, screen: np.ndarray, name: str, threshold: float = LIKENESS) -> list[Point]:
    """Where the building ``name`` (a picture folder) stands on ``screen``,
    one point per building, best match first. [] if none, or no picture."""
    if screen is None or not vision.library.has(name):
        return []
    found: list[tuple[float, Point, int]] = []
    for match in sorted(vision.find_all(screen, name, threshold), key=lambda m: -m.score):
        reach = APART * max(match.w, match.h)
        if all(abs(match.x - x) > reach or abs(match.y - y) > reach for _, (x, y), _ in found):
            found.append((match.score, (match.x, match.y), max(match.w, match.h)))
    if found:
        log.info("Found %d %s: %s", len(found), name.split("/")[-1].replace("_", " "),
                 ", ".join(f"{p}" for _, p, _ in found))
    return [p for _, p, _ in found]

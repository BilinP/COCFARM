"""Dark Elixir Drills and Storages on an enemy base, from their pictures.

As with the strong defenses (``commander.find_targets``), each building is a
folder of pictures (``buildings/dark_elixir_drill/<level>.png``), one look
each, looked for inside the base's outline only: off it, a dark rock or tree
can pass for one. With no picture of a building, it's simply never found.
"""

from __future__ import annotations

import itertools
import logging
import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import cv2
import numpy as np

from farmbot import lootspots
from farmbot.game import T
from farmbot.geometry import Point, Rect
from farmbot.vision import match_template

if TYPE_CHECKING:
    from farmbot.vision import Vision

log = logging.getLogger(__name__)

DRILL, STORAGE = "drill", "storage"
FOLDERS = {STORAGE: T.DARK_STORAGE, DRILL: T.DARK_DRILL}
MOST = {STORAGE: 1, DRILL: 3}  # how many a base has at most, at any Town Hall
# A building's picture against the base: for each kind the lowest with at least 98% of the
# matches right on the bases the pictures come from (tests/measure_dark.py, the "cut" half),
# each base scored without its own pictures. Lower, storages are taken for much else.
LIKENESS = {DRILL: 0.50, STORAGE: 0.66}
LOOK_FOR = 1.5  # seconds at most for all the pictures: a battle is waiting, and a PC may be slow
SAME_SPOT = 20  # px: matches nearer than this are one building, whichever kind they took it for


@dataclass(frozen=True)
class Found:
    kind: str  # DRILL or STORAGE
    at: Point  # the building's middle
    score: float  # how like its picture it looks


def find(vision: Vision, screen: np.ndarray, outline: list[Point], clock=time.monotonic) -> list[Found]:
    """The drills and storages inside the base whose deploy points are
    ``outline``, the likeliest first: the surest storage and the 3 surest
    drills at most. Out of time, only what was found by then. [] without an
    outline or pictures."""
    if screen is None or len(outline) < 3:
        return []
    box = Rect(*cv2.boundingRect(np.array(outline, np.int32)))  # (no need to search the rest of the screen)
    matches: list[tuple[float, str, Point]] = []
    until = clock() + LOOK_FOR
    kinds = [[(kind, name, picture) for name, picture in vision.library.get(folder)]
             for kind, folder in FOLDERS.items() if vision.library.has(folder)]
    # In turns: out of time, neither kind is the one that's never looked for.
    for kind, name, picture in filter(None, itertools.chain(*itertools.zip_longest(*kinds))):
        if clock() > until:
            log.info("Dark elixir: no time to look for every picture (%s and on)", name)
            break
        matches += [(m.score, kind, m.point) for m in match_template(screen, picture, LIKENESS[kind], box, name)]
    found = surest(matches, lootspots.base_mask(screen.shape, outline))
    if found:
        log.info("Dark elixir: %s", ", ".join(f"{f.kind} at {f.at} ({f.score:.2f})" for f in found))
    return found


def surest(matches: list[tuple[float, str, Point]], inside: np.ndarray) -> list[Found]:
    """What the (score, kind, middle) ``matches`` say is on the base, the
    likeliest first: one building a spot, ``inside`` the base only, and no
    more of a kind than a base has (the rest are something else)."""
    spots: list[Found] = []
    for score, kind, (x, y) in sorted(matches, key=lambda m: -m[0]):
        if inside[y, x] and all(math.dist((x, y), f.at) >= SAME_SPOT for f in spots):
            spots.append(Found(kind, (x, y), score))
    kept = {kind: [f for f in spots if f.kind == kind][:most] for kind, most in MOST.items()}
    return [f for f in spots if f in kept[f.kind]]

"""Dark Elixir Drills and Storages on an enemy base, from their pictures.

As with the strong defenses (``commander.find_targets``), each building is a
folder of pictures (``buildings/dark_elixir_drill/<level>.png``), one look
each, looked for inside the base's outline only: off it, a dark rock or tree
can pass for one. With no picture of a building, it's simply never found.
"""

from __future__ import annotations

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
FOLDERS = {DRILL: T.DARK_DRILL, STORAGE: T.DARK_STORAGE}
LIKENESS = {DRILL: 0.6, STORAGE: 0.6}  # a building's picture against the base (not yet measured)
LOOK_FOR = 1.5  # seconds at most for all the pictures: a battle is waiting, and a PC may be slow
SAME_SPOT = 20  # px: matches nearer than this are one building, whichever kind they took it for


@dataclass(frozen=True)
class Found:
    kind: str  # DRILL or STORAGE
    at: Point  # the building's middle
    score: float  # how like its picture it looks


def find(vision: Vision, screen: np.ndarray, outline: list[Point], clock=time.monotonic) -> list[Found]:
    """The drills and storages inside the base whose deploy points are
    ``outline``, the likeliest first. Out of time, only what was found by
    then. [] without an outline or pictures."""
    if screen is None or len(outline) < 3:
        return []
    box = Rect(*cv2.boundingRect(np.array(outline, np.int32)))  # (no need to search the rest of the screen)
    matches: list[tuple[float, str, Point]] = []
    until = clock() + LOOK_FOR
    pictures = [(kind, name, picture) for kind, folder in FOLDERS.items() if vision.library.has(folder)
                for name, picture in vision.library.get(folder)]
    for kind, name, picture in pictures:
        if clock() > until:
            log.info("Dark elixir: no time to look for every picture (%s and on)", name)
            break
        matches += [(m.score, kind, m.point) for m in match_template(screen, picture, LIKENESS[kind], box, name)]
    inside = lootspots.base_mask(screen.shape, outline)
    found: list[Found] = []
    for score, kind, (x, y) in sorted(matches, key=lambda m: -m[0]):
        if inside[y, x] and all(math.dist((x, y), f.at) >= SAME_SPOT for f in found):
            found.append(Found(kind, (x, y), score))
    if found:
        log.info("Dark elixir: %s", ", ".join(f"{f.kind} at {f.at} ({f.score:.2f})" for f in found))
    return found

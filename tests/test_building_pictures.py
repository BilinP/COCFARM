"""The building pictures that ship: levels that had none are found."""

import cv2
import numpy as np
import pytest

from farmbot import commander, imagefile
from farmbot.buildings import AIR_DEFENSE_LIKENESS, find


@pytest.mark.parametrize("level", ["e2", "e5", "e7"])
def test_the_newest_air_defense_is_found(real_vision, level):
    # Dark with red tips: it had no picture, and most of them were missed. Here a little lighter and blurred.
    picture = real_vision.library.root / "buildings" / "air_defense" / f"{level}.png"
    seen = cv2.GaussianBlur(imagefile.read(str(picture)), (3, 3), 0.6)
    screen = np.full((600, 800, 3), (60, 150, 140), np.uint8)
    screen[300:342, 400:438] = cv2.convertScaleAbs(seen, alpha=0.95, beta=8)
    assert find(real_vision, screen, "buildings/air_defense", AIR_DEFENSE_LIKENESS) == [(419, 321)]


@pytest.mark.parametrize("level", ["d1", "d2", "d3", "d5"])
def test_the_purple_and_orange_scattershot_is_found(real_vision, level):
    likeness = dict(commander.TARGETS["scattershot"])["scattershot"]
    folder = real_vision.library.root / "buildings" / "scattershot"
    seen = cv2.GaussianBlur(imagefile.read(str(folder / f"{level}.png")), (3, 3), 0.6)
    h, w = seen.shape[:2]
    screen = np.full((600, 800, 3), (60, 150, 140), np.uint8)
    screen[300:300 + h, 400:400 + w] = cv2.convertScaleAbs(seen, alpha=0.95, beta=8)
    best = real_vision.find_all(screen, "buildings/scattershot", likeness)[0]
    assert abs(best.x - 400 - w // 2) <= 2 and abs(best.y - 300 - h // 2) <= 2
    assert best.score > 0.8  # (0.58 at best before: over a real base, under the bar)

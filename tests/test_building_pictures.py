"""The building pictures that ship: levels that had none are found."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from farmbot import commander, imagefile
from farmbot.buildings import AIR_DEFENSE_LIKENESS, AIR_SWEEPER_LIKENESS, find
from farmbot.gameparts.names import T
from farmbot.vision import TemplateLibrary, Vision


CUTS = Path(__file__).parent / "building_cuts"  # single buildings cut from bases: none of them ships


@pytest.mark.parametrize("cut", ["13_2", "b12", "c18", "e2", "e5", "e7"])
def test_an_air_defense_is_found_at_any_level(real_vision, cut):
    # (e: the newest level, dark with red tips.) Here a little lighter and blurred.
    picture = CUTS / f"air_defense_{cut}.png"
    seen = cv2.GaussianBlur(imagefile.read(str(picture)), (3, 3), 0.6)
    screen = np.full((600, 800, 3), (60, 150, 140), np.uint8)
    h, w = seen.shape[:2]
    screen[300:300 + h, 400:400 + w] = cv2.convertScaleAbs(seen, alpha=0.95, beta=8)
    found = find(real_vision, screen, "buildings/air_defense", AIR_DEFENSE_LIKENESS)
    assert len(found) == 1 and abs(found[0][0] - 400 - w // 2) <= 3 and abs(found[0][1] - 300 - h // 2) <= 3


@pytest.mark.parametrize("cut", ["left", "down", "right"])
def test_an_air_sweeper_is_found_whichever_way_it_points(real_vision, cut):
    # Here a little lighter and blurred; an Air Defense beside it isn't one.
    seen = cv2.GaussianBlur(imagefile.read(str(CUTS / f"air_sweeper_{cut}.png")), (3, 3), 0.6)
    screen = np.full((600, 800, 3), (60, 150, 140), np.uint8)
    h, w = seen.shape[:2]
    screen[300:300 + h, 400:400 + w] = cv2.convertScaleAbs(seen, alpha=0.95, beta=8)
    other = imagefile.read(str(CUTS / "air_defense_b12.png"))
    screen[300:300 + other.shape[0], 200:200 + other.shape[1]] = other
    found = find(real_vision, screen, T.AIR_SWEEPER, AIR_SWEEPER_LIKENESS)
    assert len(found) == 1 and abs(found[0][0] - 400 - w // 2) <= 3 and abs(found[0][1] - 300 - h // 2) <= 3


@pytest.mark.parametrize("name, cut", [("inferno_tower", "brown"), ("inferno_tower", "red"), ("inferno_tower", "black")])
def test_a_strong_defense_is_found_at_any_level(name, cut):
    # (brown, the lowest levels: no picture knew it before 25 Dec.) Among noise, a little lighter and blurred.
    seen = cv2.GaussianBlur(imagefile.read(str(CUTS / f"{name}_{cut}.png")), (3, 3), 0.6)
    screen = np.random.default_rng(3).integers(90, 130, (920, 1177, 3), np.uint8)
    h, w = seen.shape[:2]
    screen[400:400 + h, 500:500 + w] = cv2.convertScaleAbs(seen, alpha=0.95, beta=8)
    edges = {"nw": [(120, 420), (590, 90)], "se": [(1060, 420), (590, 770)]}
    army = commander.Army(units={"yeti": 12})
    found = commander.find_targets(Vision(TemplateLibrary("templates")), screen, edges, (590, 420), army, [])
    assert [t.name for t in found] == [name]
    assert abs(found[0].at[0] - 500 - w // 2) <= 3 and abs(found[0].at[1] - 400 - h // 2) <= 3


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

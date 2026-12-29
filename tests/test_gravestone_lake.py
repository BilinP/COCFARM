"""A "gravestone" on the lake is the airship's rigging, not a gravestone (28 Dec 2026: the frozen
lake passed for one, the tap opened the Clan Capital, and its gold was read as the village's)."""

from __future__ import annotations

import numpy as np
import pytest

from farmbot.game import T
from farmbot.tasks import village
from farmbot.vision import Match

GRASS, LAKE, ICE = (40, 170, 120), (190, 120, 40), (225, 190, 150)  # BGR


class _Village:
    def __init__(self, ground, stones):
        self.screen = np.zeros((920, 1177, 3), np.uint8)
        self.screen[:] = GRASS
        self.screen[600:, :500] = ground
        self.stones, self.taps = stones, []

    def has(self, name):
        return name == T.GRAVESTONE

    def refresh(self):
        return self.screen

    def find_all(self, name, threshold=None, region=None):
        return [] if self.taps else [Match(name, x, y, 0.9, 13, 13) for x, y in self.stones]

    def find(self, name, threshold=None, region=None):
        found = self.find_all(name, threshold, region)
        return found[0] if found else None

    def tap_match(self, match):
        self.taps.append((match.x, match.y))

    def wait(self, seconds, exact=False):
        pass

    def deselect(self, always=False):
        return False


@pytest.mark.parametrize("ground", [LAKE, ICE])
def test_a_gravestone_on_the_lake_is_left_alone(ground):
    game = _Village(ground, [(346, 779)])
    assert not village.clear_gravestones(game)
    assert game.taps == []


@pytest.mark.parametrize("ground", [LAKE, ICE])
def test_the_real_one_is_tapped_instead(ground):
    game = _Village(ground, [(346, 779), (658, 261)])
    assert village.clear_gravestones(game)
    assert game.taps == [(658, 261)]


def test_one_by_the_shore_still_counts():
    game = _Village(LAKE, [(505, 700)])  # (a little under half of what's around it is water)
    assert village.clear_gravestones(game)

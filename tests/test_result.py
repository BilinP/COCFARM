"""Stars and Total damage off a battle's result screen."""

import pytest

from farmbot import result, text

from conftest import fixture

FONT = text.Font.load("templates/fonts/loot")


@pytest.mark.parametrize("name, stars, damage", [
    ("result_3_stars_100.jpg", 3, 100),
    ("result_2_stars_75.jpg", 2, 75),
    ("result_2_stars_88.jpg", 2, 88),
    ("result_2_stars_71.png", 2, 71),  # the 7 and 1 touch: one piece, cut in two
])
def test_stars_and_damage(name, stars, damage):
    assert result.read(fixture(name), FONT) == result.Result(stars, damage)


def test_not_a_result_screen():
    assert result.read(fixture("battle_dragons_out.jpg"), FONT) is None

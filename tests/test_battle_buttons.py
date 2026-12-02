"""No troop is dropped on the battle buttons (End Battle, Boost Army, Boost
Heroes, Next): a tap there opens the boost window instead, and the cards
after it are never placed (a Discord bug report, 30 Nov)."""

import pytest

from test_result import _game_on

from farmbot.tasks import attack

# On these screens (1177 wide) the buttons' outlines start at y 708.
BUTTONS_TOP = 708
TAP_JITTER = 3  # troop taps land up to this far off (deploy_card)


@pytest.mark.parametrize("name", ["scout_bar.webp", "battle_live.webp", "loot_four_storages.png"])
def test_troops_keep_clear_of_the_battle_buttons(name):
    floor = attack.button_row_top(_game_on(name))
    assert floor is not None
    assert floor + TAP_JITTER < BUTTONS_TOP - 10  # a clear gap, not a pixel or two


def test_the_gap_grows_with_the_screen():
    small = _game_on("scout_bar.webp")
    top = attack.button_row_top(small)
    small.screen = small.screen[:, :860]  # (the same match, on a narrower screen)
    assert attack.button_row_top(small) > top

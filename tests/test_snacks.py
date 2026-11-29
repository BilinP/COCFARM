"""Snacks and potions from the box left of Build (Max's, 16 Nov 2026)."""

import pytest

from farmbot.game import Game
from farmbot.tasks import snacks

from conftest import fixture


class Box:
    """Max's box: closed (a 4 on it), its strip (what's working first, the
    green and grey ones further along), a Mighty Morsel's window. ``left``:
    green ones still to use."""

    def __init__(self, left=1):
        self.left, self.view, self.taps, self.swipes, self.keys = left, "closed", [], [], []

    def screenshot(self):
        name = {"closed": "h1" if self.left else "h7", "start": "h2", "middle": "h3", "end": "h4",
                "window": "h5"}[self.view]
        if self.view in ("middle", "end") and not self.left:
            name = "h2"  # (none green any more: a strip showing none)
        return fixture(f"snack_{name}.png")

    def tap(self, x, y):
        self.taps.append((x, y))
        if abs(x - 628) < 25 and abs(y - 640) < 25 and self.view != "window":  # the box
            self.view = "closed" if self.view != "closed" else "start"
        elif self.view in ("middle", "end") and 470 <= y <= 580:  # a card
            self.view = "window"
        elif self.view == "window" and abs(x - 596) < 90 and abs(y - 504) < 30:  # its Use
            self.left -= 1
            self.view = "start"

    def swipe(self, x1, y1, x2, y2, duration_ms=300):
        self.swipes.append((x1, y1, x2, y2))
        if x2 < x1:
            self.view = {"start": "middle", "middle": "end"}.get(self.view, self.view)

    def keyevent(self, key):
        self.keys.append(key)


class _Still:
    def __init__(self, screen):
        self.screen = screen

    def screenshot(self):
        return self.screen


def _game(device, real_vision):
    game = Game(device, real_vision, reference_height=920)
    game.wait = lambda seconds, exact=False: None
    return game


def test_the_box_strip_and_its_ribbons_are_found(real_vision):
    for name, green, open_ in (("h1", 0, False), ("h2", 0, True), ("h3", 3, True), ("h4", 3, True),
                               ("h6", 0, True), ("h7", 0, False)):
        game = _game(Box(), real_vision)
        game.device.screenshot = lambda n=name: fixture(f"snack_{n}.png")
        game.refresh()
        box = snacks._box(game)
        assert box is not None, name
        assert len(snacks.green_ribbons(game, snacks._band(game, box))) == green, name  # never the grey "Full!"
        assert snacks._strip_open(game, box) is open_, name
    assert snacks.badge(game, box) is not None  # the 3 on it


def test_a_green_one_is_used_and_the_box_closed(real_vision):
    device = Box(left=1)
    game = _game(device, real_vision)
    assert snacks.use_snacks(game) == 1
    assert device.view == "closed" and not device.keys  # closed by the box, never Back
    assert len(device.swipes) >= 2  # along the strip to the green ones
    # Never pressed on the grey "Full!" card (left of the strip's end, x 243-327), even to swipe.
    assert all(not 243 <= x1 <= 327 for x1, _, _, _ in device.swipes)


def test_every_green_one_is_used_up_to_the_most_in_a_round(real_vision):
    device = Box(left=3)
    assert snacks.use_snacks(_game(device, real_vision)) == 3 and device.view == "closed"
    device = Box(left=50)
    assert snacks.use_snacks(_game(device, real_vision)) == snacks.MOST_USES and device.view == "closed"


def test_no_number_on_the_box_nothing_opened(real_vision):
    device = Box(left=0)
    device.screenshot = lambda: fixture("snack_h1.png")[:, :, :]  # (a box with its number...)
    game = _game(device, real_vision)
    game.refresh()
    import numpy as np

    box = snacks._box(game)
    plain = fixture("snack_h1.png").copy()
    k = 672 / 920  # the badge's corner painted over: no number
    y0, y1 = round((box.y - box.h) * k), round(box.y * k)
    x0, x1 = round(box.x * k), round((box.x + box.w) * k)
    plain[y0:y1, x0:x1] = np.uint8(60)
    device.screenshot = lambda: plain
    assert snacks.use_snacks(_game(device, real_vision)) == -1
    assert device.taps == []


@pytest.mark.parametrize("name, grey", [
    ("snack_end_full.png", (755, 880)),  # Max's, 16 Nov 2026: three blue, a grey "Full!" potion at the right
    ("snack_h4.png", (330, 450)),  # a grey "Full!" at the left, three green
])
def test_a_swipe_starts_on_a_coloured_card_never_a_grey_one(real_vision, name, grey):
    # The user saw the bot "click" the greyed "Full!" one: a swipe pressed there first.
    game = Game(_Still(fixture(name)), real_vision, reference_height=920)
    game.refresh()
    x, y = snacks._swipe_start(game, snacks._box(game))
    assert not grey[0] <= x <= grey[1]
    assert snacks._band(game, snacks._box(game)).y < y


def test_the_same_number_is_told_from_a_new_one(real_vision):
    # Max's 16 Nov 2026 run opened the box again each round for the same "1":
    # the picture held the village around the badge. Now the badge's digits alone.
    def badge(name):
        game = Game(_Still(fixture(name)), real_vision, reference_height=920)
        game.refresh()
        return snacks.badge(game, snacks._box(game))

    four = [badge(n) for n in ("snack_h1.png", "snack_h2.png", "snack_h4.png")]  # closed, strip open, swiped
    three, one = badge("snack_h7.png"), badge("snack_end_full.png")
    assert all(snacks.same_badge(four[0], b) for b in four[1:])
    assert not snacks.same_badge(four[0], three)
    assert not snacks.same_badge(three, one) and not snacks.same_badge(four[0], one)
    assert snacks.same_badge(one, one) and not snacks.same_badge(one, None)

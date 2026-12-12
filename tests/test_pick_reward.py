"""Which "Pick a Reward!" card is taken in battle: attack.pick_reward."""

import sys

import cv2
import numpy as np
import pytest

from farmbot import wordbuttons
from farmbot.config import Config
from farmbot.geometry import Rect
from farmbot.tasks import village

from conftest import fixture

# December 2026's Craft Event: event material (with the game's thumbs-up),
# a resource, troops; the cards' centres as reward_cards finds them.
CARDS = [(274, 482), (592, 482), (910, 482)]
BANNER_Y = 167
TOP = BANNER_Y + village.REWARD_CARDS[0]
ORANGE = (30, 120, 240)  # BGR: the thumbs-up's orange


def _screen(thumbs=(0,)):
    screen = np.full((920, 1177, 3), 40, np.uint8)
    for i in thumbs:
        x = CARDS[i][0]
        cv2.rectangle(screen, (x + 90, TOP - 15), (x + 125, TOP + 20), ORANGE, -1)
    return screen


class _Game:
    def __init__(self, pick, screen=None):
        self.reward_pick, self.screen = pick, screen if screen is not None else _screen()


def _names(*names):
    """The OCR's lines over the cards' band (bot px, the band's own), one name a card."""
    return lambda image: [(Rect(x - 40, 175, 80, 20), name) for (x, _), name in zip(CARDS, names) if name]


def test_the_recommended_card_is_the_one_with_the_thumbs_up():
    assert village.recommended_card(_screen(thumbs=(0,)), CARDS, BANNER_Y) == 0
    assert village.recommended_card(_screen(thumbs=(1,)), CARDS, BANNER_Y) == 1
    assert village.recommended_card(_screen(thumbs=()), CARDS, BANNER_Y) is None
    assert village.recommended_card(_screen(thumbs=(0, 2)), CARDS, BANNER_Y) is None  # not one: not told


def test_a_little_orange_in_a_cards_art_is_no_thumbs_up():
    screen = _screen(thumbs=())
    x = CARDS[2][0]
    cv2.rectangle(screen, (x + 100, TOP), (x + 120, TOP + 15), ORANGE, -1)  # ~7% of the corner
    assert village.recommended_card(screen, CARDS, BANNER_Y) is None


@pytest.mark.parametrize("names, card", [(("EveNt CURReNCY", "ElixiR", "Ice MiNi0N"), 1),
                                         (("Clay", "DaRk ElixiR", "Ice GoleM"), 1),
                                         (("Gold", "Rock", "FRost Yeti"), 0),
                                         (("Clay", "x199", "Bag of FRostMites"), None)])
def test_the_resource_card_is_told_by_its_name(monkeypatch, names, card):
    monkeypatch.setattr(wordbuttons, "read", _names(*names))
    assert village.resource_card(_screen(), CARDS, BANNER_Y) == card


def test_a_full_resource_card_is_not_mistaken_for_the_card_beside_it(monkeypatch):
    # Storages full: the game marks the Gold card "Full!" with a dark frame, so
    # only the material and troop cards are found; "Gold" is read between them.
    monkeypatch.setattr(wordbuttons, "read", lambda image: [(Rect(240, 243, 60, 24), "Clay"),
                                                            (Rect(555, 241, 75, 25), "Gold"),
                                                            (Rect(850, 241, 120, 25), "Ram Rider")])
    found = [CARDS[0], CARDS[2]]
    assert village.resource_card(_screen(), found, BANNER_Y) is None
    assert village.reward_choice(_Game("resources"), _screen(), found, BANNER_Y) == (1, "rightmost")


def test_each_setting_takes_its_card(monkeypatch):
    monkeypatch.setattr(wordbuttons, "read", _names("EveNt CURReNCY", "Gold", "Ice MiNi0N"))
    screen = _screen()
    assert village.reward_choice(_Game("troops"), screen, CARDS, BANNER_Y) == (2, "rightmost")
    assert village.reward_choice(_Game("resources"), screen, CARDS, BANNER_Y) == (1, "resources")
    assert village.reward_choice(_Game("recommended"), screen, CARDS, BANNER_Y) == (0, "recommended")


def test_a_card_that_cant_be_told_is_the_rightmost_as_before(monkeypatch):
    def no_ocr(image):
        raise OSError("no OCR on this Windows")

    monkeypatch.setattr(wordbuttons, "read", no_ocr)
    assert village.reward_choice(_Game("resources"), _screen(), CARDS, BANNER_Y) == (2, "rightmost")
    assert village.reward_choice(_Game("recommended"), _screen(thumbs=()), CARDS, BANNER_Y) == (2, "rightmost")
    assert village.reward_choice(_Game("resources"), _screen(), CARDS[:1], BANNER_Y) == (0, "rightmost")


class _Picker:
    """A battle's "Pick a Reward!" screen: the cards still sliding in on the first looks."""

    def __init__(self, pick, looks_to_settle):
        self.reward_pick, self.looks, self.settle = pick, 0, looks_to_settle
        self.screen, self.taps, self.waits = _screen(), [], []

    def has(self, name):
        return True

    def find(self, name, *args, **kwargs):
        return Rect(593, BANNER_Y, 10, 10)

    def refresh(self):
        self.looks += 1
        return self.screen

    def wait(self, seconds, exact=False):
        self.waits.append(seconds)

    def tap(self, x, y, jitter=0):
        self.taps.append((x, y))


@pytest.mark.parametrize("pick, settle, card, extra_looks", [("resources", 1, 1, 1), ("resources", 2, 1, 2),
                                                              ("resources", 9, 0, 2), ("troops", 2, 0, 0)])
def test_a_pick_waits_for_the_cards_still_sliding_in(monkeypatch, pick, settle, card, extra_looks):
    game = _Picker(pick, settle)
    monkeypatch.setattr(village, "_keep_reward_screen", lambda screen: None)
    # the first looks find one card (the others still sliding in), then all three
    monkeypatch.setattr(village, "reward_cards", lambda s, x, y: CARDS if game.looks >= settle else CARDS[:1])
    monkeypatch.setattr(wordbuttons, "read", _names("Clay", "ElixiR", "Ice GoleM"))
    assert village.pick_reward(game)
    # (troops: the rightmost card seen, at once, as always; never settled: the rightmost seen)
    assert game.taps == [CARDS[card]]
    assert game.waits.count(village.REWARD_LOOK_GAP) == extra_looks  # never more than REWARD_LOOKS


def test_a_reward_screen_gone_on_the_second_look_is_not_tapped(monkeypatch):
    game = _Picker("resources", 9)
    monkeypatch.setattr(village, "_keep_reward_screen", lambda screen: None)
    monkeypatch.setattr(village, "reward_cards", lambda s, x, y: CARDS[:1])
    monkeypatch.setattr(wordbuttons, "read", _names("Clay", "ElixiR", "Ice GoleM"))
    game.find = lambda name, *args, **kwargs: None if game.looks else Rect(593, BANNER_Y, 10, 10)
    assert village.pick_reward(game) is False
    assert game.taps == []


def test_a_real_full_gold_card_is_not_mistaken(real_vision, monkeypatch):
    # Live, storages full: "Gold" marked "Full!" (dark frame) between Clay and Ram Rider.
    from farmbot import redact

    if sys.platform != "win32":
        pytest.skip("Windows' OCR reads the cards' names")
    monkeypatch.setattr(wordbuttons, "read", lambda image: redact.read_text(image, wordbuttons.OCR_ZOOM) or [])
    screen = fixture("pick_reward_craft_gold_full.webp")
    banner = real_vision.find(screen, "buttons/pick_reward")
    cards = village.reward_cards(screen, banner.x, banner.y)
    assert [round(x, -1) for x, _ in cards] == [270, 910]
    assert village.resource_card(screen, cards, banner.y) is None
    assert village.recommended_card(screen, cards, banner.y) == 0


@pytest.mark.parametrize("sliding, settled", [("pick_reward_craft_sliding.webp", "pick_reward_craft_elixir.webp")])
def test_a_real_screen_mid_slide_is_looked_at_again(real_vision, monkeypatch, sliding, settled):
    from farmbot import redact
    from farmbot.game import Game

    class Device:
        def __init__(self):
            self.shots, self.taps = [fixture(sliding), fixture(settled)], []

        def screenshot(self):
            return self.shots.pop(0) if len(self.shots) > 1 else self.shots[0]

        def tap(self, x, y):
            self.taps.append((x, y))

    if sys.platform != "win32":
        pytest.skip("Windows' OCR reads the cards' names")
    monkeypatch.setattr(village, "_keep_reward_screen", lambda screen: None)
    monkeypatch.setattr(wordbuttons, "read", lambda image: redact.read_text(image, wordbuttons.OCR_ZOOM) or [])
    device = Device()
    game = Game(device, real_vision, reference_height=920, sleep=lambda s: None)
    game.reward_pick = "resources"
    game.refresh()
    assert village.reward_cards(game.screen, *(lambda b: (b.x, b.y))(game.find("buttons/pick_reward"))) == []
    assert village.pick_reward(game)
    assert abs(device.taps[0][0] / game.scale - 592) < 40  # the Elixir card, once all three were in


def test_the_setting_is_checked():
    cfg = Config()
    cfg.attack.pick_reward = "gems"
    with pytest.raises(ValueError, match="pick_reward"):
        cfg.validate()
    assert Config().attack.pick_reward == "troops"  # what the bot always did


# Real Craft Event screens (not shared): material with the thumbs-up, a resource, troops.
@pytest.mark.parametrize("name, resource", [("pick_reward_craft_elixir.webp", 1), ("pick_reward_craft_gold.webp", 1),
                                            ("pick_reward_craft_dark.webp", 1)])
def test_real_craft_event_cards(real_vision, monkeypatch, name, resource):
    from farmbot import redact

    screen = fixture(name)
    banner = real_vision.find(screen, "buttons/pick_reward")
    cards = village.reward_cards(screen, banner.x, banner.y)
    assert len(cards) == 3
    assert village.recommended_card(screen, cards, banner.y) == 0
    if sys.platform == "win32":  # Windows' own OCR reads the names (the tests turn it off: on again here)
        monkeypatch.setattr(wordbuttons, "read", lambda image: redact.read_text(image, wordbuttons.OCR_ZOOM) or [])
        assert village.resource_card(screen, cards, banner.y) == resource

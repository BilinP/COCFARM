"""The January 2027 card event: after a battle a card to tap open, "Tap!"
over it and three swords under it, one going dark with each tap. No Skip,
and its "Tap!" goes with the first tap. The bot took it for an unknown
screen and waited on it until the game was restarted."""
import cv2
import numpy as np
import pytest

from farmbot import wordbuttons
from farmbot.game import Game
from farmbot.geometry import Rect
from farmbot.screens import Screen, identify, settle
from farmbot.tasks import village
from farmbot.villageparts.popups import chest_room

from conftest import REPO_TEMPLATES, FakeClock, FakeDevice, blank_screen, draw_button, fixture


def _game(device, vision):
    clock = FakeClock()
    return Game(device, vision, reference_height=920, sleep=clock.sleep, clock=clock)


def test_the_card_is_tapped_open_and_its_reward_closed(real_vision):
    steps = ["event_card_tap.webp", "event_card_two_swords.webp", "event_card_one_sword.webp",
             "event_card_reward.webp", "home.webp"]
    screens, at = [fixture(name) for name in steps], [0]
    device = FakeDevice(lambda d: screens[at[0]], lambda x, y: at.__setitem__(0, min(at[0] + 1, len(steps) - 1)))
    game = _game(device, real_vision)
    assert settle(game) is Screen.HOME
    assert len(device.taps) == 4  # three on the card, one on Continue, none on the village


@pytest.mark.parametrize("name", ["event_card_tap.webp", "event_card_two_swords.webp", "event_card_one_sword.webp"])
def test_the_card_is_known_well_clear_of_the_line(real_vision, name):
    game = _game(FakeDevice(lambda d: fixture(name)), real_vision)
    match, is_window = chest_room(game, refresh=True)
    assert not is_window and match.score >= 0.95


@pytest.mark.parametrize("picture, at", [("chest_tap", (560, 205)), ("chest_sword", (650, 672))])
@pytest.mark.parametrize("colour", [(40, 90, 40), (150, 110, 60), (60, 60, 160)])
def test_another_events_scenery_doesnt_hide_it(real_vision, picture, at, colour):
    cut = cv2.imread(str(REPO_TEMPLATES / "buttons" / picture / "card_event.png"), cv2.IMREAD_UNCHANGED)
    screen = np.full((920, 1177, 3), colour, np.uint8)
    h, w = cut.shape[:2]
    spot, solid = screen[at[1]:at[1] + h, at[0]:at[0] + w], cut[..., 3] > 0
    spot[solid] = cut[..., :3][solid]
    game = _game(FakeDevice(lambda d: screen), real_vision)
    assert identify(game) is Screen.CHEST


def test_a_lone_tap_on_an_unknown_screen_is_tapped_until_the_village(make_game, monkeypatch):
    taps = []

    def screens(device):
        screen = blank_screen()
        if len(taps) >= 3:
            draw_button(screen, "buttons/battle", 200, 700)
        return screen

    game, _ = make_game(screens, on_tap=lambda x, y: taps.append((x, y)))
    monkeypatch.setattr(wordbuttons, "read", lambda image: [(Rect(559, 207, 81, 36), "Tap!")])
    assert wordbuttons.tap_safe_word(game) == "tap"
    assert len(taps) == 3  # (its "Tap!" is over the card: the middle is tapped, not the word)
    w, h = game.size
    assert all(abs(x - w / 2) < 20 and abs(y - h * 0.49) < 20 for x, y in taps)


def test_only_the_word_alone_is_tapped():
    assert wordbuttons.safe_word("Tap!") == "tap"
    assert wordbuttons.safe_word("Tap to edit") is None and wordbuttons.safe_word("Map") is None
    assert wordbuttons.find([(Rect(0, 0, 9, 9), "Tap!"), (Rect(9, 9, 9, 9), "Continue")])[0] == "continue"


def test_the_cards_taps_come_quickly_one_for_each_lit_sword(real_vision):
    steps = ["event_card_tap.webp", "event_card_two_swords.webp", "event_card_one_sword.webp",
             "event_card_reward.webp", "home.webp"]
    screens, at, when = [fixture(name) for name in steps], [0], []
    clock = FakeClock()

    def on_tap(x, y):
        when.append(clock())
        at[0] = min(at[0] + 1, len(steps) - 1)

    device = FakeDevice(lambda d: screens[at[0]], on_tap)
    game = Game(device, real_vision, reference_height=920, sleep=clock.sleep, clock=clock)
    assert village.open_event_chests(game) == 1
    assert len(when) == 4 and when[2] - when[0] < 0.6  # (three on the card, then Continue)


def test_a_new_events_card_is_read_right_after_the_battle_not_20_s_later(make_game, monkeypatch):
    from types import SimpleNamespace

    from farmbot.bot import Bot

    taps = []

    def screens(device):
        screen = blank_screen()
        if len(taps) >= 3:
            draw_button(screen, "buttons/battle", 200, 700)
        return screen

    game, clock = make_game(screens, on_tap=lambda x, y: taps.append((x, y)))
    monkeypatch.setattr(wordbuttons, "read", lambda image: [] if taps else [(Rect(559, 207, 81, 36), "Tap!")])
    start = game.clock()
    assert Bot._home_after_battle(SimpleNamespace(game=game)) is True
    assert len(taps) == 3 and game.clock() - start < 6


def test_after_a_battle_no_other_word_is_acted_on(make_game, monkeypatch):
    game, device = make_game(lambda d: blank_screen())
    game.refresh()
    monkeypatch.setattr(wordbuttons, "read", lambda image: [(Rect(5, 5, 90, 30), "Cancel"), (Rect(5, 50, 90, 30), "Close")])
    assert not wordbuttons.open_if_asked(game) and not device.taps


def test_a_continue_the_game_didnt_take_is_pressed_again(real_vision, monkeypatch):
    # 1 January 2027, live: tapped while the reward was still bursting in, and it stayed for 20 s.
    from types import SimpleNamespace

    from farmbot.bot import Bot

    steps = ["event_card_tap.webp"] * 3 + ["event_card_reward.webp"] * 2 + ["home.webp"]
    screens, at = [fixture(name) for name in steps], [0]
    device = FakeDevice(lambda d: screens[at[0]], lambda x, y: at.__setitem__(0, min(at[0] + 1, len(steps) - 1)))
    game = _game(device, real_vision)
    monkeypatch.setattr(village, "chest_room", lambda g, refresh=False: None)  # (a look no picture knows)
    monkeypatch.setattr(wordbuttons, "read", lambda image: [(Rect(559, 207, 81, 36), "Tap!")] if at[0] < 3 else [])
    start = game.clock()
    assert Bot._home_after_battle(SimpleNamespace(game=game)) is True
    assert len(device.taps) == 5 and game.clock() - start < 6

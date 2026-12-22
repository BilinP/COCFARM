"""A dark elixir run: Lightning on the Dark Elixir Drills, one at a time."""

import logging

import numpy as np
import pytest

from farmbot import armybar, darkelixir, roles
from farmbot.armybar import Card
from farmbot.config import Config
from farmbot.darkelixir import DRILL, STORAGE, Found
from farmbot.game import Stopped
from farmbot.tasks import attack, darkrun
from farmbot.tasks.search import Loot

from conftest import blank_screen, draw_button

A, B = (900, 300), (1100, 400)  # two drills on open map
UNDER_BUTTONS = (563, 680)  # where the boost buttons are
ZAPS = Card(800, 890, 765, 870, "spell", 100.0)
RAGES = Card(400, 490, 765, 870, "spell", 100.0)


@pytest.fixture
def battle(make_game, monkeypatch):
    """A battle whose bar and loot are said by the test. ``battle(dark,
    count)``: the dark elixir at each reading (an int; None: the loot isn't
    read; a ``Loot`` as it is) and the Lightnings brought. The spots cast on
    are in ``battle.casts``, the seconds waited before each reading in
    ``battle.read_at``."""
    def start(dark=(), count=9, card=ZAPS, screens=lambda d: blank_screen()):
        game, device = make_game(screens)
        readings = iter(dark)  # (one reading too many fails the test)
        start.casts, start.read_at, start.device = [], [], device

        def loot(game, cfg):
            start.read_at.append(game.clock())
            value = next(readings)
            return Loot(500_000, 500_000, value) if isinstance(value, int) else value

        def cast(game, used, spot, cfg):
            assert used == ZAPS
            start.casts.append(spot)

        monkeypatch.setattr(darkrun, "_lightning_card", lambda game, cfg: card)
        monkeypatch.setattr(armybar, "is_spent", lambda screen, card, cfg: False)  # (nothing is drawn on the bar)
        monkeypatch.setattr(attack, "read_count", lambda game, used, cfg: count)
        monkeypatch.setattr(attack, "loot_left", loot)
        monkeypatch.setattr(attack, "cast_one", cast)
        return game
    return start


# dark = the base's dark elixir at each reading, the first before any Lightning
@pytest.mark.parametrize("dark, count, drills, casts", [
    ([3000, 2600, 2200, 2200], 9, [A], [A, A, A]),                   # hit until it stops giving
    ([3000, 3000, 2500, 2500], 9, [A, B], [A, B, B]),                # nothing in A: on to B
    ([5000, 4000, 3000, 2000, 1000, 500], 9, [A], [A, A, A, A]),     # never more than 4 on one
    ([3000, 2600, 2200], 2, [A, B], [A, A]),                         # the card runs out
    ([3000, None, 3000], 9, [A, B], [A, B]),                         # not read: no drop
    ([3000, 3400, 3400], 9, [A, B], [A, B]),                         # more than before is a misread
    ([3000, 3400, 3200], 9, [A, B], [A, B]),                         # ...and never what the next is compared with
    ([3000, 0, 3000], 9, [A, B], [A, B]),                            # dark elixir alone not read comes as 0
    ([None, 3000, 2600, 2600], 9, [A, B], [A, B, B]),                # not read at first: the next one is the start
])
def test_lightning_goes_on_while_the_dark_elixir_drops(battle, dark, count, drills, casts):
    game = battle(dark, count)
    assert darkrun.zap(game, Config(), drills) == len(casts)
    assert battle.casts == casts


def test_each_reading_is_of_a_new_screen_once_the_bolts_have_landed(battle, monkeypatch):
    game = battle([3000, 2600, 2600])
    fresh = []
    loot, refresh = attack.loot_left, game.refresh
    monkeypatch.setattr(game, "refresh", lambda: fresh.append(1) or refresh())

    def read(game, cfg):
        assert fresh, "the loot read off an old screen"
        fresh.clear()
        return loot(game, cfg)

    monkeypatch.setattr(attack, "loot_left", read)
    assert darkrun.zap(game, Config(), [A]) == 2
    first, second, third = battle.read_at
    assert second - first >= darkrun.STRIKE_WAIT - 0.01 and third - second >= darkrun.STRIKE_WAIT - 0.01


def test_a_count_not_read_goes_by_the_card_greying_out(battle, monkeypatch):
    game = battle([3000, 2600, 2200], count=None)
    monkeypatch.setattr(armybar, "is_spent", lambda screen, card, cfg: len(battle.casts) == 2)
    assert darkrun.zap(game, Config(), [A, B]) == 2
    assert battle.casts == [A, A]


def test_a_count_read_too_high_stops_at_the_grey_card(battle, monkeypatch):
    game = battle([3000, 2600, 2200], count=9)
    monkeypatch.setattr(armybar, "is_spent", lambda screen, card, cfg: len(battle.casts) == 2)
    assert darkrun.zap(game, Config(), [A, B]) == 2
    assert battle.casts == [A, A]


@pytest.mark.parametrize("dark, says", [
    ([3000, 2600, 2600], "2 Lightning(s) on the drill at (900, 300), 400 dark elixir"),
    ([3000, 3000], "1 Lightning(s) on the drill at (900, 300), 0 dark elixir"),  # an empty drill
    ([3000, None], "1 Lightning(s) on the drill at (900, 300), dark elixir not read"),
    ([3000, 0], "1 Lightning(s) on the drill at (900, 300), dark elixir not read"),
    ([3000, 3400], "1 Lightning(s) on the drill at (900, 300), dark elixir not read"),  # (it never goes up)
    ([None, 3000], "1 Lightning(s) on the drill at (900, 300), dark elixir not read"),  # nothing to compare with
    ([3000, 2600, None], "2 Lightning(s) on the drill at (900, 300), 400 dark elixir, then not read"),
])
def test_the_log_tells_an_empty_drill_from_a_reading_that_failed(battle, caplog, dark, says):
    caplog.set_level(logging.INFO)
    darkrun.zap(battle(dark), Config(), [A])
    assert [r.getMessage() for r in caplog.records if "on the drill" in r.getMessage()] == [f"Dark elixir run: {says}"]


def test_stop_ends_it_between_two_lightnings(battle, monkeypatch):
    game = battle([3000, 2600, 2200])
    cast = attack.cast_one
    monkeypatch.setattr(attack, "cast_one", lambda *args: (cast(*args), game.stop_event.set()))
    with pytest.raises(Stopped):
        darkrun.zap(game, Config(), [A])
    assert battle.casts == [A]


def test_a_drill_under_a_button_is_never_aimed_at(battle, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    game = battle([3000])
    monkeypatch.setattr(darkrun, "_lightning_card", lambda game, cfg: pytest.fail("no use for the card"))
    assert darkrun.zap(game, Config(), [UNDER_BUTTONS]) == 0
    assert battle.casts == [] and battle.device.taps == []
    assert "button" in caplog.text
    game = battle([3000, 3000])
    assert darkrun.zap(game, Config(), [UNDER_BUTTONS, A]) == 1
    assert battle.casts == [A]


@pytest.mark.parametrize("at, fine", [
    (A, True),
    ((100, 100), False),  # the loot
    (UNDER_BUTTONS, False),
    ((563, 657), False),  # just over the buttons' box: a tap lands a few px off
    ((1900, 600), False),  # the speed button
    ((1000, 735), False),  # so near the troop bar that a spell is moved off it
    ((20, 400), False),  # the screen's edge
])
def test_where_a_lightning_may_go(battle, at, fine):
    game = battle()
    game.refresh()
    assert darkrun.aimable(at, game, Config()) is fine


def test_nothing_at_or_under_the_battle_buttons_is_aimed_at(battle):
    def screens(device):
        screen = blank_screen()
        draw_button(screen, "buttons/end_battle", 40, 500)
        return screen

    game, cfg = battle(screens=screens), Config()
    game.refresh()
    top = attack.button_row_top(game)
    assert not darkrun.aimable((1000, top), game, cfg)
    assert not darkrun.aimable((1000, top + 60), game, cfg)
    assert darkrun.aimable((1000, top - 20), game, cfg)


def test_no_lightning_in_the_army_says_so_and_casts_nothing(battle, caplog):
    caplog.set_level(logging.INFO)
    game = battle([3000], card=None)
    assert darkrun.zap(game, Config(), [A, B]) == 0
    assert battle.casts == [] and battle.device.taps == []
    assert "no Lightning" in caplog.text


@pytest.fixture
def bar(make_game, monkeypatch):
    """A troop bar in screenfuls: ``bar(pages)``, each the spell cards on it
    by name. The swipes are in ``bar.swipes``."""
    def start(*pages, fits=False):
        game, _ = make_game(lambda d: blank_screen())
        game.bar_page = 0
        start.swipes = []

        def scroll(game, cfg, forward=True):
            page = game.bar_page + (1 if forward else -1)
            start.swipes.append("on" if forward else "back")
            if not 0 <= page < len(pages):
                return False
            game.bar_page = page
            return True

        monkeypatch.setattr(attack, "bar_fits", lambda game, cfg: fits)
        monkeypatch.setattr(attack, "scroll_bar", scroll)
        monkeypatch.setattr(attack, "_bar_cards", lambda game, cfg: list(pages[game.bar_page]))
        monkeypatch.setattr(roles, "identify", lambda screen, cards, known: {
            c: name for c, name in pages[game.bar_page].items() if c in cards and name})
        monkeypatch.setattr(armybar, "is_spent", lambda screen, card, cfg: False)
        monkeypatch.setattr(attack, "read_count", lambda game, card, cfg: 9)
        monkeypatch.setattr(attack, "loot_left", lambda game, cfg: Loot(1, 1, 3000))
        monkeypatch.setattr(attack, "cast_one", lambda game, card, spot, cfg: start.swipes.append((card, spot)))
        return game
    return start


def test_lightning_past_the_edge_of_the_bar_is_found_and_the_bar_put_back(bar):
    game = bar({RAGES: "rage_spell"}, {ZAPS: "lightning_spell"})
    assert darkrun.zap(game, Config(), [A]) == 1
    assert bar.swipes == ["on", (ZAPS, A), "back"]
    assert game.bar_page == 0


def test_a_bar_without_lightning_is_put_back_too(bar):
    game = bar({RAGES: "rage_spell"}, {RAGES: "rage_spell"})
    assert darkrun.zap(game, Config(), [A]) == 0
    assert bar.swipes == ["on", "on", "back"]
    assert game.bar_page == 0


@pytest.mark.parametrize("name, casts", [("lightning_spell", 1), ("rage_spell", 0), (None, 0)])
def test_a_bar_all_on_show_isnt_swiped(bar, name, casts):
    game = bar({ZAPS: name}, fits=True)
    assert darkrun.zap(game, Config(), [A]) == casts
    assert bar.swipes == [(ZAPS, A)] * casts


def test_no_drills_touches_neither_the_bar_nor_the_map(battle, monkeypatch):
    game = battle()
    monkeypatch.setattr(darkrun, "_lightning_card", lambda game, cfg: pytest.fail("the bar was looked at"))
    monkeypatch.setattr(attack, "scroll_bar", lambda *args, **kw: pytest.fail("the bar was swiped"))
    assert darkrun.zap(game, Config(), []) == 0
    assert battle.casts == [] and battle.device.taps == []


def test_is_lightning_goes_by_the_cards_name():
    names = {ZAPS: "lightning_spell", RAGES: "rage_spell"}
    assert darkrun.is_lightning(ZAPS, names)
    assert not darkrun.is_lightning(RAGES, names)
    assert not darkrun.is_lightning(ZAPS, {})


def test_a_finder_that_fails_finds_nothing(make_game, monkeypatch, caplog):
    def fails(vision, screen):
        raise ValueError("broken picture")

    game, _ = make_game(lambda d: blank_screen())
    monkeypatch.setattr(darkelixir, "find", fails)
    assert darkrun.look(game) == ([], None)
    assert "broken picture" in caplog.text


def test_stop_is_not_taken_for_a_finder_that_failed(make_game, monkeypatch):
    def stopped(vision, screen):
        raise Stopped

    game, _ = make_game(lambda d: blank_screen())
    monkeypatch.setattr(darkelixir, "find", stopped)
    with pytest.raises(Stopped):
        darkrun.look(game)


def test_look_gives_the_drills_surest_first_and_the_storage(make_game, monkeypatch):
    shown = np.full_like(blank_screen(), 90)
    game, _ = make_game(lambda d: shown)
    game.screen = blank_screen()  # (an old one)

    def find(vision, screen):
        assert vision is game.vision and (screen == 90).all()
        return [Found(DRILL, B, 0.9), Found(STORAGE, (1000, 350), 0.8), Found(DRILL, A, 0.6)]

    monkeypatch.setattr(darkelixir, "find", find)
    assert darkrun.look(game) == ([B, A], (1000, 350))
    monkeypatch.setattr(darkelixir, "find", lambda vision, screen: [])
    assert darkrun.look(game) == ([], None)

"""The Shop's free gift: found among the offers, and nothing with a price ever tapped."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import cv2
import pytest

from farmbot.bot import Bot
from farmbot.game import Game
from farmbot.tasks import shop

from conftest import fixture

NOW = datetime(2026, 12, 30, 9)
FREE = (561, 577)


class Phone:
    """A real Shop, 30 Dec 2026: four slow drags along the offers to the gift."""

    def __init__(self, view="free", last=4, gives="done"):
        self.view, self.last, self.gives, self.at, self.taps, self.drags = view, last, gives, 0, [], []

    def screenshot(self):
        return fixture(f"shop_offers_{self.at}.png" if self.view == "offers" else f"shop_{self.view}.png")

    def tap(self, x, y):
        self.taps.append((x, y))
        if self.view == "free" and abs(x - 809) < 38 and abs(y - 337) < 38:
            self.view = "offers"
        elif self.view == "offers" and abs(x - 822) < 25 and abs(y - 40) < 25:
            self.view = "free"
        elif self.view == "offers" and self.at == 4 and self.gives:
            self.view = self.gives
        elif self.view == "placing" and abs(x - 436) < 14 and abs(y - 299) < 14:  # the tick
            self.view = "done"

    def swipe(self, x1, y1, x2, y2, ms):
        self.drags.append((y1, y2, ms))
        self.at = min(self.at + 1, self.last)

    def foreground_package(self):
        return "game"


def play(phone, vision):
    clock = SimpleNamespace(now=0.0)
    game = Game(phone, vision, sleep=lambda s: setattr(clock, "now", clock.now + s), clock=lambda: clock.now,
                ui_scale=1.0, window_scale=0.94)
    game.refresh()
    return game


def test_the_free_gift_is_found_and_taken(real_vision):
    phone = Phone()
    game = play(phone, real_vision)
    assert shop.waiting(game) and shop.claim_free(game)
    assert phone.view == "done" and len(phone.taps) == 2
    assert abs(phone.taps[1][0] - FREE[0]) < 20 and abs(phone.taps[1][1] - FREE[1]) < 10
    assert len(phone.drags) == 4 and all(y1 == y2 and y1 > 655 and ms >= 1500 for y1, y2, ms in phone.drags)
    game.refresh()
    assert not shop.waiting(game)  # the button says "Shop" again


def test_without_a_gift_no_offer_is_tapped_and_the_shop_is_closed(real_vision):
    phone = Phone(last=3)
    assert not shop.claim_free(play(phone, real_vision))
    assert phone.view == "free" and len(phone.taps) == 2 and phone.taps[1][1] < 70  # Free!, then the X


def test_a_gifts_decoration_is_put_down(real_vision):
    phone = Phone(gives="placing")
    assert shop.claim_free(play(phone, real_vision)) and phone.view == "done" and len(phone.taps) == 3


def test_a_decoration_that_doesnt_fit_is_left(real_vision, monkeypatch):
    phone = Phone(gives="placing")
    monkeypatch.setattr(shop, "_green", lambda screen, tick: False)
    assert shop.claim_free(play(phone, real_vision))
    assert abs(phone.taps[2][0] - 401) < 14 and abs(phone.taps[2][1] - 299) < 14 and len(phone.taps) == 3  # the cross


def test_a_gift_that_doesnt_come_closes_the_shop(real_vision):
    phone = Phone(gives=False)
    assert not shop.claim_free(play(phone, real_vision)) and phone.view == "free"


@pytest.mark.parametrize("at", range(4))
def test_a_price_is_never_taken_for_free(real_vision, at):
    phone = Phone(view="offers")
    phone.at = at
    assert shop._gift(play(phone, real_vision)) is None


def test_an_events_free_card_in_another_colour_is_found(real_vision):
    phone = Phone(view="event")
    phone.screenshot = lambda: fixture("shop_event_0.png")
    found = shop._gift(play(phone, real_vision))
    assert found is not None and abs(found.x * 0.7304 - 312) < 6 and abs(found.y * 0.7304 - 608) < 6


def test_free_with_a_price_beside_it_is_left(real_vision):
    phone = Phone(view="offers")
    phone.at = 4
    game = play(phone, real_vision)
    gift = shop._gift(game)
    cv2.putText(game.screen, "$9", (gift.x + round(gift.w * 0.6), gift.y + 10), cv2.FONT_HERSHEY_SIMPLEX, 1, (255,) * 3, 4)
    assert shop._gift(game) is None


def test_free_on_a_grey_card_is_left(real_vision):
    phone = Phone(view="offers")
    phone.at = 4
    game = play(phone, real_vision)
    assert shop._gift(game) is not None
    game.screen[:] = game.screen.mean(axis=2, keepdims=True)  # (as while "Buying...": grey)
    assert shop._gift(game) is None


def test_the_bot_tries_again_later_only_when_it_failed(monkeypatch):
    told = SimpleNamespace(clock=NOW, tried=0, works=False, waiting=2)
    game = SimpleNamespace(refresh=lambda: None, wait=lambda s: None)
    bot = SimpleNamespace(config=SimpleNamespace(bot=SimpleNamespace(claim_shop_gift=True)), game=game, _shop_after=None,
                          _now=lambda: told.clock, status=lambda text: None, checkpoint=lambda: None)
    monkeypatch.setattr(shop, "waiting", lambda game: told.waiting > 0)

    def claim(game):
        told.tried += 1
        told.waiting -= told.works
        return told.works

    monkeypatch.setattr(shop, "claim_free", claim)
    Bot._shop_gift(bot)
    Bot._shop_gift(bot)
    assert told.tried == 1
    told.clock, told.works = NOW + timedelta(hours=7), True
    Bot._shop_gift(bot)
    assert told.tried == 3 and told.waiting == 0  # both gifts, in one visit
    Bot._shop_gift(bot)
    assert told.tried == 3
    told.waiting, bot.config.bot.claim_shop_gift = True, False
    Bot._shop_gift(bot)
    assert told.tried == 3

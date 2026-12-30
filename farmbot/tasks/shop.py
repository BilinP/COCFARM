"""The Shop's free gift (December 2026).

With one waiting, the Shop button at the village's right edge is green and
says "Free!". It opens the Shop on Offers: a row of cards, most of them sold
for real money, and somewhere among them one with FREE where the others have
their price: a green "Free Gift!", or an event's in colours of its own ("Merry
Clashmas!", dark teal). A tap on it takes the gift: the Shop closes by itself
("Special Offer received!") and the button says "Shop" again, or still "Free!"
with another one waiting.

A gift with a decoration in it leaves that to be put down: a green tick and a
red cross over the village. Left, or crossed, an "Unplaced Items" strip stays
where a building's buttons show. So it's put down where the game offers.

Only FREE standing alone in the price's place is ever tapped. The row is dragged by the empty strip under
the cards, never by a card, and slowly: a quick swipe slides on past the gift.
"""

from __future__ import annotations

import logging

import cv2

from farmbot.buildlistparts.windows import _green, placing
from farmbot.game import Game, T
from farmbot.geometry import Rect

log = logging.getLogger(__name__)

NEEDED = (T.SHOP_FREE, T.SHOP_OFFERS, T.SHOP_FREE_GIFT, T.CLOSE)
SURE = 0.85  # how alike FREE must be (0.91-1 live, on two sizes of card; nothing else on those pages over 0.6)
STRIP = 0.984  # the empty strip under the cards, of the screen's height
DRAG_FROM, DRAG_TO = 0.81, 0.465  # of its width: about a card
DRAGS = 20  # along the row at most
SAME_ROW = 3.0  # mean grey difference under which a drag moved nothing: the row's end
STILL = 4  # px FREE may be off between two looks
SIDE = 1.15  # word widths looked at to each side of FREE
PRICES = 0.8  # the prices are below this much of the screen's height
COLOURED = 80  # saturation of a card at least: they're all grey while the game is "Buying..."
WHITE = 0.02  # share of white beside FREE at most: more is other words, or a price

# Timings, in seconds.
OPEN_WAIT = 8.0
DRAG_MS = 1500
DRAG_WAIT = 0.9  # for the row to be at rest
STILL_WAIT = 0.6
GIFT_WAIT = 12.0  # "Buying..." until the Shop closes by itself (0.6 live)
CLOSE_WAIT = 1.0
PLACE_WAIT = 2.0  # for a decoration's tick to show over the village
PLACE_POLL = 0.5
MOST_ITEMS = 5  # put down after one gift at most


def waiting(game: Game) -> bool:
    """Whether the village's Shop button says "Free!" (on the screen as last looked at)."""
    return all(game.has(name) for name in NEEDED) and _button(game) is not None


def _button(game: Game):
    w, h = game.size
    return game.find(T.SHOP_FREE, region=Rect(w * 3 // 4, h // 4, w - w * 3 // 4, h // 2))


def _gift(game: Game):
    """FREE in a card's price's place, whole on the screen; None without one."""
    w, h = game.size
    for match in game.find_all(T.SHOP_FREE_GIFT, threshold=SURE):
        if match.y > h * PRICES and match.x - SIDE * match.w > 0 and match.x + SIDE * match.w < w and _alone(game, match):
            return match
    return None


def _alone(game: Game, match) -> bool:
    """Nothing is written left or right of the word, and its card is coloured."""
    top, bottom = max(match.y - match.h // 2, 0), match.y + match.h // 2
    near, far = round(match.w * 0.55), round(match.w * SIDE)
    for x0, x1 in ((match.x - far, match.x - near), (match.x + near, match.x + far)):
        hsv = cv2.cvtColor(game.screen[top:bottom, x0:x1], cv2.COLOR_BGR2HSV).reshape(-1, 3)
        if hsv[:, 1].mean() < COLOURED or ((hsv[:, 1] < 60) & (hsv[:, 2] > 180)).mean() > WHITE:
            return False
    return True


def _row(game: Game):
    w, h = game.size
    return cv2.cvtColor(game.screen[h // 4:h * 3 // 4, :w], cv2.COLOR_BGR2GRAY)


def _find_gift(game: Game):
    """Drag along the offers until the gift shows; None at their end."""
    w, h = game.size
    y = round(h * STRIP)
    for drag in range(DRAGS + 1):
        found = _gift(game)
        if found is not None:
            return found
        if drag == DRAGS:
            break
        before = _row(game)
        # (Straight, not game.swipe's curve: that would leave the strip for the cards or the screen's edge.)
        game.check_stopped()
        game.check_in_front()
        points = (w * DRAG_FROM, y, w * DRAG_TO, y)
        game.device.swipe(*(round(v * game.scale) for v in points), DRAG_MS)
        game.wait(DRAG_WAIT)
        game.refresh()
        if float(cv2.absdiff(before, _row(game)).mean()) < SAME_ROW:
            break
    return None


def claim_free(game: Game) -> bool:
    """Take the Shop's free gift, from the village with its button saying
    "Free!". True once the game gave it. The Shop is closed again either way."""
    button = _button(game)
    if button is None:
        return False
    game.tap_match(button)
    if game.wait_for(T.SHOP_OFFERS, OPEN_WAIT) is None:
        log.info("Shop: it didn't open on the offers; leaving it")
        return _leave(game)
    game.wait(STILL_WAIT)
    game.refresh()
    gift = _find_gift(game)
    if gift is not None:
        game.wait(STILL_WAIT)
        game.refresh()
        again = _gift(game)
        if again is None or abs(again.x - gift.x) > STILL or abs(again.y - gift.y) > STILL:
            gift = None  # (still sliding: a tap could land on the card beside it)
    if gift is None:
        log.info("Shop: no free gift among the offers")
        return _leave(game)
    game.tap_match(gift)
    until = game.clock() + GIFT_WAIT
    while game.clock() < until:
        game.wait(0.5)
        game.refresh()
        if game.find(T.SHOP_OFFERS) is None:
            _put_down(game)
            return True
    log.info("Shop: the free gift didn't come")
    return _leave(game)


def _put_down(game: Game) -> None:
    """Put the gift's decorations, if it had any, where the game offers to."""
    for _ in range(MOST_ITEMS):
        until = game.clock() + PLACE_WAIT
        while (pair := placing(game)) is None:
            if game.clock() >= until:
                return
            game.wait(PLACE_POLL)
            game.refresh()
        tick, cross = pair
        fits = _green(game.screen, tick)
        game.tap_match(tick if fits else cross)
        log.info("Shop: the gift's decoration %s", "is put down" if fits else "doesn't fit where the game offers: left unplaced")
        game.wait(CLOSE_WAIT)
        game.refresh()
        if not fits:
            return


def _leave(game: Game) -> bool:
    game.refresh()
    if game.click(T.CLOSE):
        game.wait(CLOSE_WAIT)
    return False

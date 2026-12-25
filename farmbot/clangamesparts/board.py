"""The board and a challenge's window: opened, closed, scrolled, its tiles found."""

from __future__ import annotations

import cv2
import numpy as np

from farmbot.clangamesparts.memory import Tile
from farmbot.clangamesparts.timings import (BOARD_CLOSE_WAIT, BOARD_POLL, CLOSE_SETTLE, LOOK_POLL, OPEN_WAIT,
                                            POPUP_WAIT, SCROLL_WAIT, TILES_POP_IN, TRASH_OKAY_TIMEOUT, TRASHED_WAIT,
                                            UNFOLD_WAIT)
from farmbot.game import Game, T
from farmbot.geometry import Rect

SCROLL_FROM_MEDAL = (-55, -60)  # where the scroll starts off the lowest row's medal: on its tile's picture
SCROLL_BY = 380  # px up: past the board's end (it stops there), about two rows
SCROLL_BACK_INSIDE = 80  # px: the way back starts this far below where the way down ended

# A tile, from the medal after its points: where its picture is (to tap it,
# and to tell a unit's challenge from it) and where its points are.
TILE_FROM_MEDAL = (-55, -97)
# A Builder Base challenge's card has a dark teal frame (with stars), a home one a light blue one: the frame's
# sides, this far from the card's middle (px), told by their colour (HSV saturation and brightness).
FRAME_SIDE = (67, 74)
FRAME_TALL = 40  # px above and below the middle
BUILDER_FRAME = (190, 170)  # a builder card's frame: saturation at least this, brightness under this
ART_HALF = 72  # px: half the picture's box
POINTS_FROM_MEDAL = (-100, -17, 86, 34)  # x, y, w, h off the medal's middle
GREEN = 80  # least mean saturation of a Start that can be pressed (a greyed one is near 0)


def ready(game: Game) -> bool:
    """Whether every picture the Clan Games need is taught."""
    return all(game.has(n) for n in (T.CG_TITLE, T.CG_MEDAL, T.CG_START, T.CG_TRASH, T.CG_CLOSE))


def open_board(game: Game) -> bool:
    """Open the Clan Games board from the village: the event button (the
    event buttons unfolded first if they're folded), or the caravan's
    "Choose". True once it shows."""
    game.refresh()
    if game.find(T.CG_TITLE) is not None:
        return True
    button = game.find(T.CG_ICON) if game.has(T.CG_ICON) else None
    if button is None and game.has(T.CG_UNFOLD) and game.click(T.CG_UNFOLD):
        game.wait(UNFOLD_WAIT)
        game.refresh()
        button = game.find(T.CG_ICON)
    if button is None and game.has(T.CG_CHOOSE):
        button = game.find(T.CG_CHOOSE)
    if button is None:
        return False
    game.tap_match(button)
    game.screen = None
    if game.wait_for(T.CG_TITLE, timeout=OPEN_WAIT, interval=BOARD_POLL) is None:
        return False
    _scroll["page"] = 0  # it opens at its top
    game.wait(TILES_POP_IN)
    game.refresh()
    return True


def close_board(game: Game) -> None:
    """Closes the Clan Games board (a few tries)."""
    from farmbot import screens

    for _ in range(3):
        game.refresh()
        if game.find(T.CG_TITLE) is None and game.find(T.CG_TRASH_TITLE) is None:
            return
        if not game.click(T.CG_CLOSE):
            break
        game.wait(BOARD_CLOSE_WAIT)
    screens.settle(game)


def _title(game: Game):
    return game.find(T.CG_TITLE)


# The stopwatch's hand turns, and the going challenge's picture can reach over
# it (Gold Grab's sack): it scores 0.72 and up, a board without one 0.56 at most.
GOING_SURE = 0.68


def _clock(game: Game):
    """The stopwatch on the going challenge's tile, if one is going."""
    return game.find(T.CG_GOING, threshold=GOING_SURE) if game.has(T.CG_GOING) else None


# Where the board is scrolled to, and the swipe that scrolled it (from the
# medals: they're only found on a board that opened at its top).
_scroll: dict = {"page": 0, "swipe": None}


def _show_page(game: Game, page: int) -> None:
    """Scroll the board to ``page`` (0 its top, 1 its end)."""
    swipe = _scroll["swipe"]
    if page == _scroll["page"] or swipe is None:
        return
    x, y1, y2 = swipe
    if page:
        game.swipe(x, y1, x, y2, 500)
    else:  # down, from inside the tiles (y2 is above them)
        game.swipe(x, y2 + SCROLL_BACK_INSIDE, x, y1 + SCROLL_BACK_INSIDE, 500)
    game.wait(SCROLL_WAIT, exact=True)
    game.screen = None
    game.refresh()
    _scroll["page"] = page


def read_tiles(game: Game, page: int = 0) -> list[Tile]:
    """The challenges in view that can be started (in colour: with one
    going, or just after one was trashed, they're grey), with their points."""
    screen = game.screen if game.screen is not None else game.refresh()
    font = game.vision.font(T.LOOT_FONT)
    tiles = []
    for medal in sorted(game.find_all(T.CG_MEDAL), key=lambda m: (round(m.y / 40), m.x)):
        x, y = medal.point
        bx, by, bw, bh = POINTS_FROM_MEDAL
        points = font.read_number(screen, Rect(x + bx, y + by, bw, bh))
        cx, cy = x + TILE_FROM_MEDAL[0], y + TILE_FROM_MEDAL[1]
        art = screen[max(0, cy - ART_HALF):cy + ART_HALF, max(0, cx - ART_HALF):cx + ART_HALF].copy()
        tiles.append(Tile((cx, cy), points, art, page=page, builder=is_builder_card(screen, (cx, cy))))
    return tiles


def is_builder_card(screen: np.ndarray, middle: tuple[int, int]) -> bool:
    """The card around ``middle`` is a Builder Base challenge's: its frame's
    sides are dark teal (a home card's are light blue; a grey card, on a
    board with one going, is neither)."""
    cx, cy = middle
    near, far = FRAME_SIDE
    top, bottom = max(0, cy - FRAME_TALL), cy + FRAME_TALL
    sides = [screen[top:bottom, max(0, cx - far):max(0, cx - near)], screen[top:bottom, cx + near:cx + far]]
    sides = [side for side in sides if side.size]
    if not sides:
        return False
    hsv = cv2.cvtColor(np.vstack([side.reshape(-1, 1, 3) for side in sides]), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    saturation, brightness = float(hsv[:, 1].mean()), float(hsv[:, 2].mean())
    return saturation >= BUILDER_FRAME[0] and brightness < BUILDER_FRAME[1]


def _popup_button(game: Game):
    for name in (T.CG_START, T.CG_TRASH):
        found = game.find(name)
        if found is not None:
            return found
    return None


def _close_popup(game: Game) -> None:
    """Tap the Challenges tab (already open): the challenge's window closes."""
    game.refresh()
    if _popup_button(game) is None:
        return
    if game.has(T.CG_CHALLENGES_TAB) and game.click(T.CG_CHALLENGES_TAB):
        for _ in range(6):
            game.wait(LOOK_POLL, exact=True)
            game.refresh()
            if _popup_button(game) is None:
                game.wait(CLOSE_SETTLE, exact=True)  # a tap while it fades is lost
                return


def _green(screen: np.ndarray, match) -> bool:
    part = screen[max(0, match.y - match.h // 2):match.y + match.h // 2, max(0, match.x - match.w // 2):match.x + match.w // 2]
    return part.size > 0 and float(cv2.cvtColor(part, cv2.COLOR_BGR2HSV)[..., 1].mean()) >= GREEN


def trash(game: Game) -> bool:
    """Trash the challenge whose window is open: Trash, then Okay."""
    if not game.click(T.CG_TRASH):
        return False
    if game.wait_for(T.CG_TRASH_TITLE, timeout=POPUP_WAIT, interval=LOOK_POLL) is None:
        return False
    if not game.click_when_visible(T.OKAY, timeout=TRASH_OKAY_TIMEOUT):
        return False
    game.wait(TRASHED_WAIT)
    game.refresh()
    return game.find(T.CG_TRASH_TITLE) is None

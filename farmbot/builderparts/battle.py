"""The builder battle around the troops: the opponent found, the base's middle, the stages and the ending."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from farmbot import human, result, text
from farmbot.builderparts.timings import RESULT_TIMEOUT, SEARCH_POLL, SETTLE_POLL, SURRENDER_TIMEOUT, SURRENDER_WAIT
from farmbot.config import BuilderConfig
from farmbot.game import Game, T, view_change, VIEW_STILL

MAP = np.array([(170, 468), (595, 140), (1020, 455), (600, 770)])


def base_centre(screen: np.ndarray) -> tuple[int, int]:
    """Where the enemy buildings are thickest: bright or warm pixels on the
    dull teal ground, inside the map."""
    hsv = cv2.cvtColor(screen, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 0, 151), (255, 255, 255))  # bright
    mask |= cv2.inRange(hsv, (0, 121, 0), (34, 255, 255)) | cv2.inRange(hsv, (131, 121, 0), (255, 255, 255))  # warm
    inside = np.zeros_like(mask)
    cv2.fillPoly(inside, [MAP], 255)
    mask &= inside
    mask[650:] = 0  # the Boost buttons
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    density = cv2.blur(mask.astype(np.float32), (121, 91))
    y, x = np.unravel_index(int(np.argmax(density)), density.shape)
    return int(x), int(y)


SEARCH_FOR = 60  # seconds the opponent search may take before it's cancelled and started again


def _opponent_found(game: Game, seconds: float | None = None) -> bool:
    """Whether the battle screen shows within ``seconds`` (SEARCH_FOR)."""
    from farmbot.tasks.village import attack_despite_obstructed_layout

    deadline = game.clock() + (SEARCH_FOR if seconds is None else seconds)
    while True:
        game.refresh()
        if game.find(T.BB_BATTLE_STARTS) or game.find(T.BB_BATTLE_ENDS):
            return True
        pressed = attack_despite_obstructed_layout(game)
        if game.clock() >= deadline:
            return False
        if pressed:
            continue
        game.wait(SEARCH_POLL)


def _rhythm_wait(game: Game, seconds: float, shortest: float = 0.85) -> None:
    """Wait about ``seconds``: exactly, or with "Battle rhythm varies" a
    little longer or shorter (never under ``shortest`` of it)."""
    varied = human.pause(game.rng, seconds, game.uses("battle_rhythm"), shortest=shortest)
    game.note("battle_rhythm", human.pause_extra(seconds, shortest=shortest), varied - seconds)
    if varied > 0:
        game.wait(varied, exact=True)


def _later(game: Game, seconds: float) -> float:
    """A battle's timing, ``seconds``: each battle its own, around it, with
    "Battle rhythm varies" (it adds no time: the battle plays on)."""
    return seconds * game.rng.uniform(*TIMING_SPREAD) if game.uses("battle_rhythm") else seconds


TIMING_SPREAD = (0.8, 1.25)
BANNER_THRESHOLD = 0.8  # "Battle starts in" scores 0.87+ on it, under 0.75 on "Battle ends in"


def stage_reset(game: Game) -> bool:
    """The first base fell and the second began: its "Battle starts in"
    countdown is up. (The cards alone can't tell: between the bases the
    survivors' cards look much like ready ones.)"""
    return game.has(T.BB_BATTLE_STARTS) and game.find(T.BB_BATTLE_STARTS, threshold=BANNER_THRESHOLD) is not None


@dataclass
class BattleResult:
    stages: int  # bases attacked (2 = the first fell and the second was played)
    screen: np.ndarray | None = None  # the result screen (damage, stars, rewards)
    stars: int | None = None  # the stars (0-6) and Overall Damage (%, both bases together: up to 200) as last
    damage: int | None = None  # seen in the battle, a second or so before its end (None: not read)


def end_battle(game: Game) -> bool:
    """Press End Battle (and Okay, if it asks) and wait for the result.
    True once the result's Return Home shows."""
    if not game.has(T.END_BATTLE) or not game.click(T.END_BATTLE):
        return False
    game.wait(SURRENDER_WAIT)
    if game.has(T.SURRENDER_OK):
        game.click_when_visible(T.SURRENDER_OK, timeout=SURRENDER_TIMEOUT)
    return game.wait_for(T.BB_RETURN_HOME, timeout=RESULT_TIMEOUT) is not None


HOME_SETTLE = 5.0  # s at most for the clouds to clear off the village after a battle


def _settle_home(game: Game) -> None:
    """Back from a battle the Battle button shows through the clouds while
    they still clear: wait until two looks agree. A pinch (the zoom-out
    that follows) made while they move lands as a one-finger drag."""
    before = game.refresh()
    deadline = game.clock() + HOME_SETTLE
    while game.clock() < deadline:
        game.wait(SETTLE_POLL, exact=True)
        after = game.refresh()
        if view_change(before, after) < VIEW_STILL:
            return
        before = after


def end_reached(screen: np.ndarray, cfg: BuilderConfig, font: text.Font | None) -> str | None:
    """Why the battle should end now, by ``end_at_damage`` or ``end_at_stars``
    (the Overall Damage, both bases together, and the stars so far, bottom
    right); None while neither is reached or can be read."""
    wanted = round(cfg.end_at_damage * 100)
    if wanted and font is not None:
        damage = result.overall_damage(screen, font, most=200)
        if damage is not None and damage >= wanted:
            return "%d%% damage reached (Builder base → Attacking → More battle options → End at this damage: %d%%; 0 turns it " \
                   "off)" % (damage, wanted)
    if cfg.end_at_stars:
        lit = result.battle_stars(screen)
        stars = None if lit is None else result.stars_earned(lit, builder=True)
        if stars is not None and stars >= cfg.end_at_stars:
            return "%d star%s earned (Builder base → Attacking → More battle options → End at this many stars: %d; 0 turns it " \
                   "off)" % (stars, "" if stars == 1 else "s", cfg.end_at_stars)
    return None

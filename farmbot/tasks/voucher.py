"""Claiming a reward link in the game (December 2026).

The link opened in the game shows "Claim Reward: Do you wish to claim your
reward now?" (Cancel, Claim) over the village. After Claim comes "Reward
Received", or "Claiming Voucher failed" with why: "Voucher already claimed"
when the account has had it, "Voucher is expired" for an old event's, "Error
in voucher code" for one that doesn't exist. All have an Okay.
"""

from __future__ import annotations

import logging

from farmbot import rewards
from farmbot.game import Game, T

log = logging.getLogger(__name__)

NEEDED = (T.VOUCHER_TITLE, T.VOUCHER_CLAIM, T.VOUCHER_RECEIVED, T.VOUCHER_FAILED, T.VOUCHER_ALREADY,
          T.VOUCHER_EXPIRED, T.VOUCHER_WRONG, T.OKAY)
# Why the game said no, by the line it shows.
WHY = {T.VOUCHER_ALREADY: rewards.ALREADY, T.VOUCHER_EXPIRED: rewards.EXPIRED, T.VOUCHER_WRONG: rewards.WRONG}

# Timings, in seconds.
OPEN_WAIT = 12.0  # for the question to show (0.7 live)
ANSWER_WAIT = 12.0  # for the game's answer after Claim (0.6 live)
POLL = 0.4
SETTLE = 0.6  # for a window to be at rest, or gone


def can_claim(game: Game) -> bool:
    """The pictures are there, and links can be opened on the emulator (ADB)."""
    return getattr(game.device, "open_link", None) is not None and all(game.has(name) for name in NEEDED)


def _wait(game: Game, names: tuple[str, ...], timeout: float) -> str | None:
    """The first of ``names`` to show."""
    until = game.clock() + timeout
    while True:
        game.refresh()
        for name in names:
            if game.find(name) is not None:
                return name
        if game.clock() >= until:
            return None
        game.wait(POLL)


def claim(game: Game, reward: rewards.Reward, package: str) -> str:
    """Open ``reward``'s link in the game and claim it for the account playing.
    What it ended in: one of :data:`rewards.ENDS`."""
    if reward.kind != rewards.VOUCHER or not rewards.safe(reward.kind, reward.url):
        raise ValueError("not one of Supercell's voucher links")
    game.device.open_link(reward.url, package)
    seen = _wait(game, (T.VOUCHER_TITLE, T.VOUCHER_FAILED), OPEN_WAIT)
    if seen is None:
        return rewards.NOTHING
    game.wait(SETTLE)  # (it fades in)
    if seen == T.VOUCHER_TITLE:
        game.refresh()
        if not game.click(T.VOUCHER_CLAIM):
            raise RuntimeError("the reward's Claim button wasn't found")
        seen = _wait(game, (T.VOUCHER_RECEIVED, T.VOUCHER_FAILED), ANSWER_WAIT)
        if seen is None:
            return rewards.NOTHING
        game.wait(SETTLE)
    game.refresh()
    if seen == T.VOUCHER_RECEIVED:
        ended = rewards.CLAIMED
    else:
        ended = next((why for name, why in WHY.items() if game.find(name) is not None), rewards.REFUSED)
    game.click(T.OKAY)
    game.wait(SETTLE)
    return ended

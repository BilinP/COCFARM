"""Rule-based (offline, no AI) Setup Assistant for COCFARM.

Recommends settings from the Town Hall and a goal, and says which of the
settings there are get in each other's way. Problems in a pasted log are told
by ``farmbot/knownfixes.py``.
"""

from __future__ import annotations

import copy
from typing import Any

from farmbot.config import Config, MAX_TOWN_HALL, town_hall_minimums

GOALS: dict[str, str] = {
    "balanced": "Balanced farming",
    "gold": "Focus on gold",
    "elixir": "Focus on elixir",
    "dark": "Focus on dark elixir",
    "walls": "Upgrade walls fast",
    "casual": "Human-like / casual",
}

BUSY_MODES: dict[str, str] = {
    "keep": "Keep farming",
    "fill": "Fill, then close",
    "pause": "Close the game",
    "close": "Close COCFARM",
}

BUSY_SETTINGS = {"fill": "upgrade.fill_then_pause", "pause": "upgrade.pause_when_idle", "close": "upgrade.wake_up"}
DARK_FROM = 7  # the Town Hall dark elixir comes with

Change = tuple[str, Any, Any, str]  # (path, old_value, new_value, reason)
Finding = tuple[str, str, str]     # (severity, title, suggestion)


def get_path(config: Config, path: str) -> Any:
    obj: Any = config
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


def set_path(config: Config, path: str, value: Any) -> None:
    parts = path.split(".")
    obj: Any = config
    for part in parts[:-1]:
        obj = getattr(obj, part)
    setattr(obj, parts[-1], copy.deepcopy(value))


def recommend(config: Config, town_hall: int, goal: str = "balanced", include_builder: bool = True,
              close_when_busy: str = "keep", known_town_hall: int | None = None) -> list[Change]:
    """The ``(path, old, new, reason)`` changes that differ from ``config``.
    ``known_town_hall``: the account's own, when it's been read."""
    th = max(1, min(MAX_TOWN_HALL, int(town_hall)))
    base = town_hall_minimums(th)
    gold, elixir = base["gold"], base["elixir"]
    dark = 0
    desired: list[tuple[str, Any, str]] = []
    if goal == "gold":
        gold, elixir = max(gold, 100_000), 0
        why = "Only gold decides which bases are attacked"
    elif goal == "elixir":
        gold, elixir = 0, max(elixir, 100_000)
        why = "Only elixir decides which bases are attacked"
    elif goal == "dark" and th >= DARK_FROM:
        gold, elixir, dark = 0, 0, 2_000
        why = "Only dark elixir decides which bases are attacked"
    else:
        why = f"Suggested for Town Hall {th}"
    # Set by hand, or the bot fits the minimums to the Town Hall again. Left to follow it
    # where they're just what it suggests.
    follows = known_town_hall in (None, th) and {"gold": gold, "elixir": elixir, "dark": dark} == base
    desired += [("search.min_gold", gold, why), ("search.min_elixir", elixir, why), ("search.min_dark", dark, why),
                ("search.minimums_by_hand", not follows, "The amounts follow your Town Hall" if follows else
                 "Keeps these amounts instead of the ones for your Town Hall"),
                ("search.match_any", False, "A base needs every amount set")]
    if goal == "dark":
        desired.append(("attack.dark_run", th >= DARK_FROM, "Quick attacks on the dark elixir drills"
                        if th >= DARK_FROM else "Dark elixir comes with Town Hall 7"))
    elif goal == "walls":
        desired += [("walls.enabled", True, "Spends the loot on walls"),
                    ("walls.only_when_full", False, "Walls as soon as there's loot for one")]
    elif goal == "balanced":
        desired += [("upgrade.enabled", True, "Keeps your builders busy"),
                    ("walls.only_when_full", True, "Walls only get what the upgrades leave")]
    elif goal == "casual":
        desired.append(("human.enabled", True, "Plays with pauses, like a person"))

    if include_builder:
        desired.append(("bot.mode", "auto", "Goes to the builder base once the home storages are full"))
        if not config.bot.stop_when_full:  # (needed by Auto switch: what makes it go)
            desired.append(("bot.stop_when_full", ["gold", "elixir"], "What makes it go to the other village"))
        desired.append(("builder.upgrade", True, "Keeps the builder base's builders busy"))
    else:
        desired.append(("bot.mode", "home", "Stays in the home village"))

    for key, path in BUSY_SETTINGS.items():
        desired.append((path, key == close_when_busy, ""))  # (the window says it)
    if close_when_busy != "keep":
        desired.append(("bot.read_village", True, "Tells it when the upgrades are done"))
        if goal != "balanced" and not (config.upgrade.enabled or config.builder.upgrade or include_builder):
            desired.append(("upgrade.enabled", True, "Without upgrades there's nothing to close for"))

    return [(path, old, new, reason) for path, new, reason in desired if (old := get_path(config, path)) != new]


def changed(config: Config, changes: list[Change]) -> Config:
    """A copy of ``config`` with ``changes`` made."""
    new = copy.deepcopy(config)
    for path, _, value, _ in changes:
        set_path(new, path, value)
    return new


def busy_mode(config: Config) -> str:
    """Which of BUSY_MODES ``config`` has now."""
    return next((key for key, path in BUSY_SETTINGS.items() if get_path(config, path)), "keep")


def check_conflicts(config: Config, town_hall: int | None = None) -> list[Finding]:
    """The settings that get in each other's way, or miss what they need."""
    found: list[Finding] = []
    u = config.upgrade
    closes = u.fill_then_pause or u.pause_when_idle or u.wake_up
    if closes and not config.bot.read_village:
        found.append(("warning", "Closing while every builder is busy needs the village data",
                      "Turn on Read the village data once a day, so COCFARM knows when the upgrades are done."))
    if closes and not (u.enabled or config.builder.upgrade):
        found.append(("warning", "It never closes: upgrades are off",
                      "Turn on upgrades, or pick Keep farming for when every builder is busy."))
    if config.walls.enabled and not config.walls.only_when_full and u.fill_then_pause:
        found.append(("warning", "Walls spend the loot that Fill, then close waits for",
                      "Set walls to wait for full storages."))
    elif config.walls.enabled and not config.walls.only_when_full and u.enabled:
        found.append(("info", "Walls and upgrades spend the same loot",
                      "Set walls to wait for full storages if upgrades should come first."))
    s = config.search
    if not s.maintain_only and not (s.min_gold or s.min_elixir or s.min_dark):
        found.append(("info", "Every loot minimum is 0", "It attacks the first base it sees, rich or poor."))
    if town_hall is not None and town_hall < DARK_FROM and (config.attack.dark_run or s.min_dark):
        found.append(("warning", "Your Town Hall has no dark elixir yet",
                      "Turn off dark elixir runs and set the dark elixir minimum to 0 until Town Hall 7."))
    return found

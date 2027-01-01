"""Rule-based (offline, no AI) Setup Assistant for COCFARM.

Recommends existing config values from Town Hall + goal, checks for common
conflicts or missing prerequisites, diagnoses known log errors, and applies /
restores snapshots without modifying the config schema.
"""

from __future__ import annotations

import copy
import re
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
    "fill": "Fill, then close game",
    "pause": "Close game when busy",
}

Change = tuple[str, Any, Any, str]  # (path, old_value, new_value, reason)
Finding = tuple[str, str, str]     # (severity, title, suggestion)
Diagnosis = tuple[str, str]        # (issue, fix)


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


def recommend(
    config: Config,
    town_hall: int,
    goal: str = "balanced",
    include_builder: bool = True,
    close_when_busy: str = "keep",
) -> list[Change]:
    """Return suggested ``(path, old, new, reason)`` changes that differ from ``config``."""
    th = max(1, min(MAX_TOWN_HALL, int(town_hall)))
    base = town_hall_minimums(th)
    desired: list[tuple[str, Any, str]] = []

    gold, elixir, dark = base.get("gold", 0), base.get("elixir", 0), base.get("dark", 0)
    if goal == "gold":
        desired.append(("search.min_gold", max(gold, 100_000), f"TH{th} gold farming minimum"))
        desired.append(("search.min_elixir", 0, "Focus on gold without skipping good gold bases"))
        desired.append(("search.min_dark", 0, "Focus on gold first"))
        desired.append(("search.match_any", False, "Require the gold minimum on every base"))
    elif goal == "elixir":
        desired.append(("search.min_gold", 0, "Focus on elixir without skipping good elixir bases"))
        desired.append(("search.min_elixir", max(elixir, 100_000), f"TH{th} elixir farming minimum"))
        desired.append(("search.min_dark", 0, "Focus on elixir first"))
        desired.append(("search.match_any", False, "Require the elixir minimum on every base"))
    elif goal == "dark":
        desired.append(("search.min_gold", 0, "Prioritize dark elixir over gold"))
        desired.append(("search.min_elixir", 0, "Prioritize dark elixir over elixir"))
        if th >= 7:
            desired.append(("search.min_dark", max(dark, 2_000), f"TH{th} dark elixir target"))
            desired.append(("attack.dark_run", True, "Use fast dark elixir drill runs"))
        else:
            desired.append(("search.min_dark", 0, "Dark elixir unlocks at Town Hall 7"))
            desired.append(("attack.dark_run", False, "Dark elixir unlocks at Town Hall 7"))
    else:
        desired.append(("search.min_gold", gold, f"Suggested minimum for Town Hall {th}"))
        desired.append(("search.min_elixir", elixir, f"Suggested minimum for Town Hall {th}"))
        desired.append(("search.min_dark", dark if th >= 7 else 0,
                        f"Suggested dark minimum for Town Hall {th}" if th >= 7 else "Dark elixir unlocks at TH7"))
        desired.append(("search.match_any", False, "Check all active loot minimums"))

    if goal == "walls":
        desired.append(("walls.enabled", True, "Enable automatic wall upgrades"))
        desired.append(("walls.only_when_full", False, "Spend loot on walls right away"))
    elif goal == "balanced":
        desired.append(("upgrade.enabled", True, "Keep home village builders busy"))
        desired.append(("walls.only_when_full", True, "Upgrade walls only after storages are full"))
    elif goal == "casual":
        desired.append(("human.enabled", True, "Use human-like pacing and breaks"))

    if include_builder:
        desired.append(("bot.mode", "auto", "Switch to Builder Base when home storages are full"))
        desired.append(("builder.upgrade", True, "Keep Builder Base upgrades running"))
    else:
        desired.append(("bot.mode", "home", "Stay in Home Village only"))

    if close_when_busy == "fill":
        desired.append(("upgrade.fill_then_pause", True, "Fill storages before closing the game when busy"))
        desired.append(("upgrade.pause_when_idle", False, "Only one busy-builder mode should be active"))
        desired.append(("upgrade.wake_up", False, "Only one busy-builder mode should be active"))
        desired.append(("bot.read_village", True, "Needed to know when upgrades finish"))
        desired.append(("bot.keep_on_when_full", False, "Allow closing the game once storages are full"))
    elif close_when_busy == "pause":
        desired.append(("upgrade.pause_when_idle", True, "Close the game until the next upgrade finishes"))
        desired.append(("upgrade.fill_then_pause", False, "Only one busy-builder mode should be active"))
        desired.append(("upgrade.wake_up", False, "Only one busy-builder mode should be active"))
        desired.append(("bot.read_village", True, "Needed to know when upgrades finish"))
        desired.append(("bot.keep_on_when_full", False, "Allow closing the game while busy"))
    else:
        desired.append(("upgrade.fill_then_pause", False, "Keep farming while builders are busy"))
        desired.append(("upgrade.pause_when_idle", False, "Keep farming while builders are busy"))

    changes: list[Change] = []
    for path, new, reason in desired:
        old = get_path(config, path)
        if old != new:
            changes.append((path, old, new, reason))
    return changes


def apply_changes(config: Config, changes: list[Change]) -> dict[str, Any]:
    """Apply ``changes`` and return a snapshot of previous values for restore."""
    snapshot = {path: copy.deepcopy(get_path(config, path)) for path, _, _, _ in changes}
    for path, _, new, _ in changes:
        set_path(config, path, new)
    return snapshot


def restore_snapshot(config: Config, snapshot: dict[str, Any]) -> None:
    """Restore values previously captured by :func:`apply_changes`."""
    for path, old in snapshot.items():
        set_path(config, path, old)


def check_conflicts(config: Config) -> list[Finding]:
    """Detect common conflicting or incomplete settings without AI."""
    findings: list[Finding] = []
    u = config.upgrade
    active_busy = [name for name, on in (
        ("fill_then_pause", u.fill_then_pause),
        ("pause_when_idle", u.pause_when_idle),
        ("wake_up", u.wake_up),
    ) if on]
    if len(active_busy) > 1:
        findings.append((
            "warning",
            "Multiple busy-builder modes enabled",
            f"Only one of {', '.join(active_busy)} should be active at a time.",
        ))
    if (u.fill_then_pause or u.pause_when_idle or u.wake_up) and not config.bot.read_village:
        findings.append((
            "warning",
            "Busy-builder rest needs village data",
            "Enable bot.read_village so COCFARM can see when upgrades finish.",
        ))
    if (u.fill_then_pause or u.pause_when_idle) and config.bot.keep_on_when_full:
        findings.append((
            "warning",
            "keep_on_when_full prevents closing",
            "Disable bot.keep_on_when_full if you want the game to close when storages are full.",
        ))
    if config.walls.enabled and not config.walls.only_when_full and u.enabled:
        findings.append((
            "info",
            "Walls spend loot before storages fill",
            "Enable walls.only_when_full if you want to prioritize buildings/heroes over walls.",
        ))
    if config.schedule.enabled and not config.schedule.active_hours:
        findings.append((
            "warning",
            "Schedule is on with no active hours",
            "Add at least one hour to schedule.active_hours or turn schedule.enabled off.",
        ))
    if config.search.min_gold == 0 and config.search.min_elixir == 0 and config.search.min_dark == 0:
        findings.append((
            "info",
            "All loot minimums are 0",
            "The bot will attack the very first base it sees. Run the Setup Wizard for Town Hall suggestions.",
        ))
    if config.attack.dark_run and config.storage.dark == 0 and config.search.min_dark == 0:
        findings.append((
            "info",
            "Dark elixir run is enabled",
            "Make sure this account is Town Hall 7+ (dark elixir isn't available earlier).",
        ))
    return findings


_LOG_RULES: tuple[tuple[str, str, str], ...] = (
    (
        r"Android is in German|de-DE",
        "Emulator Android language is German",
        "Open Clash of Clans → Settings (gear) → Language → English. COCFARM reads English game buttons.",
    ),
    (
        r"Internal C\+\+ object \(InfoBadge\) already deleted",
        "Deleted InfoBadge eventFilter error",
        "Fixed in v1.17.1+ by detaching TabBadge event filters and checking shiboken6.isValid().",
    ),
    (
        r"no attribute '_by_keys'|no attribute '_ring'",
        "FarmbotWindow focus state initialization error",
        "Fixed in v1.17.1+ by initializing _by_keys and _ring before installing the event filter.",
    ),
    (
        r"adb timed out|Lost the connection",
        "ADB connection dropped or timed out",
        "Restart the emulator instance or reduce simultaneous instances to lower CPU/RAM load.",
    ),
    (
        r"StuckError: couldn't get back to a village",
        "Bot got stuck on an unrecognized screen",
        "Check the saved screenshot under screens/errors/. Event popups like 'Tap!' are handled in v1.17.3+.",
    ),
    (
        r"window scale 0\.\d+|screen \d+x\d+",
        "Possible display scaling mismatch",
        "Verify the emulator is set to 860×672, DPI 240, and check Windows display scaling.",
    ),
    (
        r"no Data Export in More Settings",
        "Village data export not found",
        "Normal on some accounts or lower THs; automatic upgrades/timers work best when Data Export is available.",
    ),
    (
        r"Storage full \(both villages\)",
        "Both villages have full storages",
        "Expected while keep_on_when_full is on. Turn it off or enable fill_then_pause to close the game.",
    ),
)


def diagnose_log(text: str) -> list[Diagnosis]:
    """Match common COCFARM log lines and return ``(issue, fix)`` suggestions."""
    results: list[Diagnosis] = []
    for pattern, issue, fix in _LOG_RULES:
        if re.search(pattern, text, re.IGNORECASE):
            results.append((issue, fix))
    return results

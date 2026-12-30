"""Clash of Clans reward links: what's free to claim now, from the coc-rewards
API (https://github.com/BilinP/coc-rewards, its API.md): a small public file,
refreshed every hour, no key. Nothing about the player is sent.

Whatever the file says, only Supercell's own links are kept: see :func:`safe`.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

BASES = ("https://cdn.jsdelivr.net/gh/BilinP/coc-rewards@main",
         "https://raw.githubusercontent.com/BilinP/coc-rewards/main")  # (tried when the first doesn't answer)
PATH = "/api/v1/rewards.json"
TIMEOUT = 15  # s
MAX_READ = 1 << 20  # bytes: the file is ~15 KB
MAX_LINKS = 200
KEEP = 15 * 60  # s an answer is good for: the API asks for no more than that
MIN_GAP = 60  # s between two tries, however often Refresh is pressed
VOUCHER, STORE = "voucher", "store_gift"

log = logging.getLogger(__name__)

_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_SAFE = {VOUCHER: re.compile(rf"https://link\.clashofclans\.com/(?:[a-z]{{2}}/)?\?action=voucher&code={_UUID}"),
         STORE: re.compile(r"https://store\.supercell\.com/clashofclans/product/[\w-]+/[\w-]+", re.ASCII)}


class RewardsError(Exception):
    """The list couldn't be read (in plain words)."""


@dataclass(frozen=True)
class Reward:
    kind: str  # VOUCHER: opens in the game; STORE: on the Supercell Store
    label: str
    url: str
    posted: date | None = None
    expires: date | None = None  # its last day, if a site gives one

    @property
    def code(self) -> str:
        """What tells it from every other link."""
        return re.split(r"[=/]", self.url)[-1].lower()


def safe(kind: str, url: str) -> bool:
    """Is ``url`` one of Supercell's own reward links, and nothing else?"""
    pattern = _SAFE.get(kind)
    return pattern is not None and pattern.fullmatch(url) is not None


def _day(text: object) -> date | None:
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        return None


def _label(text: object) -> str:
    """As the site wrote it, on one line and without what Qt would take for markup."""
    return " ".join(re.sub(r"[<>]", " ", str(text or "")).split())[:120]


def parse(body: bytes, today: date | None = None) -> list[Reward]:
    """The links in the API's answer that can still be claimed, in its order (newest first)."""
    try:
        items = json.loads(body.decode("utf-8"))["data"]
        if not isinstance(items, list):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise RewardsError("The list of reward links couldn't be read.") from exc
    today = today or datetime.now(timezone.utc).date()
    found: dict[str, Reward] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        kind, url, ends = str(item.get("kind")), str(item.get("url")), _day(item.get("expires"))
        if not safe(kind, url) or url in found or (ends is not None and ends < today):
            continue
        found[url] = Reward(kind, _label(item.get("label")) or "Reward", url, _day(item.get("posted")), ends)
        if len(found) == MAX_LINKS:
            break
    return list(found.values())


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "COCFARM"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        body = response.read(MAX_READ + 1)
    if len(body) > MAX_READ:
        raise OSError("far more than a list of links")
    return body


def fetch(get: Callable[[str], bytes] | None = None) -> list[Reward]:
    """The links from the API now, from the second address if the first one fails."""
    for base in BASES:
        try:
            return parse((get or _get)(base + PATH))
        except (OSError, RewardsError):  # (URLError, HTTPError and timeouts are OSErrors)
            continue
    raise RewardsError("Couldn't get the reward links. Check your internet connection.")


@dataclass(frozen=True)
class Answer:
    rewards: tuple[Reward, ...]
    at: float  # when they were read (time.time())
    error: str = ""  # why the last try failed: these are the ones from before


_lock = threading.Lock()  # (every farm's window has the page: they share one answer)
_last: Answer | None = None
_tried = 0.0


def latest(force: bool = False, now: Callable[[], float] = time.time) -> Answer:
    """The links, asked for again once the last answer is :data:`KEEP` old
    (``force``: :data:`MIN_GAP`). A try that fails leaves the ones it had."""
    global _last, _tried
    with _lock:
        if _last is None or now() - _tried >= (MIN_GAP if force or _last.error else KEEP):
            _tried = now()
            try:
                _last = Answer(tuple(fetch()), _tried)
            except RewardsError as exc:
                _last = Answer(_last.rewards if _last else (), _last.at if _last else 0.0, str(exc))
        return _last


# ---- which are claimed, for each account
FILE = "rewards.json"
# What trying a link in the game ended in. NOTHING: it showed no window; REFUSED: it said no, for a reason not known.
CLAIMED, ALREADY, EXPIRED, WRONG, REFUSED, NOTHING = "claimed", "already", "expired", "wrong", "refused", "nothing"
ENDS = {CLAIMED: "claimed", ALREADY: "claimed before", EXPIRED: "expired", WRONG: "not a working link",
        REFUSED: "refused by the game", NOTHING: "nothing showed in the game"}
HAVE = (CLAIMED, ALREADY)  # the account has it
DEAD = (EXPIRED, WRONG)  # no account can have it any more
TRIES = 3  # of a link that ended in REFUSED or NOTHING
TRY_AGAIN = timedelta(days=1)
MOST_KEPT = 500  # links remembered for an account


def kept_path(village: "str | Path | None") -> Path | None:
    """Beside the account's village export: ``x.village.json`` -> ``x.rewards.json``."""
    if village is None:
        return None
    p = Path(village)
    return p.with_name(p.name[:-len("village.json")] + FILE if p.name.endswith("village.json") else FILE)


def load_kept(path: Path) -> dict[str, dict]:
    """What came of each link (its code) the account tried; {} if there's nothing to read."""
    try:
        told = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in told.items() if isinstance(v, dict)} if isinstance(told, dict) else {}


def save_kept(path: Path, kept: dict[str, dict]) -> None:
    newest = sorted(kept.items(), key=lambda kv: str(kv[1].get("at")))[-MOST_KEPT:]
    try:
        path.write_text(json.dumps(dict(newest), indent=1), encoding="utf-8")
    except OSError as exc:
        log.info("Couldn't keep which reward links are claimed: %s", exc)


def note(kept: dict[str, dict], reward: Reward, ended: str, now: datetime) -> None:
    tries = kept.get(reward.code, {}).get("tries")
    kept[reward.code] = {"ended": ended, "at": now.isoformat(timespec="seconds"),
                         "tries": (tries if isinstance(tries, int) else 0) + 1}


def ended(kept: dict[str, dict], reward: Reward) -> str | None:
    """What it ended in for the account (one of :data:`ENDS`), or None: not tried."""
    told = kept.get(reward.code, {}).get("ended")
    return told if told in ENDS else None


def due(kept: dict[str, dict], reward: Reward, now: datetime) -> bool:
    """Whether to try ``reward`` now: neither claimed nor dead, and not refused lately or too often."""
    told, last = kept.get(reward.code), ended(kept, reward)
    if told is None or last is None:
        return True
    if last in HAVE or last in DEAD or not isinstance(told.get("tries"), int) or told["tries"] >= TRIES:
        return False
    try:
        return now - datetime.fromisoformat(str(told.get("at"))) >= TRY_AGAIN
    except (ValueError, TypeError):
        return True


# ---- what a link gives
# Each picture (assets/rewards) and the words in a label it's for. The first that fits: a "Rune of Elixir" is a
# rune, and a kind that has no picture of its own yet ("Book of ...") gets its family's.
ITEMS = tuple((name, re.compile(rf"\b(?:{words})\b", re.I)) for name, words in (
    ("rune_of_builder_gold", r"runes? of builder gold"), ("rune_of_builder_elixir", r"runes? of builder elixir"),
    ("rune_of_dark_elixir", r"runes? of dark elixir"), ("rune_of_elixir", r"runes? of elixir"), ("rune_of_gold", r"runes?"),
    ("book_of_building", r"books? of building"), ("book_of_fighting", r"books? of fighting"),
    ("book_of_heroes", r"books? of heroes"), ("book_of_spells", r"books? of spells"), ("book_of_everything", r"books?"),
    ("hammer_of_fighting", r"hammers? of fighting"), ("hammer_of_heroes", r"hammers? of heroes"),
    ("hammer_of_spells", r"hammers? of spells"),
    ("treasure_chest_legendary", r"legendary (?:\w+ )?chests?"), ("treasure_chest_epic", r"epic (?:\w+ )?chests?"),
    ("treasure_chest_rare", r"rare (?:\w+ )?chests?"), ("treasure_chest_common", r"chests?"),
    ("hammer_of_building", r"hammers?"),
    ("builder_potion", r"builder potions?"), ("clock_tower_potion", r"clock tower potions?"),
    ("hero_potion", r"hero potions?"), ("pet_potion", r"pet potions?"), ("power_potion", r"power potions?"),
    ("research_potion", r"research potions?"), ("resource_potion", r"resource potions?"),
    ("super_potion", r"super potions?"), ("potion", r"potions?"),
    ("builder_bite", r"builder bites?"), ("clan_castle_cake", r"(?:clan castle )?cakes?"), ("loot_cart_lolly", r"loll(?:y|ies)"),
    ("power_pancakes", r"pancakes?"), ("star_bonus_snack", r"star bonus snacks?"), ("study_soup", r"soups?"),
    ("training_treat", r"treats?"), ("battle_bake", r"bakes?"), ("mighty_morsel", r"morsels?|snacks?"),
    ("glowy_ore", r"glowy ores?"), ("starry_ore", r"starry ores?"), ("shiny_ore", r"ores?"),
    ("builder_star_jar", r"star jars?"), ("shovel_of_obstacles", r"shovels?"), ("wall_ring", r"rings?"),
    ("shield_banner", r"banners?"), ("clashmas_sleigh", r"sleighs?"), ("scenery", r"scener(?:y|ies)|decorations?|statues?"),
    ("raid_medal", r"raid medals?"), ("gem", r"gems?"),
    # (An event's own "Sweet Elixir" or "Cookie Medals" are neither of these: a gift.)
    ("gift", r"(?:sweet|sour) elixir|medals?"),
    ("dark_elixir", r"dark elixir"), ("elixir", r"elixir"), ("gold", r"gold")))


def items(reward: Reward) -> list[str]:
    """What it gives, as :data:`ITEMS`' names, in the label's order ("gift" for what isn't known)."""
    found = [next((name for name, words in ITEMS if words.search(part)), "gift") for part in re.split(r"\+|\band\b|,(?!\d)", reward.label)
             if part.strip()]
    return list(dict.fromkeys(found)) or ["gift"]

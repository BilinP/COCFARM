"""Clash of Clans reward links: what's free to claim now, from the coc-rewards
API (https://github.com/BilinP/coc-rewards, its API.md): a small public file,
refreshed every hour, no key. Nothing about the player is sent.

Whatever the file says, only Supercell's own links are kept: see :func:`safe`.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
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

"""Who may open the browser page (farmbot/web.py): the signed-in devices.

A device signs in once with a code shown on the PC (Settings → App →
Devices): it works for one device, for two minutes, and is gone after a few
wrong tries. This PC's own browser gets a one-time ticket instead. Either
way the browser is given a random key in a cookie; only the key's hash is
kept here (``web-devices.json`` beside the settings), so the file lets
nobody in. A device not seen for a week, or signed in a month ago, has to
sign in again, and any can be signed out from the PC.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

FILE = "web-devices.json"
CODE_LASTS = 120  # seconds
CODE_TRIES = 5  # wrong ones, from anyone, before the code is gone
TICKET_LASTS = 60  # seconds
UNSEEN = 7 * 86400  # seconds without a look at the page before a device is signed out
LONGEST = 30 * 86400  # ...and since it signed in, however often it looks
MOST = 20  # devices (the one unseen the longest makes room)
SEEN_EVERY = 3600  # seconds between writes of when a device was last seen


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def form_key(key: str) -> str:
    """What the page's forms carry for the device with ``key``: made from it, but it can't be turned back."""
    return hmac.new(key.encode("utf-8", "replace"), b"cocfarm form", hashlib.sha256).hexdigest()


def device_name(agent: str) -> str:
    """What to call a browser, from what it says it is. Only ever these words: the text itself is the visitor's."""
    kind = next((name for word, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android device"),
                                         ("Windows", "Windows PC"), ("Macintosh", "Mac or iPad"),
                                         ("Linux", "Linux PC")) if word in agent), "Unknown device")
    browser = next((name for word, name in (("Edg", "Edge"), ("OPR/", "Opera"), ("Firefox", "Firefox"),
                                            ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"),
                                            ("Safari", "Safari")) if word in agent), "")
    return f"{kind}, {browser}" if browser else kind


class Devices:
    """The signed-in devices, and the code or ticket the next one signs in with. Safe from any thread."""

    def __init__(self, path: str | Path | None = None, now: Callable[[], float] = time.time):
        self.path, self.now = Path(path) if path else None, now
        self._lock = threading.RLock()
        self._code: tuple[str, float] | None = None  # (its hash, when it runs out)
        self._tries = 0
        self._tickets: dict[str, float] = {}  # hash -> when it runs out
        self._all: dict[str, dict] = {}  # the key's hash -> {name, since, seen}
        try:
            if self.path and self.path.exists():
                kept = json.loads(self.path.read_text("utf-8"))
                self._all = {str(k): {"name": str(d["name"])[:60], "since": float(d["since"]), "seen": float(d["seen"])}
                             for k, d in kept.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log.warning("Signed-in devices not read, so they have to sign in again: %s", exc)
            self._all = {}

    def _save(self) -> None:
        if self.path is None:
            return
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(self._all), "utf-8")
            os.replace(temp, self.path)
        except OSError as exc:
            log.warning("Signed-in devices not saved: %s", exc)

    # ---- signing in
    def new_code(self) -> str:
        """A new code, as shown on the PC (the one before it stops working)."""
        code = f"{secrets.randbelow(10 ** 8):08d}"
        with self._lock:
            self._code, self._tries = (_hash(code), self.now() + CODE_LASTS), 0
        return f"{code[:4]} {code[4:]}"

    def cancel_code(self) -> None:
        with self._lock:
            self._code = None

    def code_left(self) -> int:
        """Seconds the code still works for (0: there's none)."""
        with self._lock:
            return max(0, round(self._code[1] - self.now())) if self._code else 0

    def new_ticket(self) -> str:
        """For this PC's own browser: signs it in once, right away."""
        ticket = secrets.token_urlsafe(32)
        with self._lock:
            self._tickets = {t: end for t, end in self._tickets.items() if end > self.now()}
            self._tickets[_hash(ticket)] = self.now() + TICKET_LASTS
        return ticket

    def use_code(self, typed: str, name: str) -> str | None:
        """The new device's key, if ``typed`` is the code."""
        digits = "".join(c for c in typed if c in "0123456789")
        with self._lock:
            if not self.code_left():
                self._code = None
                return None
            if not hmac.compare_digest(_hash(digits), self._code[0]):
                self._tries += 1
                if self._tries >= CODE_TRIES:
                    self._code = None
                    log.warning("Dashboard in a browser: %d wrong codes, so the code was cancelled", CODE_TRIES)
                return None
            self._code = None
            return self._sign_in(name)

    def use_ticket(self, ticket: str, name: str) -> str | None:
        with self._lock:
            end = self._tickets.pop(_hash(ticket), 0)
            return self._sign_in(name) if end > self.now() else None

    def _sign_in(self, name: str) -> str:
        key, now = secrets.token_urlsafe(32), self.now()
        while len(self._all) >= MOST:
            del self._all[min(self._all, key=lambda k: self._all[k]["seen"])]
        self._all[_hash(key)] = {"name": name, "since": now, "seen": now}
        self._save()
        log.info("Dashboard in a browser: signed in: %s", name)
        return key

    # ---- signed in
    def _live(self, device: dict) -> bool:
        now = self.now()
        return now - device["seen"] < UNSEEN and now - device["since"] < LONGEST

    def who(self, key: str) -> str | None:
        """The name of the device with ``key``, if it's signed in."""
        with self._lock:
            device = self._all.get(_hash(key)) if key else None
            if device is None:
                return None
            if not self._live(device):
                self.sign_out(_hash(key))
                return None
            if self.now() - device["seen"] > SEEN_EVERY:
                device["seen"] = self.now()
                self._save()
            return device["name"]

    def list(self) -> list[tuple[str, str, float, float]]:
        """(id, name, signed in, last seen) of each, the last seen first."""
        with self._lock:
            return sorted(((k, d["name"], d["since"], d["seen"]) for k, d in self._all.items() if self._live(d)),
                          key=lambda d: -d[3])

    def sign_out(self, id_: str) -> None:
        with self._lock:
            if self._all.pop(id_, None):
                self._save()

    def leave(self, key: str) -> None:
        """The device with ``key`` signs itself out."""
        self.sign_out(_hash(key))

    def sign_out_all(self) -> None:
        with self._lock:
            self._all, self._code, self._tickets = {}, None, {}
            self._save()

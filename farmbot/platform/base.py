"""What COCFARM needs from the machine it plays on, in one place.

The bot reaches the game only through a ``Device``: ``AdbDevice``
(``farmbot/device.py``, any emulator with ADB), ``WindowDevice``
(``farmbot/window.py``, a BlueStacks window) or the Android app's own
``AndroidDevice``. The required methods are the ``Device`` Protocol below.
The rest are optional: the bot asks for them with ``getattr`` and does
without when a device lacks one. The Protocols after ``Device`` name them,
so a new back-end knows what it may offer.

Nothing here imports Qt, Windows' APIs or an emulator's tools: this module
ships everywhere the bot runs.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np


class DeviceError(RuntimeError):
    pass


class NoAnswer(DeviceError):
    """The emulator was found but its ADB never answered: closing it and
    starting it again may help."""


class GaveUp(DeviceError):
    """The emulator was restarted and still didn't answer: the bot stops."""


class GameNotInstalled(RuntimeError):
    """The emulator instance has no Clash of Clans: restarting won't help,
    so the farm stops and says so (not a DeviceError: the emulator is fine)."""

    def __init__(self, package: str, serial: str = ""):
        where = f" ({serial})" if serial else ""
        super().__init__(f"Clash of Clans ({package}) isn't installed on this emulator instance{where}. "
                         "Install it there and sign in, or switch this farm off")


class Device(Protocol):
    def screenshot(self) -> np.ndarray: ...
    def tap(self, x: int, y: int) -> None: ...
    # Optional: def tap_many(self, points, pause=0.0) -> None, for quick bursts.
    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None: ...
    def type_text(self, text: str) -> None: ...
    def start_app(self, package: str) -> None: ...
    def stop_app(self, package: str) -> None: ...
    def foreground_package(self) -> str: ...


# Optional capabilities. A device has one when it has the method; the bot
# looks with getattr(device, "<name>", None) and falls back without it.

class TapMany(Protocol):
    def tap_many(self, points: list[tuple[int, int]], pause: float | list[float] = 0.0) -> None:
        """Taps in quick succession (troop drops), ``pause`` seconds apart."""


class Press(Protocol):
    def press(self, x: int, y: int, hold_ms: int) -> None:
        """A touch held for ``hold_ms``."""


class Drag(Protocol):
    def drag(self, points: list[tuple[int, int]], duration_ms: int) -> bool:
        """One finger along ``points``. False if it couldn't be done."""


class ZoomOut(Protocol):
    def zoom_out(self, times: int = 2) -> bool:
        """Two-finger pinches out. False if it couldn't be done."""


class Back(Protocol):
    def back(self) -> bool | None:
        """Android's Back key."""


class Shell(Protocol):
    def shell(self, *args: str) -> str:
        """An Android shell command's output."""


class RefocusApp(Protocol):
    def refocus_app(self, package: str) -> bool:
        """Sends the game to the background and brings it back."""


class StopFastTaps(Protocol):
    def stop_fast_taps(self) -> bool:
        """Stops a burst of taps that is still going."""


class Clipboard(Protocol):
    """Text on the clipboard the game copies its village export to."""

    def available(self) -> bool: ...
    def text(self) -> str | None: ...
    def set_text(self, text: str) -> bool: ...

"""How things move in the window: three lengths, one easing, and Windows'
"Animation effects" setting respected (off: everything happens at once).
Only Qt is imported here (the loading screen uses it too)."""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QObject, QVariantAnimation

QUICK = 120  # ms: something small answering (a wheel notch settling, an arrow turning)
SWAP = 160  # one thing in another's place (a page over its preview)
MOVE = 220  # something growing, shrinking or crossing the window (a fold)
EASE = QEasingCurve.Type.OutCubic  # quick off the mark, then settling

_running: set[QVariantAnimation] = set()  # those without an owner: kept until they finish


def enabled() -> bool:
    """Windows' "Animation effects" (Settings → Accessibility → Visual effects)."""
    if sys.platform != "win32":
        return True
    import ctypes

    on = ctypes.c_int(1)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
    except (AttributeError, OSError):
        return True
    return bool(on.value)


def length(ms: int) -> int:
    """``ms``, or none with Windows' animations off (Qt then goes straight to the end)."""
    return ms if enabled() else 0


def run(step: Callable[[float], None], ms: int = MOVE, done: Callable[[], None] | None = None,
        owner: QObject | None = None) -> QVariantAnimation | None:
    """Call ``step`` with 0 to 1 over ``ms``, then ``done``. With an
    ``owner`` it ends (without ``done``) when that's deleted."""
    if not enabled():  # (Qt never gives the end of one that takes no time)
        step(1.0)
        if done is not None:
            done()
        return None
    animation = QVariantAnimation(owner)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setDuration(ms)
    animation.setEasingCurve(EASE)
    animation.valueChanged.connect(step)

    def finished() -> None:
        _running.discard(animation)
        if done is not None:
            done()

    animation.finished.connect(finished)
    if owner is None:
        _running.add(animation)
    animation.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped if owner is None
                    else QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation

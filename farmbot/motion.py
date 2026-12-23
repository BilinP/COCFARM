"""How things move in the window: four lengths (and :func:`travel` for what
opens), two easings, and Windows' "Animation effects" setting respected (off: everything happens at once).
Only Qt is imported here (the loading screen uses it too)."""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QObject, QPointF, QVariantAnimation

QUICK = 120  # ms: something small answering (a wheel notch settling, an arrow turning)
SWAP = 160  # one thing in another's place (a page over its preview)
SIDE = 300  # the side bar opening or closing: the whole page moves over with it
MOVE = 220  # something growing, shrinking or crossing the window (a fold)
EASE = QEasingCurve.Type.OutCubic  # quick off the mark, then settling


def _glide() -> QEasingCurve:
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(0.3, 0.0), QPointF(0.1, 1.0), QPointF(1.0, 1.0))
    return curve


GLIDE = _glide()  # setting off gently and settling slowly: what opens, and what makes room for it


def travel(px: float) -> int:
    """How long something takes to open (or close) by ``px``: a whole
    screenful at a single setting's pace would only be a jolt."""
    return round(min(MOVE + abs(px) * 0.2, 360))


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
        owner: QObject | None = None, ease: QEasingCurve | QEasingCurve.Type = EASE) -> QVariantAnimation | None:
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
    animation.setEasingCurve(ease)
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

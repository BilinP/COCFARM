"""What shows while a page's settings are still being made: faint shapes
where its cards will be, matching the real page. Which cards those are is
in ``assets/skeletons.json``, measured from the real window by
``tools/skeletons.py`` (run it after changing what's on a page; a test says
when it's out of date)."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QRegion
from PySide6.QtWidgets import QVBoxLayout, QWidget

from farmbot import motion

FILE = Path(__file__).parent / "assets" / "skeletons.json"
SHOW_AFTER = 0.15  # s: a page made sooner than this just opens
BREATH_S = 1.6  # the shapes brighten and dim once in this long
FRAME_MS = 33
SIDE, GAP, ROW_GAP, TITLE, TITLE_GAP = 36, 10, 2, 27, 12  # px, as farmbot/gui.py lays a tab out


@lru_cache(maxsize=1)
def measured() -> dict:
    """``{"tabs": {"home_village-army": [group, ...]}, "where": {path: [page, tab]}}``; empty if it can't be read."""
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"tabs": {}, "where": {}}


def rows_for(name: str, holds: Callable[[object, object], bool]) -> list[dict]:
    """The groups on the tab ``name``, with only the cards its switches show
    now (``holds(setting, value)``: is it so?)."""
    out = []
    if not measured()["tabs"].get(name):  # (a tab that isn't settings: its picture list, say)
        return [{"title": 160, "rows": [{"kind": "box", "h": 320}]}]
    for group in measured()["tabs"].get(name, []):
        rows = [r for r in group["rows"] if all(holds(tuple(c) if isinstance(c, list) else c,
                                                      tuple(w) if isinstance(w, list) else w)
                                                for c, w in r.get("if", []))]
        if rows:
            out.append({"title": group["title"], "rows": rows})
    return out


class Skeleton(QWidget):
    """Lies over a page being made, whose own widgets aren't drawn (nor can
    be clicked) until :meth:`leave`. ``top``: where the shapes start, under
    what the page has already."""

    def __init__(self, page: QWidget, groups: list[dict], dark: bool, top: int = 0):
        super().__init__(page)
        self.page, self.groups, self.dark, self.top = page, groups, dark, top
        self.started = time.monotonic()
        self.strength = 1.0  # of the shapes: down to 0 as the page takes their place
        self.leaving = False
        self.message: QWidget | None = None  # it couldn't be made: what's said instead of the shapes
        self._hide_page(True)
        page.installEventFilter(self)
        self.setGeometry(page.rect())
        self.timer = QTimer(self, interval=FRAME_MS, timeout=self._frame)
        self.timer.start()
        self.raise_()
        self.show()

    def _hide_page(self, hide: bool) -> None:
        """The page's own widgets aren't drawn (a mask rather than hidden: they get their looks as they're made)."""
        body = self.page.widget()
        if not hide:
            body.clearMask()
        elif self.top > 0:
            body.setMask(QRegion(QRect(0, 0, 4000, self.top)))
        else:
            body.setMask(QRegion(QRect(-2, -2, 1, 1)))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt's name)
        if obj is self.page and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.page.rect())
        return False

    @property
    def showing(self) -> bool:
        return self.message is None and time.monotonic() - self.started >= SHOW_AFTER

    def _frame(self) -> None:
        if self.showing:
            self.update()
            if not motion.enabled():  # drawn once, and still
                self.timer.stop()

    def fail(self, message: QWidget) -> None:
        """Say what happened (with its Try again) instead of the shapes."""
        self.timer.stop()
        self.message = message
        layout = self.layout() or QVBoxLayout(self)
        layout.setContentsMargins(SIDE, self.top + 12, SIDE, SIDE)
        layout.addWidget(message)
        layout.addStretch(1)
        self.update()

    def leave(self) -> None:
        """The page is there: it shows, the shapes fading off it (at once if they never showed)."""
        if self.leaving:
            return
        shown = self.showing
        self.leaving = True
        self.timer.stop()
        self._hide_page(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if not shown:
            self._gone()
            return

        def step(t: float) -> None:
            self.strength = 1.0 - t
            self.update()

        motion.run(step, motion.SWAP, self._gone, owner=self)

    def _gone(self) -> None:
        self.hide()
        self.deleteLater()

    def shapes(self) -> list[tuple[QRectF, float, float]]:
        """Every shape: where, how rounded, how strong."""
        out = []
        width = self.width() - 2 * SIDE
        y = float(self.top)
        for group in self.groups:
            out.append((QRectF(SIDE, y + 5, min(group["title"], width), 17), 4, 1.0))
            y += TITLE + TITLE_GAP
            for row in group["rows"]:
                h = row["h"]
                if y < self.height():
                    out.append((QRectF(SIDE, y, width, h), 6, 0.45))
                    if row["kind"] != "box":
                        mid = y + min(h, 70) / 2
                        out.append((QRectF(SIDE + 16, mid - 8, 16, 16), 4, 1.0))
                        most = width - 48 - row["control"][0] - 40
                        lines = [(row["title"], 13)] + ([(row["text"], 10)] if row["text"] else [])
                        at = mid - (13 + 8 + 10) / 2 if len(lines) > 1 else mid - 6
                        for wide, tall in lines:
                            out.append((QRectF(SIDE + 48, at, max(min(wide, most), 40), tall), 4,
                                        1.0 if tall == 13 else 0.7))
                            at += tall + 8
                        cw, ch = row["control"]
                        if cw:
                            out.append((QRectF(SIDE + width - 16 - cw, mid - ch / 2, cw, ch), min(ch / 2, 6), 0.8))
                y += h + ROW_GAP
            y += GAP - ROW_GAP
        return out

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        if self.message is not None or not (self.leaving or self.showing):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        breath = 1.0
        if motion.enabled() and not self.leaving:
            breath = 0.85 + 0.15 * math.cos(2 * math.pi * (time.monotonic() - self.started - SHOW_AFTER) / BREATH_S)
        for rect, radius, strength in self.shapes():
            colour = QColor(255, 255, 255) if self.dark else QColor(0, 0, 0)
            colour.setAlphaF((0.10 if self.dark else 0.085) * strength * breath * self.strength)
            painter.setBrush(colour)
            painter.drawRoundedRect(rect, radius, radius)

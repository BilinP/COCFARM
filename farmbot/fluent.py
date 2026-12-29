"""What the Fluent widgets library does over and over, done once: its icons
drawn from their SVG file on every paint, and its style sheets read and
filled in again for every widget. They're read with COCFARM's own look put
in (farmbot/look.py). The library itself isn't changed: its
quicker ones are put in its functions' place, as COCFARM starts (:func:`speed_up`)."""

from __future__ import annotations

import math
import re
import sys
from collections import OrderedDict
from functools import lru_cache

from PySide6.QtCore import QEvent, QObject, QPointF, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QWidget
from qfluentwidgets.common import icon as _icon
from qfluentwidgets.common import style_sheet as _sheets
from qfluentwidgets.common.config import qconfig

from farmbot import look, motion

MOST_ICONS = 600  # drawn icons kept (some 25 px square each: a few MB)
BIGGEST = 128  # px: anything larger isn't an icon, and is drawn each time

_drawn: OrderedDict[tuple, QPixmap] = OrderedDict()


def draw_svg(icon, painter: QPainter, rect) -> None:
    """``icon`` (an SVG's path or its text) in ``rect``, from the picture kept
    of it at this size, place between two pixels and screen scale. Its colour
    is part of its text or file, so a theme's icons are kept apart."""
    rect = QRectF(rect)
    seen = painter.deviceTransform()
    scale = seen.m11()
    plain = not seen.m12() and not seen.m21() and 0 < scale == seen.m22()
    if not plain or rect.isEmpty() or max(rect.width(), rect.height()) * scale > BIGGEST:
        QSvgRenderer(icon).render(painter, rect)  # (turned, as a fold's arrow is on its way)
        return
    at = seen.map(rect.topLeft())
    off_x, off_y = round(at.x() - math.floor(at.x()), 3), round(at.y() - math.floor(at.y()), 3)
    source = icon if isinstance(icon, (str, bytes)) else bytes(icon)
    key = (source, rect.width(), rect.height(), scale, off_x, off_y)
    pixmap = _drawn.get(key)
    if pixmap is None:
        pixmap = QPixmap(math.ceil(rect.width() * scale + off_x), math.ceil(rect.height() * scale + off_y))
        pixmap.fill(Qt.GlobalColor.transparent)
        inner = QPainter(pixmap)
        inner.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        QSvgRenderer(icon).render(inner, QRectF(off_x, off_y, rect.width() * scale, rect.height() * scale))
        inner.end()
        pixmap.setDevicePixelRatio(scale)
        _drawn[key] = pixmap
        if len(_drawn) > MOST_ICONS:
            _drawn.popitem(last=False)
    else:
        _drawn.move_to_end(key)
    painter.drawPixmap(rect.topLeft() - QPointF(off_x / scale, off_y / scale), pixmap)


# One sheet of the library's styles every kind of button it has (8,000 letters
# of it), and every button, switch and tile is given all of it: Qt reads it
# again for each and keeps what it read, about 90 MB for the window's 800 with
# all pages made. Each is given the rules it can use instead, which draw the same.
_LONG = 400  # letters: a shorter sheet is a widget's own
_SPLIT = re.compile(r"#(primaryS|s)plit(Push|Tool)Button\b")
_set_sheet = QWidget.setStyleSheet


@lru_cache(maxsize=1)
def _kinds_of_button() -> frozenset[str]:
    from qfluentwidgets.components.widgets import button

    return frozenset(name for name, kind in vars(button).items()
                     if isinstance(kind, type) and issubclass(kind, QAbstractButton) and kind is not QAbstractButton)


def _names(widget: QWidget) -> frozenset[str]:
    """What a rule can call ``widget``: its class and every one that is made from."""
    kind, names = widget.metaObject(), set()
    while kind is not None:
        names.add(kind.className())
        kind = kind.superClass()
    return frozenset(names)


@lru_cache(maxsize=512)
def rules_for(qss: str, names: frozenset[str]) -> str:
    """``qss`` without the rules for other kinds of button than ``names`` (or for
    the halves of a split button, by their object names: COCFARM has none), and
    without what a later rule for the same thing says again. A rule for anything
    else is kept: something inside the button may be what it's for."""
    kept: list[tuple[str, dict[str, str]]] = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", qss, flags=re.DOTALL)):
        own = [s.strip() for s in selectors.split(",")]
        own = [s for s in own if not _SPLIT.match(s)
               and (_meant_for(s) in names or _meant_for(s) not in _kinds_of_button())]
        if own:
            says = [line.partition(":") for line in body.split(";") if line.strip()]
            kept.append((",".join(own), {" ".join(k.split()): " ".join(v.split()) for k, _, v in says}))
    later: dict[str, set[str]] = {}
    out = []
    for selectors, says in reversed(kept):
        again = later.setdefault(selectors, set())
        still = [f"{k}:{v}" for k, v in says.items() if k not in again]
        again.update(says)
        if still:
            out.append(f"{selectors}{{{';'.join(still)}}}")
    return "\n".join(reversed(out))


def _meant_for(selector: str) -> str:
    """The class a rule's ``selector`` styles: "PushButton" of "Card > PushButton[on=true]:hover" ("" for any)."""
    found = re.match(r"\.?(\w+)", re.split(r"[\s>]+", selector)[-1])
    return found.group(1) if found else ""


def _set_own_sheet(widget: QWidget, qss: str) -> None:
    if len(qss) > _LONG and isinstance(widget, QAbstractButton):
        qss = rules_for(qss, _names(widget))
    _set_sheet(widget, qss)


# The library has two Python filters see every event of every widget it styles (some 3,000 widgets, each told of
# dozens as a page is made): one for a style of its own set on it, one for its first drawing after a theme changed
# while it was out of view. The first is done as that style is set, the second is there only while it's waited for.
class _FirstDrawn(QObject):
    """Gives a widget out of view the theme it missed, as it's drawn again."""

    def eventFilter(self, widget: QWidget, event: QEvent) -> bool:  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.Paint:
            widget.removeEventFilter(self)
            if widget.property("dirty-qss"):
                widget.setProperty("dirty-qss", False)
                if widget in _sheets.styleSheetManager.widgets:
                    widget.setStyleSheet(_sheets.getStyleSheet(_sheets.styleSheetManager.source(widget)))
        return False


_first_drawn: _FirstDrawn | None = None


def _register(manager, source, widget: QWidget, reset: bool = True) -> None:
    if isinstance(source, str):
        source = _sheets.StyleSheetFile(source)
    new = widget not in manager.widgets
    if new:
        widget.destroyed.connect(lambda: manager.deregister(widget))
        widget.fluent_style = True  # (a style of its own set from now on is put on it at once)
    if new or reset:
        manager.widgets[widget] = _sheets.StyleSheetCompose([source, _sheets.CustomStyleSheet(widget)])
    if not reset:
        manager.source(widget).add(source)


def _update_styles(lazy: bool = False) -> None:
    global _first_drawn
    manager = _sheets.styleSheetManager
    if _first_drawn is None:
        _first_drawn = _FirstDrawn()
    for widget, source in list(manager.items()):
        try:
            if not (lazy and widget.visibleRegion().isNull()):
                _sheets.setStyleSheet(widget, source, qconfig.theme)
            else:
                manager.register(source, widget)
                widget.setProperty("dirty-qss", True)
                widget.installEventFilter(_first_drawn)  # (again: it stays there once)
        except RuntimeError:  # deleted
            manager.deregister(widget)


def _set_own_style(custom, **qss: str):
    """``custom`` (a widget's CustomStyleSheet) with this style for the ``light`` or ``dark`` theme, or both."""
    widget = custom.widget
    if widget:
        keys = {"light": custom.LIGHT_QSS_KEY, "dark": custom.DARK_QSS_KEY}
        new = {keys[theme]: text for theme, text in qss.items() if widget.property(keys[theme]) != text}
        for key, text in new.items():
            widget.setProperty(key, text)
        if new and getattr(widget, "fluent_style", False):
            _sheets.addStyleSheet(widget, _sheets.CustomStyleSheet(widget))
    return custom


def _quiet_filters() -> None:
    _sheets.StyleSheetManager.register = _register
    _sheets.updateStyleSheet = _update_styles
    custom = _sheets.CustomStyleSheet
    custom.setLightStyleSheet = lambda self, qss: _set_own_style(self, light=qss)
    custom.setDarkStyleSheet = lambda self, qss: _set_own_style(self, dark=qss)
    custom.setCustomStyleSheet = lambda self, light, dark: _set_own_style(self, light=light, dark=dark)


def speed_up() -> None:
    """Put the quicker ones in the library's place (once)."""
    if _icon.drawSvgIcon is draw_svg:
        return
    _icon.drawSvgIcon = draw_svg
    read, fill = _sheets.getStyleSheetFromFile, _sheets.renderQss
    # (its sheets are built into it, so they never change; a file's own path is a str too)
    _sheets.getStyleSheetFromFile = lru_cache(maxsize=256)(
        lambda file: look.sheet(read(file), dark="/light/" not in str(file).replace("\\", "/")))

    @lru_cache(maxsize=512)
    def filled(qss: str, _look: tuple) -> str:
        return fill(qss)

    def render(qss: str) -> str:
        now = (qconfig.theme, qconfig.get(qconfig.themeColor).rgba(), tuple(qconfig.get(qconfig.fontFamilies)))
        return filled(qss, now)

    _sheets.renderQss = render
    QWidget.setStyleSheet = _set_own_sheet
    _quiet_filters()
    look.dress()
    _follow_windows()


class _Animation(QPropertyAnimation):
    """The library's own animations (a switch's knob, the side bar's mark,
    menus): over at once with animations off."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._ms = self.duration()

    def setDuration(self, ms: int) -> None:  # noqa: N802 (Qt's name)
        self._ms = ms
        super().setDuration(ms)

    def start(self, *args) -> None:
        # (1 ms, not none: some of the library waits for an animation's end only after starting it)
        super().setDuration(self._ms if motion.enabled() else min(self._ms, 1))
        super().start(*args)


def _follow_windows() -> None:
    for name, module in list(sys.modules.items()):
        if name.startswith("qfluentwidgets.") and getattr(module, "QPropertyAnimation", None) is QPropertyAnimation:
            module.QPropertyAnimation = _Animation


def left_to_restyle() -> list:
    """After a quick change of theme: the widgets not in view, still to be
    given the new one (each is when it's first drawn, if not before)."""
    out = []
    for widget in list(_sheets.styleSheetManager.widgets):
        try:
            if widget.property("dirty-qss"):
                out.append(widget)
        except RuntimeError:  # deleted
            pass
    return out


def restyle(widget) -> None:
    """Give ``widget`` the theme it missed (:func:`left_to_restyle`)."""
    try:
        if widget.property("dirty-qss"):
            widget.setProperty("dirty-qss", False)
            _sheets.setStyleSheet(widget, _sheets.styleSheetManager.source(widget), qconfig.theme, register=False)
    except RuntimeError:
        pass


def without_sheet(widget) -> None:
    """Take the library's style sheet off ``widget``, for one that has many
    others inside: each of them is gone through when it's set."""
    _sheets.styleSheetManager.deregister(widget)
    widget.setStyleSheet("")

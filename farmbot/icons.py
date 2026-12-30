"""COCFARM's own resource icons, drawn in code: a gold coin, a pink elixir
drop and a dark elixir drop. Used on the Discord loot card and the "When to
stop" buttons. Beside them, the game's pictures of what a reward link can
give (:data:`REWARDS`), for the Reward links page. Needs Qt."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

# Light, main, dark (outline) colour of each.
COLOURS = {
    "gold": ("#FFF1A8", "#F5C02E", "#A86E00"),
    "elixir": ("#FFC2F7", "#D158E8", "#7B1F96"),
    "dark": ("#A99BC4", "#4B3D66", "#17111F"),
}


def _drop(rect: QRectF) -> QPainterPath:
    """A drop: a round bottom narrowing to a point at the top."""
    r = rect.width() * 0.36
    cx, cy = rect.center().x(), rect.bottom() - r - rect.height() * 0.06
    tip = QPointF(cx, rect.top() + rect.height() * 0.04)
    path = QPainterPath(tip)
    path.quadTo(cx + r * 1.05, cy - r * 0.95, cx + r, cy)
    path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), 0, -180)
    path.quadTo(cx - r * 1.05, cy - r * 0.95, tip.x(), tip.y())
    return path


def draw(painter: QPainter, rect: QRectF, key: str) -> None:
    """Draw the ``key`` ("gold", "elixir" or "dark") icon filling ``rect``."""
    light, main, edge = (QColor(c) for c in COLOURS[key])
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    size = min(rect.width(), rect.height())
    rect = QRectF(rect.center().x() - size / 2, rect.center().y() - size / 2, size, size)
    outline = max(1.0, size / 22)
    glow = QRadialGradient(rect.left() + size * 0.35, rect.top() + size * 0.35, size * 0.7)
    glow.setColorAt(0, light)
    glow.setColorAt(0.55, main)
    glow.setColorAt(1, main.darker(125))
    painter.setPen(QPen(edge, outline))
    painter.setBrush(glow)
    if key == "gold":
        coin = rect.adjusted(size * 0.08, size * 0.08, -size * 0.08, -size * 0.08)
        painter.drawEllipse(coin)
        # The raised rim: a ring just inside the edge.
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(main.darker(130), outline))
        inner = size * 0.13
        painter.drawEllipse(coin.adjusted(inner, inner, -inner, -inner))
        shine = QRectF(coin.left() + size * 0.2, coin.top() + size * 0.17, size * 0.22, size * 0.13)
    else:
        painter.drawPath(_drop(rect))
        shine = QRectF(rect.left() + size * 0.36, rect.top() + size * 0.5, size * 0.12, size * 0.2)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 150))
    painter.drawEllipse(shine)
    painter.restore()


def pixmap(key: str, size: int, ratio: float = 2.0) -> QPixmap:
    """The icon as a transparent pixmap, sharp at ``ratio`` x pixel density."""
    image = QPixmap(round(size * ratio), round(size * ratio))
    image.fill(Qt.transparent)
    painter = QPainter(image)
    draw(painter, QRectF(0, 0, image.width(), image.height()), key)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon(key: str, size: int = 32) -> QIcon:
    return QIcon(pixmap(key, size))


# ---- what a reward link gives: the game's own pictures of its items
REWARDS = Path(__file__).parent / "assets" / "rewards"  # Supercell's artwork (see THIRD_PARTY_NOTICES.md)


def rewards_icon(keys: list[str], size: int, ratio: float = 3.0) -> QIcon:
    """One picture for what a reward gives (names of the pictures in
    :data:`REWARDS`): several share it, four at most."""
    side = round(size * ratio)
    image = QPixmap(side, side)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    keys = keys[:4] or ["gift"]
    across = 1 if len(keys) == 1 else 2
    cell = side / across
    for n, key in enumerate(keys):
        art = QPixmap(str(REWARDS / f"{key}.png"))
        if art.isNull():
            continue
        row, column = divmod(n, across)
        down = (side - cell) / 2 if len(keys) == 2 else row * cell
        aside = cell / 2 if len(keys) == 3 and n == 2 else 0  # (the third, in the middle under the two)
        room = cell * 0.96
        scale = room / max(art.width(), art.height())
        w, h = art.width() * scale, art.height() * scale
        painter.drawPixmap(QRectF(column * cell + aside + (cell - w) / 2, down + (cell - h) / 2, w, h), art,
                           QRectF(art.rect()))
    painter.end()
    image.setDevicePixelRatio(ratio)
    return QIcon(image)

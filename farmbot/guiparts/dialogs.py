"""The window's dialogs."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QIntValidator, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon as FIF, LineEdit, MessageBox, MessageBoxBase,
                            PlainTextEdit, PushButton, SmoothScrollArea, StrongBodyLabel, SubtitleLabel, SwitchButton)

from farmbot import townhall
from farmbot.config import Config
from farmbot.form import form_values
from farmbot.geometry import Rect
from farmbot.guiparts.canvas import RedactEditor
from farmbot.guiparts.looks import _wrapping, tint
from farmbot.guiparts.pages import WheelScroll
from farmbot.i18n import tr
from farmbot.look import ACCENT, BAD, MUTED, WARN


class BelowTitleBar:
    """For a dimmed dialog over the window: the dimming starts below the
    title bar, so the window can still be dragged, and its minimise,
    maximise and close buttons light up and work in one click. (Mix in
    before the dialog class.)"""

    def _fit_below_title_bar(self) -> None:
        parent, main = self.parentWidget(), self.window()
        bar = getattr(main, "titleBar", None)
        if parent is None or bar is None:
            return
        top = max(0, bar.mapTo(main, QPoint(0, bar.height())).y() - parent.mapTo(main, QPoint(0, 0)).y())
        self.setGeometry(0, top, parent.width(), parent.height() - top)

    def showEvent(self, e) -> None:
        self._fit_below_title_bar()
        super().showEvent(e)

    def eventFilter(self, obj, e: QEvent) -> bool:
        if obj is self.window() and e.type() == QEvent.Resize:  # the base class would cover the title bar again
            self._fit_below_title_bar()
            return False
        return super().eventFilter(obj, e)


class Confirm(BelowTitleBar, MessageBox):
    """An "are you sure?" box."""


class ShareDialog(BelowTitleBar, MessageBoxBase):
    """Before an error screenshot is copied or saved: the picture just as it
    will go, to look over, with the same editor to block anything else."""

    def __init__(self, image: np.ndarray, areas: list[tuple[str, Rect]], found: list[tuple[str, Rect]],
                 action: str, parent: QWidget):
        super().__init__(parent)
        self.found = found
        self.viewLayout.setSpacing(8)
        self.viewLayout.addWidget(SubtitleLabel("Check it before you share it"))
        self.viewLayout.addWidget(_wrapping(tint(BodyLabel(
            "This is the picture that goes. Drag on it to block more; drag a box to move or resize it; "
            "right-click a box to take it off."), MUTED)))
        self.status = _wrapping(CaptionLabel(""))
        self.viewLayout.addWidget(self.status)
        self.editor = RedactEditor()
        # As big as the window leaves room for, with the words and buttons around it (the smallest window too).
        high = max(200, min(594, parent.window().height() - 400))
        self.editor.setMinimumSize(round(high * image.shape[1] / image.shape[0]), high)
        self.editor.set_image(image, areas)
        self.editor.on_change = self._changed
        self.viewLayout.addWidget(self.editor, 1)
        self.remove_button = PushButton(FIF.DELETE, "Remove box")
        self.remove_button.clicked.connect(self.editor.remove_selected)
        self.undo_button = PushButton(FIF.RETURN, "Undo")
        self.undo_button.clicked.connect(self.editor.undo)
        for i, w in enumerate((self.remove_button, self.undo_button)):  # beside Copy and Back: no row of their own
            self.buttonLayout.insertWidget(i, w)
        self.yesButton.setText(action)
        self.cancelButton.setText("Back")
        self.setClosableOnMaskClicked(True)  # a click beside it goes back too
        self.widget.setMinimumWidth(min(820, max(560, self.editor.minimumWidth() + 60)))
        self._changed()

    def _changed(self) -> None:
        from farmbot import redact

        text, warn = redact.describe(self.editor.areas, self.found)
        self.status.setText(text)
        tint(self.status, WARN if warn else MUTED)
        self.remove_button.setEnabled(self.editor.selected is not None)
        self.undo_button.setEnabled(self.editor.can_undo())


class NameDialog(BelowTitleBar, MessageBoxBase):
    """Ask for a profile's new name."""

    def __init__(self, title: str, name: str, parent: QWidget):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel(title))
        self.edit = LineEdit()
        self.edit.setText(name)
        self.edit.selectAll()
        self.viewLayout.addWidget(self.edit)
        self.yesButton.setText("Rename")
        self.widget.setMinimumWidth(360)


class WhichAccountDialog(BelowTitleBar, MessageBoxBase):
    """Which profile the account in the game is for: one of ``names``, or
    (``picked`` "") a new one. Nothing is picked beforehand."""

    def __init__(self, names: list[str], parent: QWidget):
        super().__init__(parent)
        self.names = names
        self.viewLayout.addWidget(SubtitleLabel("Which account is this?"))
        self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
            "Look at the village open in the emulator, then choose its profile. COCFARM remembers it by the account's "
            "player tag, so you're only asked once."), MUTED)))
        self.choice = ComboBox()
        for name in names:
            self.choice.addItem(name)
        self.choice.addItem(tr("None of these: make a new profile"))
        self.choice.setPlaceholderText(tr("Choose a profile"))
        self.choice.setCurrentIndex(-1)
        self.choice.currentIndexChanged.connect(lambda i: self.yesButton.setEnabled(i >= 0))
        self.viewLayout.addWidget(self.choice)
        self.yesButton.setText("Use it and start")
        self.yesButton.setEnabled(False)
        self.widget.setMinimumWidth(420)

    @property
    def picked(self) -> str:
        i = self.choice.currentIndex()
        return self.names[i] if 0 <= i < len(self.names) else ""


class MergeDialog(BelowTitleBar, MessageBoxBase):
    """The profiles ``names`` are one account: which one's settings to keep
    (``keep``; the first, last used, unless changed), and which go into it."""

    def __init__(self, names: list[str], parent: QWidget):
        super().__init__(parent)
        self.names = names
        self.viewLayout.addWidget(SubtitleLabel("Merge these profiles?"))
        self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
            "They have the same player tag, so they're one account in the game. One profile stays, with its settings "
            "and the attack history of all of them. The others are backed up, and you can undo it from the account's \u22ef menu."),
            MUTED)))
        self.viewLayout.addWidget(BodyLabel("Keep the settings of"))
        self.choice = ComboBox()
        for name in names:
            self.choice.addItem(name)
        self.choice.setCurrentIndex(0)
        self.choice.currentIndexChanged.connect(lambda _i: self._changed())
        self.viewLayout.addWidget(self.choice)
        self.viewLayout.addWidget(BodyLabel("Merge into it"))
        self.ticks = {name: CheckBox(name) for name in names}
        for tick in self.ticks.values():
            tick.setChecked(True)
            tick.stateChanged.connect(lambda _s: self._changed())
            self.viewLayout.addWidget(tick)
        self.yesButton.setText("Merge")
        self.widget.setMinimumWidth(420)
        self._changed()

    def _changed(self) -> None:
        for name, tick in self.ticks.items():
            tick.setVisible(name != self.keep)
        self.yesButton.setEnabled(bool(self.others))

    @property
    def keep(self) -> str:
        return self.names[max(self.choice.currentIndex(), 0)]

    @property
    def others(self) -> list[str]:
        return [name for name, tick in self.ticks.items() if name != self.keep and tick.isChecked()]


class DevicesDialog(BelowTitleBar, MessageBoxBase):
    """The dashboard page's PIN, and the browsers signed in to it."""

    def __init__(self, devices, parent: QWidget):
        super().__init__(parent)
        self.devices, self.shown = devices, None
        self.viewLayout.addWidget(SubtitleLabel("PIN and devices"))
        self.about = _wrapping(BodyLabel(""))
        self.viewLayout.addWidget(self.about)
        self.pin = LineEdit()
        self.pin.setMaxLength(8)
        self.pin.setPlaceholderText("4 to 8 digits")
        self.pin.setInputMethodHints(Qt.ImhDigitsOnly)
        self.pin.returnPressed.connect(self._set)
        self.set_button = PushButton(FIF.ACCEPT, "Set PIN")
        self.set_button.clicked.connect(self._set)
        self.none_button = PushButton(FIF.DELETE, "Remove PIN")
        self.none_button.clicked.connect(lambda: self._change(""))
        line = QHBoxLayout()
        line.addWidget(self.pin, 1)
        line.addWidget(self.set_button)
        line.addWidget(self.none_button)
        self.viewLayout.addLayout(line)
        self.said = _wrapping(CaptionLabel(""))
        self.said.hide()
        self.viewLayout.addWidget(self.said)
        self.locked = _wrapping(tint(BodyLabel("Too many wrong PINs were typed, so nobody can sign in with it now. "
                                               "If that wasn't you, set a new PIN."), BAD))
        self.allow_button = PushButton(FIF.ACCEPT, "Allow signing in again")
        self.allow_button.clicked.connect(lambda: (self.devices.allow(), self._tick()))
        self.viewLayout.addWidget(self.locked)
        self.viewLayout.addWidget(self.allow_button)
        self.rows = QVBoxLayout()
        self.viewLayout.addLayout(self.rows)
        self.all_button = PushButton(FIF.CLOSE, "Sign out every device")
        self.all_button.clicked.connect(lambda: (self.devices.sign_out_all(), self._tick()))
        self.viewLayout.addWidget(self.all_button)
        self.yesButton.setText("Done")
        self.cancelButton.hide()
        for button in (self.yesButton, self.set_button, self.none_button, self.allow_button, self.all_button):
            button.setAutoDefault(False)  # (Enter in the box sets the PIN; it doesn't press these)
        self.widget.setMinimumWidth(440)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        self._tick()

    def _set(self) -> None:
        if self.pin.text():  # (an empty box isn't "no PIN": that has its own button)
            self._change(self.pin.text())

    def _change(self, pin: str) -> None:
        problem = self.devices.set_pin(pin)
        tint(self.said, BAD if problem else MUTED)
        self.said.setText(problem or ("PIN set. Every device has to sign in with it." if pin else "PIN removed."))
        self.said.show()
        if not problem:
            self.pin.clear()
        self._tick()

    def _tick(self) -> None:
        now, has = self.devices.list(), self.devices.has_pin
        self.about.setText(
            "A PIN is set: each device types it once. Set a new one to sign every device out." if has else
            "No PIN: any device that can open the page sees it, and only this PC can control the farms. "
            "Pick one you don't use anywhere else.")
        self.none_button.setVisible(has)
        self.locked.setVisible(self.devices.locked)
        self.allow_button.setVisible(self.devices.locked)
        if now == self.shown:
            return
        self.shown = now
        while self.rows.count():
            self.rows.takeAt(0).widget().deleteLater()
        for id_, name, since, _seen in now:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            label = BodyLabel(f"{name} (since {time.strftime('%b %d, %H:%M', time.localtime(since))})")
            label.setTextFormat(Qt.PlainText)
            out = PushButton("Sign out")
            out.clicked.connect(lambda _=False, i=id_: (self.devices.sign_out(i), self._tick()))
            line.addWidget(label, 1)
            line.addWidget(out)
            self.rows.addWidget(row)
        self.all_button.setEnabled(bool(now))

    def done(self, code: int) -> None:
        self.timer.stop()
        super().done(code)


class VillageDialog(BelowTitleBar, MessageBoxBase):
    """The account's village data, as the game's Data Export gave it: its
    Town Hall, buildings and army, and what isn't unlocked yet."""

    def __init__(self, path, parent: QWidget):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel("Village data"))
        kept = townhall.load_export(path)
        if kept is None:
            self.viewLayout.addWidget(_wrapping(BodyLabel(
                "Not read yet. With \"Read the village data once a day\" on, the bot reads it in the game "
                "(Settings → More Settings → Data Export) the next time it's in the home village.")))
        else:
            export, read_on = kept
            village = townhall.parse(json.dumps(export))
            when = f" · read {read_on}" if read_on else ""
            self.viewLayout.addWidget(tint(CaptionLabel(f"Town Hall {village.town_hall}{when} · from the game's "
                                                        "Data Export"), MUTED))
            body = QWidget()
            body.setStyleSheet("background: transparent;")
            lines = QVBoxLayout(body)
            lines.setContentsMargins(0, 0, 8, 0)
            lines.setSpacing(2)
            locked = townhall.locked(village)
            sections = ([("Not unlocked yet", [(townhall.NAMES[f], why) for f, why in locked.items()])]
                        if locked else []) + list(townhall.overview(export).items())
            for title, rows in sections:
                if not rows:
                    continue
                lines.addSpacing(8)
                lines.addWidget(tint(CaptionLabel(title), MUTED))
                for name, detail in rows:
                    row = QHBoxLayout()
                    row.setSpacing(12)
                    label = _wrapping(StrongBodyLabel(name))
                    label.setFixedWidth(170)
                    row.addWidget(label, 0, Qt.AlignTop)
                    row.addWidget(_wrapping(BodyLabel(detail[:1].upper() + detail[1:])), 1, Qt.AlignTop)
                    lines.addLayout(row)
                    lines.addSpacing(4)
            scroll = SmoothScrollArea()
            WheelScroll(scroll)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
            scroll.setWidget(body)
            body.setFixedWidth(456)
            scroll.setFixedHeight(min(body.sizeHint().height(), 440))
            self.viewLayout.addWidget(scroll)
        self.yesButton.setText("Close")
        self.cancelButton.hide()
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(520)
        self.widget.setMaximumWidth(620)


SECTION_TITLES = {"attack": "Attack", "search": "Search", "zone": "Deploy zone", "redline": "Red line",
                  "clan": "Clan", "capital": "Clan Capital", "clan_games": "Clan Games", "ranked": "Ranked",
                  "war": "Clan War", "schedule": "Schedule", "human": "Human-like", "walls": "Walls",
                  "upgrade": "Upgrades", "builder": "Builder Base", "bot": "Bot"}
REVIEW_TEXT_MAX = 80


def _review_text(value: Any) -> str:
    """A setting's value as the Review window shows it."""
    if isinstance(value, bool):
        text = tr("On") if value else tr("Off")
    elif isinstance(value, (list, tuple)):
        text = ", ".join(_review_text(v) for v in value) or tr("None")
    elif isinstance(value, dict):
        text = ", ".join(f"{k}: {_review_text(v)}" for k, v in value.items()) or tr("None")
    elif value is None or value == "":
        text = "—"
    else:
        text = str(value)
    return text if len(text) <= REVIEW_TEXT_MAX else text[:REVIEW_TEXT_MAX - 1] + "…"


def review_rows(changed: list, cards: dict, old: Config, new: Config) -> list[tuple[str, str, str, str]]:
    """``snapshots.changes`` as the Review window lists them: (section,
    setting, old value, new value), by section; a setting's name is its
    card's title where the window has one."""
    from farmbot import army

    shown = (form_values(old), form_values(new))
    order = list(SECTION_TITLES)
    rows = []
    for change in sorted(changed, key=lambda c: order.index(c.path.split(".")[0])
                         if c.path.split(".")[0] in order else len(order)):
        if change.path == "attack.army_name":  # (the army's own row says it)
            continue
        section, key = change.path.split(".", 1)
        card = cards.get(change.path)
        name = card.titleLabel.text() if card is not None else key.replace("_", " ").capitalize()
        texts = []
        for values, value in zip(shown, (change.old, change.new)):
            if change.path == "attack.army":
                texts.append(army.describe(value) if value else tr("None"))
            else:
                texts.append(_review_text(values[change.path] if change.path in values else value))
        rows.append((tr(SECTION_TITLES.get(section, section.replace("_", " ").capitalize())), name, *texts))
    return rows


class ReviewDialog(BelowTitleBar, MessageBoxBase):
    """Before settings come in from elsewhere (a share code, a saved setup,
    another profile, a restore): each one that changes, from → to. Apply
    or Cancel; nothing to change, only Close."""

    def __init__(self, title: str, rows: list[tuple[str, str, str, str]], army_: list | None, short: set,
                 problems: list[str], root: Path, parent: QWidget, brings: list | None = None, recipe: str = "",
                 picked: str = ""):
        """``brings``: the army a built-in setup brings, with a switch for
        using it (``use_army``), off at first when the account's own saved
        ``recipe``, or the army ``picked`` for it, would no longer be used."""
        from farmbot import army

        super().__init__(parent)
        self.use_army: SwitchButton | None = None
        self.viewLayout.addWidget(SubtitleLabel(title))
        if not rows and not brings:
            self.viewLayout.addWidget(_wrapping(BodyLabel("Nothing would change.")))
            self.yesButton.setText("Close")
            self.cancelButton.hide()
        else:
            self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
                "These settings change. Your emulator, alerts and storages stay as they are. History (under "
                "Share codes) can put them back for 7 days."), MUTED)))
            body = QWidget()
            body.setStyleSheet("background: transparent;")
            lines = QVBoxLayout(body)
            lines.setContentsMargins(0, 0, 8, 0)
            lines.setSpacing(2)
            section = None
            for heading, name, before, after in rows:
                if heading != section:
                    section = heading
                    lines.addSpacing(8)
                    lines.addWidget(tint(CaptionLabel(heading), MUTED))
                row = QHBoxLayout()
                row.setSpacing(10)
                label = _wrapping(StrongBodyLabel(name))
                label.setFixedWidth(190)
                row.addWidget(label, 0, Qt.AlignTop)
                row.addWidget(_wrapping(tint(BodyLabel(before), MUTED)), 1, Qt.AlignTop)
                row.addWidget(BodyLabel("→"), 0, Qt.AlignTop)
                row.addWidget(_wrapping(BodyLabel(after)), 1, Qt.AlignTop)
                lines.addLayout(row)
                lines.addSpacing(2)
            scroll = SmoothScrollArea()
            WheelScroll(scroll)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
            scroll.setWidget(body)
            body.setFixedWidth(560)
            high = int(parent.window().height() * 0.6) if parent is not None else 440
            scroll.setFixedHeight(max(120, min(body.sizeHint().height(), high)))
            if rows:
                self.viewLayout.addWidget(scroll)
            else:
                scroll.deleteLater()
            if brings:
                self.use_army = SwitchButton()
                self.use_army.setChecked(not recipe and not picked)
                line = QHBoxLayout()
                line.addWidget(StrongBodyLabel("Use this army too"), 1)
                line.addWidget(self.use_army)
                self.viewLayout.addLayout(line)
                self.viewLayout.addWidget(_wrapping(BodyLabel(army.describe(brings))))
                about = tr("The bot builds it at its next visit home, sized to your camps. Heroes and siege machines "
                           "stay as they are.")
                if recipe:
                    about += " " + tr(f"Your saved recipe \"{recipe}\" isn't used while it's on.")
                elif picked:
                    about += " " + tr(f"Your army \"{picked}\" isn't used while it's on.")
                self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(about), MUTED)))
            if problems:
                self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
                    "This account can't take the whole army:\n" + "\n".join(f"  • {p}" for p in problems)), BAD)))
            self.yesButton.setText("Apply")
            if brings or (army_ and army.ENABLED):
                view = PushButton(FIF.PEOPLE, "View army")
                view.clicked.connect(lambda: ArmyDialog(brings or army_, short, root, self.window()).exec())
                self.buttonLayout.insertWidget(0, view)
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(620)


class HistoryDialog(BelowTitleBar, MessageBoxBase):
    """The settings kept before each copy, paste or setup load of the last
    week (``snapshots``), newest first, each with Restore."""

    def __init__(self, snaps: list, parent: QWidget):
        super().__init__(parent)
        self.chosen = None
        self.restore_buttons: list[QAbstractButton] = []
        self.viewLayout.addWidget(SubtitleLabel("History"))
        if not snaps:
            self.viewLayout.addWidget(_wrapping(BodyLabel("No copies or pastes in the last 7 days.")))
        else:
            self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
                "Your settings before each copy, paste or setup load, kept 7 days. Restore puts back only "
                "what that one changed, and can be undone here too."), MUTED)))
        for snap in snaps:
            row = QHBoxLayout()
            row.setSpacing(12)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(_wrapping(StrongBodyLabel(snap.label)))
            count = len(snap.values)
            when = datetime.fromtimestamp(snap.time).strftime("%d %b %H:%M")
            words.addWidget(tint(CaptionLabel(f"{when} · {count} setting" if count == 1 else
                                              f"{when} · {count} settings"), MUTED))
            row.addLayout(words, 1)
            button = PushButton(FIF.HISTORY, "Restore")
            button.clicked.connect(lambda _=False, chosen=snap: self._choose(chosen))
            self.restore_buttons.append(button)
            row.addWidget(button, 0, Qt.AlignVCenter)
            self.viewLayout.addLayout(row)
        self.yesButton.setText("Close")
        self.cancelButton.hide()
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(480)

    def _choose(self, snap) -> None:
        self.chosen = snap
        self.accept()


class ArmyDialog(BelowTitleBar, MessageBoxBase):
    """An army to look over: each unit's picture, count and name, by kind;
    the ones this account can't take all of in red."""

    KIND_TITLES = {"troop": "Troops", "spell": "Spells", "siege": "Siege machines", "hero": "Heroes"}

    def __init__(self, army_: list, short: set, root: Path, parent: QWidget):
        from farmbot import army
        from farmbot.tasks.army import picture_name

        super().__init__(parent)
        self.pictures: list[QLabel] = []
        self.viewLayout.addWidget(SubtitleLabel("Army"))
        for kind in army.KINDS:
            units = [e for e in army_ if army.kind_of(e["id"]) == kind]
            if not units:
                continue
            self.viewLayout.addWidget(tint(CaptionLabel(self.KIND_TITLES[kind]), MUTED))
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(2)
            for i, entry in enumerate(units):
                cell = QVBoxLayout()
                cell.setSpacing(2)
                picture = QLabel()
                picture.setFixedSize(48, 48)
                image = QPixmap(str(Path(root) / "army" / f"{picture_name(entry['id'])}.png"))
                if image.isNull():
                    image = QPixmap(48, 48)
                    image.fill(QColor("#80808060"))
                picture.setPixmap(image.scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.pictures.append(picture)
                cell.addWidget(picture, 0, Qt.AlignHCenter)
                if kind != "hero":
                    cell.addWidget(StrongBodyLabel(f"×{entry.get('count', 1)}"), 0, Qt.AlignHCenter)
                name = _wrapping(CaptionLabel(army.name_of(entry["id"])))
                name.setFixedWidth(84)
                name.setAlignment(Qt.AlignHCenter)
                if entry["id"] in short:
                    tint(name, BAD)
                    name.setToolTip("This account can't take it all")
                cell.addWidget(name, 0, Qt.AlignHCenter)
                grid.addLayout(cell, i // 6, i % 6, Qt.AlignTop)
            self.viewLayout.addLayout(grid)
            self.viewLayout.addSpacing(6)
        if short:
            self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
                "In red: this account can't take all of it (not unlocked, or no room). The bot builds what it can."),
                BAD)))
        self.yesButton.setText("Close")
        self.cancelButton.hide()
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(560)


class _UnitTile(QWidget):
    """A clickable unit card in :class:`ArmyBuilderDialog` (left: +1, right: -1, Shift: x5)."""

    def __init__(self, unit_id: int, name: str, cost: int, icon: QPixmap, on_change, missing: bool = False):
        super().__init__()
        self.unit_id = unit_id
        self.name = name
        self.cost = cost
        self._on_change = on_change
        self.setObjectName("unitTile")
        self.setAttribute(Qt.WA_StyledBackground)  # (a plain widget draws no frame of its style sheet without)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(98, 118)
        self.setToolTip(f"{name} ({cost} space)\nLeft click: +1 · Right click: -1 · Shift: ±5")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 5, 4, 4)
        layout.setSpacing(2)
        pic = QLabel()
        pic.setFixedSize(52, 52)
        pic.setPixmap(icon.scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        pic.setAlignment(Qt.AlignCenter)
        layout.addWidget(pic, 0, Qt.AlignHCenter)
        self.count_label = StrongBodyLabel("")
        self.count_label.setAlignment(Qt.AlignHCenter)
        layout.addWidget(self.count_label, 0, Qt.AlignHCenter)
        title = CaptionLabel(name)
        title.setAlignment(Qt.AlignHCenter)
        title.setWordWrap(True)
        layout.addWidget(title, 0, Qt.AlignHCenter)
        if missing:  # (it can still be picked, for another account)
            self.setToolTip(f"{name}: this account doesn't have it")
            faded = QGraphicsOpacityEffect(self)
            faded.setOpacity(0.4)
            self.setGraphicsEffect(faded)
        self.set_count(0)

    def set_count(self, count: int) -> None:
        if count > 0:
            self.count_label.setText(f"×{count}")
            tint(self.count_label, ACCENT)
            self.setStyleSheet(f"#unitTile {{ border: 2px solid {ACCENT.light}; border-radius: 8px; "
                               "background: rgba(96, 165, 250, 30); }")
        else:
            self.count_label.setText(f"{self.cost} space")
            tint(self.count_label, MUTED)
            self.setStyleSheet("#unitTile { border: 1px solid rgba(128, 128, 128, 77); border-radius: 8px; }")

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        step = 5 if event.modifiers() & Qt.ShiftModifier else 1
        if event.button() == Qt.LeftButton:
            self._on_change(self.unit_id, step)
            event.accept()
            return
        if event.button() == Qt.RightButton:
            self._on_change(self.unit_id, -step)
            event.accept()
            return
        super().mousePressEvent(event)


def _load_unit_icon(unit_id: int, root: Path, bundled: Path) -> QPixmap:
    from farmbot.tasks.army import picture_name

    name = f"{picture_name(unit_id)}.png"
    for candidate in (
        root / "army" / name,
        *sorted((root / "army").glob(f"{picture_name(unit_id)}@*.png")),
        bundled / "army" / name,
        bundled / "cards" / "units" / name,
        bundled / "donate" / name,
    ):
        if candidate.is_file():
            pix = QPixmap(str(candidate))
            if not pix.isNull():
                return pix
    fallback = QPixmap(52, 52)
    fallback.fill(QColor(128, 128, 128, 64))
    return fallback


class ArmyBuilderDialog(BelowTitleBar, MessageBoxBase):
    """Interactive CoC-style army builder: click units to add/remove, adjust
    housing space limits, scale proportionally, or fill remaining room."""

    DEFAULT_SPACE = {"troop": 300, "spell": 11, "siege": 1}
    KIND_TITLES = {"troop": "Troops", "spell": "Spells", "siege": "Siege machines"}

    def __init__(self, initial: list, have, root: Path, parent: QWidget):
        from farmbot import army
        from farmbot.tasks.army import _default_root

        super().__init__(parent)
        self._army = army
        self._root = Path(root)
        self._bundled = _default_root()
        self._counts: dict[int, int] = {
            e["id"]: max(0, int(e.get("count", 1)))
            for e in initial
            if army.kind_of(e["id"]) in self.KIND_TITLES and int(e.get("count", 0)) > 0
        }
        self._heroes: list[dict] = [dict(e) for e in initial if army.kind_of(e["id"]) == "hero"]
        self.result_army: list[dict] = []
        self._tiles: dict[int, _UnitTile] = {}
        self._sections: list[tuple[str, QLabel, QWidget, QGridLayout, list[_UnitTile]]] = []

        self.viewLayout.addWidget(SubtitleLabel("Army builder"))
        self.viewLayout.addWidget(tint(CaptionLabel(
            "Left click adds one, right click takes one away, with Shift five at a time. Faded: this account doesn't have it."),
            MUTED))

        # Housing space controls (pre-filled from account if known).
        known = (have.space or {}) if have is not None else {}
        used_now = army.used_space(initial)
        space_row = QHBoxLayout()
        space_row.setSpacing(10)
        self._space_boxes: dict[str, LineEdit] = {}
        self._used_labels: dict[str, BodyLabel] = {}
        for kind, label, hi in (("troop", "Troops", 500), ("spell", "Spells", 20), ("siege", "Siege", 5)):
            used_lbl = BodyLabel("")
            self._used_labels[kind] = used_lbl
            box = LineEdit()
            box.setValidator(QIntValidator(0, hi, box))
            box.setText(str(int(known.get(kind) or max(self.DEFAULT_SPACE[kind], used_now.get(kind, 0)))))
            box.setFixedWidth(68)
            box.textChanged.connect(self._refresh)
            self._space_boxes[kind] = box
            space_row.addWidget(StrongBodyLabel(f"{label}:"))
            space_row.addWidget(used_lbl)
            space_row.addWidget(CaptionLabel("/"))
            space_row.addWidget(box)
            space_row.addSpacing(8)
        space_row.addStretch()
        self.viewLayout.addLayout(space_row)

        self.summary_label = _wrapping(tint(CaptionLabel(""), MUTED))
        self.viewLayout.addWidget(self.summary_label)

        # Row 1: search + clear
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_box = LineEdit()
        self.search_box.setPlaceholderText("Search")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self._apply_filter)
        search_row.addWidget(self.search_box, 1)

        scale_btn = PushButton(FIF.FULL_SCREEN, "Scale to space")
        scale_btn.setToolTip("More or fewer of each, so the army fills the space above")
        scale_btn.clicked.connect(self._scale)
        search_row.addWidget(scale_btn)

        clear_btn = PushButton(FIF.DELETE, "Clear")
        clear_btn.clicked.connect(self._clear)
        search_row.addWidget(clear_btn)
        self.viewLayout.addLayout(search_row)

        # Row 2: clear "fill free space" control with live preview
        fill_row = QHBoxLayout()
        fill_row.setSpacing(8)
        fill_row.addWidget(StrongBodyLabel("Fill free space with:"))
        self.fill_choice = ComboBox()
        self._fill_ids: list[int] = []
        for uid, name, kind, cost in army.catalog():
            if kind in ("troop", "spell"):
                self.fill_choice.addItem(f"{name} ({cost} space)")
                self._fill_ids.append(uid)
        self.fill_choice.setFixedWidth(200)
        self.fill_choice.currentIndexChanged.connect(self._update_fill_hint)
        fill_row.addWidget(self.fill_choice)

        self.fill_btn = PushButton(FIF.ADD, "Fill now")
        self.fill_btn.setToolTip("Adds as many as still fit")
        self.fill_btn.clicked.connect(self._fill)
        fill_row.addWidget(self.fill_btn)

        self.fill_hint = tint(CaptionLabel(""), MUTED)
        fill_row.addWidget(self.fill_hint, 1)
        self.viewLayout.addLayout(fill_row)

        units = have.units if have is not None else None
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(max(200, min(460, parent.height() - 420)))  # (the window can be small)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(2, 4, 8, 4)
        body_layout.setSpacing(8)

        for kind in ("troop", "spell", "siege"):
            entries = army.catalog(kind)
            if not entries:
                continue
            header = StrongBodyLabel(self.KIND_TITLES[kind])
            body_layout.addWidget(header)
            wrap = QWidget()
            grid = QGridLayout(wrap)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(6)
            tiles: list[_UnitTile] = []
            for uid, name, _k, cost in entries:
                icon = _load_unit_icon(uid, self._root, self._bundled)
                tile = _UnitTile(uid, name, cost, icon, self._step, missing=units is not None and uid not in units
                                 and uid not in army.UNCHECKABLE)
                self._tiles[uid] = tile
                tiles.append(tile)
            self._sections.append((kind, header, wrap, grid, tiles))
            body_layout.addWidget(wrap)

        body_layout.addStretch()
        scroll.setWidget(body)
        scroll.enableTransparentBackground()  # (white in the dark theme without)
        self.viewLayout.addWidget(scroll)

        self._apply_filter("")
        self._refresh()
        self.yesButton.setText("Save army")
        self.cancelButton.setText("Cancel")
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(820)

    def _space(self) -> dict[str, int]:
        return {k: int(b.text() or 0) for k, b in self._space_boxes.items()}

    def _current_list(self) -> list[dict]:
        items = [{"id": uid, "count": cnt} for uid, cnt in self._counts.items() if cnt > 0]
        return items + [dict(e) for e in self._heroes]

    def _step(self, unit_id: int, delta: int) -> None:
        now = max(0, self._counts.get(unit_id, 0) + delta)
        if now == 0:
            self._counts.pop(unit_id, None)
        else:
            self._counts[unit_id] = now
        self._refresh()

    def _scale(self) -> None:
        scaled = self._army.scale_to_space(self._current_list(), self._space())
        self._counts = {
            e["id"]: e["count"]
            for e in scaled
            if self._army.kind_of(e["id"]) in self.KIND_TITLES and e["count"] > 0
        }
        self._refresh()

    def _fill(self) -> None:
        idx = self.fill_choice.currentIndex()
        if idx < 0 or idx >= len(self._fill_ids):
            return
        filled = self._army.fill_remaining(self._current_list(), self._fill_ids[idx], self._space())
        self._counts = {
            e["id"]: e["count"]
            for e in filled
            if self._army.kind_of(e["id"]) in self.KIND_TITLES and e["count"] > 0
        }
        self._refresh()

    def _clear(self) -> None:
        self._counts.clear()
        self._refresh()

    def _update_fill_hint(self) -> None:
        idx = self.fill_choice.currentIndex()
        if idx < 0 or idx >= len(self._fill_ids):
            self.fill_hint.setText("")
            return
        uid = self._fill_ids[idx]
        kind = self._army.kind_of(uid)
        cost = self._army.housing(uid) or 0
        used = self._army.used_space(self._current_list()).get(kind, 0)
        free = max(0, self._space().get(kind, 0) - used)
        add = free // cost if cost > 0 else 0
        name = self._army.name_of(uid)
        if add > 0:
            self.fill_hint.setText(f"→ adds +{add} {name} ({free} free {kind} space)")
            tint(self.fill_hint, ACCENT)
        else:
            self.fill_hint.setText(f"No free {kind} space left for {name}")
            tint(self.fill_hint, MUTED)
        self.fill_btn.setEnabled(add > 0)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        cols = 7
        for _kind, header, wrap, grid, tiles in self._sections:
            while grid.count():
                item = grid.takeAt(0)
                if item.widget() is not None:
                    item.widget().setParent(wrap)
            shown = [t for t in tiles if not needle or needle in t.name.lower()]
            for t in tiles:
                t.setVisible(t in shown)
            for i, tile in enumerate(shown):
                grid.addWidget(tile, i // cols, i % cols)
            header.setVisible(bool(shown))
            wrap.setVisible(bool(shown))

    def _refresh(self) -> None:
        for uid, tile in self._tiles.items():
            tile.set_count(self._counts.get(uid, 0))
        current = self._current_list()
        used = self._army.used_space(current)
        space = self._space()
        for kind, lbl in self._used_labels.items():
            u, m = used.get(kind, 0), space.get(kind, 0)
            lbl.setText(str(u))
            tint(lbl, BAD if u > m else MUTED if u == 0 else ACCENT)
        text = self._army.describe(current) if current else "No units selected yet."
        self.summary_label.setText(f"Current army: {text}")
        self._update_fill_hint()

    def accept(self) -> None:
        self.result_army = self._current_list()
        super().accept()


class SuggestedDialog(BelowTitleBar, MessageBoxBase):
    """The suggested search amounts for every Town Hall, yours marked."""

    def __init__(self, town_hall: int | None, parent: QWidget):
        from farmbot.config import MAX_TOWN_HALL, town_hall_minimums

        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel("Suggested amounts"))
        self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
            "What a base must offer to be attacked, by your Town Hall: about 1 base in 4 does, from the bases "
            "COCFARM's farms searched. Dark elixir stays 0: with \"Any one is enough\" off, a base would need "
            "it as well."), MUTED)))
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(4)
        for col, title in enumerate(("Town Hall", "Gold", "Elixir", "Dark elixir")):
            grid.addWidget(tint(CaptionLabel(title), MUTED), 0, col, Qt.AlignRight if col else Qt.AlignLeft)
        self.rows: dict[int, list[QLabel]] = {}
        for th in range(1, MAX_TOWN_HALL + 1):
            amounts = town_hall_minimums(th)
            yours = th == town_hall
            kind = StrongBodyLabel if yours else BodyLabel
            cells = [kind(f"{th}  (yours)" if yours else str(th)),
                     *(kind(f"{amounts[k]:,}") for k in ("gold", "elixir", "dark"))]
            for col, cell in enumerate(cells):
                if yours:
                    tint(cell, ACCENT)
                grid.addWidget(cell, th, col, Qt.AlignRight if col else Qt.AlignLeft)
            self.rows[th] = cells
        self.viewLayout.addLayout(grid)
        self.yesButton.setText("Close")
        self.cancelButton.hide()
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(460)
        self.widget.setMaximumWidth(560)


class WhatsNewDialog(BelowTitleBar, MessageBoxBase):
    """What changed in the versions since the player last looked."""

    def __init__(self, notes: list[tuple[str, list[tuple[str, str, str]]]], parent: QWidget):
        from farmbot.whatsnew import KINDS

        super().__init__(parent)
        title = f"What's new in COCFARM {notes[0][0]}" if len(notes) == 1 else "What's new in COCFARM"
        self.viewLayout.addWidget(SubtitleLabel(title))
        # Several versions at once can be taller than the window: they scroll.
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        lines = QVBoxLayout(body)
        lines.setContentsMargins(0, 0, 8, 0)
        for version, changes in notes:
            if len(notes) > 1:
                lines.addSpacing(6)
                lines.addWidget(StrongBodyLabel(f"Version {version}"))
            for kind in KINDS:
                here = [(headline, detail) for k, headline, detail in changes if k == kind]
                if not here:
                    continue
                lines.addSpacing(4)
                section = CaptionLabel(kind)
                tint(section, MUTED)
                lines.addWidget(section)
                for headline, detail in here:
                    lines.addWidget(_wrapping(StrongBodyLabel(f"•  {headline}")))
                    if detail:
                        text = _wrapping(BodyLabel(detail))
                        text.setContentsMargins(18, 0, 0, 4)
                        tint(text, MUTED)
                        lines.addWidget(text)
        scroll = SmoothScrollArea()
        WheelScroll(scroll)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        scroll.setWidget(body)
        body.setFixedWidth(456)  # the window's width less its margins and the scroll bar
        scroll.setFixedHeight(min(body.sizeHint().height(), 420))
        self.viewLayout.addWidget(scroll)
        self.yesButton.setText("Got it")
        self.cancelButton.hide()
        self.setClosableOnMaskClicked(True)  # a click anywhere outside closes it too
        self.widget.setMinimumWidth(520)
        self.widget.setMaximumWidth(620)


class SetupAssistantDialog(BelowTitleBar, MessageBoxBase):
    """Settings suggested for a Town Hall and a goal (``farmbot/assistant.py``),
    the ones in each other's way, and what a pasted log says went wrong."""

    def __init__(self, config: Config, town_hall: int | None, cards: dict, parent: QWidget):
        from farmbot import assistant
        from farmbot.config import MAX_TOWN_HALL

        super().__init__(parent)
        self._assistant, self._config, self._cards, self._town_hall = assistant, config, cards, town_hall
        self.changes: list = []
        self.viewLayout.addWidget(SubtitleLabel("Setup assistant"))
        self.viewLayout.addWidget(_wrapping(tint(CaptionLabel(
            "Pick your Town Hall and what you want most. Nothing changes until you press Apply, and History can "
            "undo it."), MUTED)))

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.th_box, self.goal_box, self.busy_box = ComboBox(), ComboBox(), ComboBox()
        for level in range(1, MAX_TOWN_HALL + 1):
            self.th_box.addItem(str(level))
        self.th_box.setCurrentIndex(max(1, min(MAX_TOWN_HALL, town_hall or 10)) - 1)
        self._goal_keys, self._busy_keys = list(assistant.GOALS), list(assistant.BUSY_MODES)
        for key in self._goal_keys:
            self.goal_box.addItem(tr(assistant.GOALS[key]))
        for key in self._busy_keys:
            self.busy_box.addItem(tr(assistant.BUSY_MODES[key]))
        self.goal_box.setCurrentIndex(0)
        self.busy_box.setCurrentIndex(self._busy_keys.index(assistant.busy_mode(config)))
        self.builder_check = CheckBox("Farm the builder base too")
        self.builder_check.setChecked(config.bot.mode != "home")
        for row, (label, box) in enumerate((("Town Hall", self.th_box), ("Goal", self.goal_box),
                                            ("When every builder is busy", self.busy_box))):
            box.setFixedWidth(220)
            grid.addWidget(BodyLabel(label), row, 0)
            grid.addWidget(box, row, 1)
            box.currentIndexChanged.connect(self._show_changes)
        grid.addWidget(self.builder_check, 3, 1)
        grid.setColumnStretch(2, 1)
        self.builder_check.stateChanged.connect(self._show_changes)
        self.viewLayout.addLayout(grid)

        body = QWidget()
        lines = QVBoxLayout(body)
        lines.setContentsMargins(0, 0, 8, 0)
        self.preview_label = _wrapping(BodyLabel(""))
        self.conflicts_label = _wrapping(BodyLabel(""))
        self.log_input = PlainTextEdit()
        self.log_input.setPlaceholderText("Paste lines of the log here")
        self.log_input.setFixedHeight(76)
        self.log_result = _wrapping(BodyLabel(""))
        self.log_input.textChanged.connect(self._read_log)
        for title, widgets in (("What changes", (self.preview_label,)),
                               ("Settings that don't go together now", (self.conflicts_label,)),
                               ("What went wrong?", (self.log_input, self.log_result))):
            lines.addWidget(StrongBodyLabel(title))
            for w in widgets:
                lines.addWidget(w)
        lines.addStretch()
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        scroll.setFixedHeight(max(160, min(400, parent.height() - 400)))  # (the window can be small)
        scroll.enableTransparentBackground()
        self.viewLayout.addWidget(scroll)

        found = assistant.check_conflicts(config, town_hall)
        self.conflicts_label.setText("\n".join(f"•  {tr(title)}. {tr(tip)}" for _, title, tip in found) or tr("None."))
        tint(self.conflicts_label, WARN if any(how == "warning" for how, _, _ in found) else MUTED)
        self._show_changes()
        self.yesButton.setText("Apply")
        self.cancelButton.setText("Close")
        self.setClosableOnMaskClicked(True)
        self.widget.setMinimumWidth(640)

    def _show_changes(self, *_) -> None:
        from farmbot import snapshots

        self.changes = self._assistant.recommend(
            self._config, self.th_box.currentIndex() + 1, self._goal_keys[self.goal_box.currentIndex()],
            self.builder_check.isChecked(), self._busy_keys[self.busy_box.currentIndex()], self._town_hall)
        new = self._assistant.changed(self._config, self.changes)
        why = {path: reason for path, _, _, reason in self.changes}
        lines = []
        modes = self._assistant.BUSY_MODES
        busy = [modes[self._assistant.busy_mode(c)] for c in (self._config, new)]
        if busy[0] != busy[1]:  # (one choice in the window, three settings)
            lines.append(f"•  {tr('When every builder is busy')}: {tr(busy[0])} → {tr(busy[1])}")
        for change in snapshots.changes(self._config, new):
            if change.path in self._assistant.BUSY_SETTINGS.values():
                continue
            _, name, old, now = review_rows([change], self._cards, self._config, new)[0]
            lines.append(f"•  {name}: {tr(old)} → {tr(now)}\n     {tr(why[change.path])}")
        self.preview_label.setText("\n".join(lines) or tr("Nothing: it's set like that already."))
        self.yesButton.setEnabled(bool(lines))

    def _read_log(self) -> None:
        from farmbot import knownfixes

        text = self.log_input.toPlainText()
        found = knownfixes.find(text)
        self.log_result.setText(knownfixes.told(found) if found else
                                tr("No problem COCFARM knows in these lines.") if text.strip() else "")

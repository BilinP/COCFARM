"""The Reward links page: Supercell's free gifts, from the coc-rewards API."""

from __future__ import annotations

import logging
import time
from datetime import date

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
from qfluentwidgets import BodyLabel, FluentIcon as FIF, PushButton, ToolButton

from farmbot import diag, icons, rewards
from farmbot.guiparts.cards import Card
from farmbot.guiparts.looks import _muted, _wrapping
from farmbot.guiparts.pages import Group, Page
from farmbot.i18n import tr

log = logging.getLogger("farmbot.gui")  # (its lines keep the name they had in gui.py)

AGAIN = 30 * 60_000  # ms between two looks while the page shows (the API changes at most once an hour)


class _RewardsPage(Page):
    """Asks for the links when it shows, and again every so often while it does."""

    def __init__(self, *args, look, **kwargs):
        super().__init__(*args, **kwargs)
        self._look = look
        self.again = QTimer(self, interval=AGAIN, timeout=look)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._look()
        self.again.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        self.again.stop()
        super().hideEvent(event)


def _picture(reward: rewards.Reward):
    """The resource it gives, if it's one; otherwise where it's claimed."""
    label = reward.label.lower()
    if reward.kind == rewards.VOUCHER:
        for word, key in (("dark elixir", "dark"), ("elixir", "elixir"), ("gold", "gold")):
            if word in label:
                return icons.icon(key, 28)
    return FIF.GAME if reward.kind == rewards.VOUCHER else FIF.SHOPPING_CART


def _dates(reward: rewards.Reward, today: date) -> str:
    """When it was added and its last day, as far as they're known."""
    if reward.expires == today:
        return "Ends today"
    if reward.expires:
        return f"Ends {reward.expires.isoformat()}"
    return f"Added {reward.posted.isoformat()}" if reward.posted else "No date given"


class RewardsMixin:
    """The Reward links page (a part of :class:`farmbot.gui.FarmbotWindow`)."""

    def _rewards(self) -> Page:
        page = self.rewards_page = _RewardsPage(
            "rewards", "Reward links", "Free gifts from Supercell. Open a link on the phone or in the emulator you "
            "play on: each works once per account.", look=self._look_for_rewards)
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        self.rewards_note = _muted(_wrapping(BodyLabel("")))
        line.addWidget(self.rewards_note, 1)
        self.rewards_refresh = ToolButton(FIF.SYNC)
        self.rewards_refresh.setToolTip("Refresh")
        self.rewards_refresh.setAccessibleName(tr("Refresh"))
        self.rewards_refresh.clicked.connect(lambda *_: self._look_for_rewards(force=True))
        line.addWidget(self.rewards_refresh, 0, Qt.AlignTop)
        page.layout_.addWidget(row)
        self._reward_groups: list[Group] = []
        self._rewards_shown: tuple | None = None
        self._rewards_busy = False
        return page

    def _look_for_rewards(self, force: bool = False) -> None:
        """Get the links in the background (farmbot/rewards.py decides whether it really asks)."""
        if self._rewards_busy:
            return
        self._rewards_busy = True
        self.rewards_refresh.setEnabled(False)
        if self._rewards_shown is None:
            self.rewards_note.setText("Looking for reward links…")

        def work() -> None:
            try:
                answer = rewards.latest(force)
            except Exception as exc:  # (the button must come back)
                log.error("Reward links failed: %s", diag.failure(exc))
                diag.traceback_to_file(log, exc, "rewards")
                answer = rewards.Answer((), 0.0, "Couldn't get the reward links.")
            self.events.put(("rewards", answer))

        self._spawn(work)

    def _show_rewards(self, answer: rewards.Answer) -> None:
        self._rewards_busy = False
        self.rewards_refresh.setEnabled(True)
        if answer.error:
            self.rewards_note.setText(answer.error)
        elif not answer.rewards:
            self.rewards_note.setText("No reward links right now.")
        else:
            checked = time.strftime("%H:%M", time.localtime(answer.at))
            self.rewards_note.setText(f"Checked at {checked}. Some may be used up already: only the game can tell.")
        today = date.today()
        if (answer.rewards, today) == self._rewards_shown or (answer.error and not answer.rewards and self._reward_groups):
            return  # (nothing new: what's on the page stays as it is)
        self._rewards_shown = (answer.rewards, today)
        for group in self._reward_groups:
            self.rewards_page.layout_.removeWidget(group)
            group.hide()
            group.deleteLater()
        self._reward_groups = []
        for kind, title in ((rewards.VOUCHER, "Claimed in the game"), (rewards.STORE, "Claimed on the Supercell Store")):
            found = [r for r in answer.rewards if r.kind == kind]
            if not found:
                continue
            group = Group(title)
            for reward in found:
                group.addSettingCard(self._reward_card(reward, today))
            self.rewards_page.add(group)
            self._reward_groups.append(group)

    def _reward_card(self, reward: rewards.Reward, today: date) -> Card:
        copy = PushButton(FIF.COPY, "Copy link")
        copy.clicked.connect(lambda: self._copy_reward(copy, reward.url))
        opens = PushButton(FIF.LINK, "Open")
        opens.setToolTip("Open it in your browser")
        opens.clicked.connect(lambda: self._open_reward(reward))
        return Card(_picture(reward), reward.label, _dates(reward, today), copy, opens)

    def _copy_reward(self, button: PushButton, url: str) -> None:
        QApplication.clipboard().setText(url)
        button.setText("Copied")
        QTimer.singleShot(1500, button, lambda: button.setText("Copy link"))

    def _open_reward(self, reward: rewards.Reward) -> None:
        import webbrowser

        if rewards.safe(reward.kind, reward.url):
            webbrowser.open(reward.url)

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
from farmbot.guiparts.looks import _muted, _wrapping, tint
from farmbot.guiparts.pages import Group, Page
from farmbot.i18n import tr
from farmbot.look import GOOD, MUTED, WARN

log = logging.getLogger("farmbot.gui")  # (its lines keep the name they had in gui.py)

PICTURE = 58  # px: a reward's picture
MOST_NAMED = 3  # accounts a card names; more are counted (its tooltip names them all)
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
        automatic = page.add(Group("Automatic"))
        self.switch(automatic, "bot.claim_rewards", FIF.COMPLETED, "Claim them automatically",
                    "While farming, this account claims each new link in the game.")
        self._explain("bot.claim_rewards", "Each account has its own switch. Links that are expired or don't work are "
                      "tried once and marked. Store gifts are claimed on the website, so they're left to you.")
        self.switch(automatic, "bot.claim_shop_gift", FIF.SHOPPING_CART, "Claim the Shop's free gift",
                    "While farming, when the game's Shop button says \"Free!\". Nothing with a price is tapped.")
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
        self._rewards_answer: rewards.Answer | None = None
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
        if answer.error and not answer.rewards and self._reward_groups:
            return  # (what's on the page stays as it is)
        self._rewards_answer = answer
        self._show_claimed()

    def _claims(self) -> dict[str, dict]:
        """What each account has claimed ("": the farm's own, before any account was seen)."""
        names = self.profiles.names()
        if not names:
            return {"": rewards.load_kept(rewards.kept_path(self.village_file(None)))}
        return {name: rewards.load_kept(self.profiles.rewards_path(name)) for name in names}

    def _show_claimed(self) -> None:
        """The links and who has claimed them (again, if either changed)."""
        answer = getattr(self, "_rewards_answer", None)
        if answer is None:
            return  # (the page hasn't been opened)
        today, claims, here = date.today(), self._claims(), self.config.profiles.active or ""
        now = (answer.rewards, today, here, [(name, [rewards.ended(kept, r) for r in answer.rewards])
                                             for name, kept in claims.items()])
        if now == self._rewards_shown:
            return
        self._rewards_shown = now
        for group in self._reward_groups:
            self.rewards_page.layout_.removeWidget(group)
            group.hide()
            group.deleteLater()
        self._reward_groups = []
        dead = {r.code for r in answer.rewards for kept in claims.values() if rewards.ended(kept, r) in rewards.DEAD}
        for title, found in (
                ("Claimed in the game", [r for r in answer.rewards if r.kind == rewards.VOUCHER and r.code not in dead]),
                ("Claimed on the Supercell Store", [r for r in answer.rewards if r.kind == rewards.STORE]),
                ("No longer working", [r for r in answer.rewards if r.code in dead])):
            if not found:
                continue
            group = Group(title)
            for reward in found:
                group.addSettingCard(self._reward_card(reward, today, claims, here))
            self.rewards_page.add(group)
            self._reward_groups.append(group)

    def _reward_card(self, reward: rewards.Reward, today: date, claims: dict[str, dict], here: str) -> Card:
        copy = PushButton(FIF.COPY, "Copy link")
        copy.clicked.connect(lambda: self._copy_reward(copy, reward.url))
        opens = PushButton(FIF.LINK, "Open")
        opens.setToolTip("Open it in your browser")
        opens.clicked.connect(lambda: self._open_reward(reward))
        said, controls = [tr(_dates(reward, today))], [copy, opens]
        have = [name for name, kept in claims.items() if rewards.ended(kept, reward) in rewards.HAVE]
        if reward.kind == rewards.VOUCHER:  # (a store gift is claimed on the website: COCFARM can't tell)
            controls.insert(0, self._claimed_mark(self._ended_for(claims, here, reward)))
            if len(claims) > 1 and have:
                said.append(tr(f"Claimed on {', '.join(have)}") if len(have) <= MOST_NAMED else
                            tr(f"Claimed on {len(have)} of {len(claims)} accounts"))
        card = Card(icons.rewards_icon(rewards.items(reward), PICTURE), reward.label, " · ".join(said), *controls)
        card.setIconSize(PICTURE, PICTURE)
        if len(have) > MOST_NAMED:
            card.setToolTip(", ".join(have))
        return card

    @staticmethod
    def _ended_for(claims: dict[str, dict], here: str, reward: rewards.Reward) -> str | None:
        """What it ended in for the account in use; expired or no such link, whichever account found out."""
        mine = rewards.ended(claims.get(here, {}), reward)
        if mine in rewards.HAVE:
            return mine
        return next((e for kept in claims.values() if (e := rewards.ended(kept, reward)) in rewards.DEAD), mine)

    def _claimed_mark(self, ended: str | None) -> BodyLabel:
        """Whether the account in use has claimed it."""
        text, tone = {None: ("Not claimed yet", MUTED), rewards.CLAIMED: ("✓ Claimed", GOOD),
                      rewards.ALREADY: ("✓ Claimed", GOOD), rewards.EXPIRED: ("Expired", MUTED),
                      rewards.WRONG: ("Doesn't work", MUTED)}.get(ended, ("Couldn't be claimed", WARN))
        mark = BodyLabel(text)
        tint(mark, tone)
        return mark

    def _copy_reward(self, button: PushButton, url: str) -> None:
        QApplication.clipboard().setText(url)
        button.setText("Copied")
        QTimer.singleShot(1500, button, lambda: button.setText("Copy link"))

    def _open_reward(self, reward: rewards.Reward) -> None:
        import webbrowser

        if rewards.safe(reward.kind, reward.url):
            webbrowser.open(reward.url)

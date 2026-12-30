"""Claiming reward links in the game (bot.claim_rewards), and what's remembered for each account."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from farmbot import rewards
from farmbot.bot import Bot
from farmbot.game import Game
from farmbot.rewards import Reward, STORE, VOUCHER
from farmbot.tasks import voucher

from conftest import fixture

LINK = "https://link.clashofclans.com/en/?action=voucher&code=01234567-89ab-cdef-0123-456789abcde{}"
GEMS, GOLD, SOUP = (Reward(VOUCHER, label, LINK.format(n)) for n, label in enumerate(("5x Gems", "500,000 Gold", "Soup")))
NOW = datetime(2026, 12, 30, 9)


class Phone:
    """The game on Max's phone: a link opens "Claim Reward", its Claim ends in ``answers``' next."""

    def __init__(self, *answers, opens=True):
        self.answers, self.opens, self.view, self.opened, self.taps = list(answers), opens, "home", [], []

    def screenshot(self):
        return fixture(f"voucher_{self.view}.png")

    def open_link(self, url, package):
        self.opened.append((url, package))
        if self.opens:
            self.view = "ask"

    def tap(self, x, y):
        self.taps.append((x, y))
        if self.view == "ask" and abs(x - 532) < 70 and abs(y - 413) < 25:  # Claim, not Cancel
            self.view = self.answers.pop(0)
        elif self.view != "home" and abs(x - 430) < 90 and abs(y - 413) < 40:  # Okay
            self.view = "home"

    def foreground_package(self):
        return "game"


def play(phone, vision):
    clock = SimpleNamespace(now=0.0)
    return Game(phone, vision, sleep=lambda s: setattr(clock, "now", clock.now + s), clock=lambda: clock.now,
                ui_scale=1.0, window_scale=0.94)


@pytest.mark.parametrize("answer, ended", [("received", rewards.CLAIMED), ("already", rewards.ALREADY),
                                           ("expired", rewards.EXPIRED), ("wrong", rewards.WRONG)])
def test_a_link_is_claimed_in_the_game(real_vision, answer, ended):
    phone = Phone(answer)
    game = play(phone, real_vision)
    assert voucher.can_claim(game)
    assert voucher.claim(game, GEMS, "game") == ended
    assert phone.opened == [(GEMS.url, "game")] and phone.view == "home" and len(phone.taps) == 2


def test_a_link_that_opens_nothing_taps_nothing(real_vision):
    phone = Phone(opens=False)
    assert voucher.claim(play(phone, real_vision), GEMS, "game") == rewards.NOTHING and phone.taps == []


def test_only_supercells_voucher_links_are_opened():
    phone = Phone()
    game = SimpleNamespace(device=phone)
    for bad in (Reward(VOUCHER, "x", GEMS.url + "' ; reboot"), Reward(STORE, "x", GEMS.url), Reward(VOUCHER, "x", "https://a.b")):
        with pytest.raises(ValueError):
            voucher.claim(game, bad, "game")
    assert phone.opened == []


def test_the_link_reaches_the_game_whole():
    from farmbot.device import AdbDevice

    sent = []
    AdbDevice.open_link(SimpleNamespace(shell=lambda *args: sent.append(args)), GEMS.url, "game")
    assert sent == [("am", "start", "-a", "android.intent.action.VIEW", "-d", f"'{GEMS.url}'", "game")]
    with pytest.raises(ValueError):
        AdbDevice.open_link(SimpleNamespace(shell=sent.append), "https://x/'", "game")


# ---- what's remembered
def test_a_refused_link_is_tried_again_a_few_times_a_claimed_one_never(tmp_path):
    kept = {}
    assert rewards.ended(kept, GEMS) is None and rewards.due(kept, GEMS, NOW)
    rewards.note(kept, GEMS, rewards.CLAIMED, NOW)
    now = NOW
    for left in range(rewards.TRIES - 1, -1, -1):
        rewards.note(kept, GOLD, rewards.REFUSED, now)
        assert not rewards.due(kept, GOLD, now + timedelta(hours=1))
        now += rewards.TRY_AGAIN
        assert rewards.due(kept, GOLD, now) == bool(left)
    path = rewards.kept_path(tmp_path / "Ava.village.json")
    assert path.name == "Ava.rewards.json" and rewards.kept_path(tmp_path / "village.json").name == "rewards.json"
    rewards.save_kept(path, kept)
    kept = rewards.load_kept(path)
    assert [rewards.ended(kept, r) for r in (GEMS, GOLD, SOUP)] == [rewards.CLAIMED, rewards.REFUSED, None]
    assert not rewards.due(kept, GEMS, NOW + timedelta(days=400))
    for dead in rewards.DEAD:  # (an old event's, or no such link: never again)
        rewards.note(kept, SOUP, dead, NOW)
        assert not rewards.due(kept, SOUP, NOW + timedelta(days=400))
    for broken in ("", "[]", "{", '{"x": 3}'):
        path.write_text(broken)
        assert rewards.load_kept(path) == {}


@pytest.mark.parametrize("label, gives", [
    ("CLASHMAS 6,500 Dark Elixir", ["dark_elixir"]), ("x200000 Elixir", ["elixir"]), ("VOUCHER 50000x Gold", ["gold"]),
    ("1x Rune of Elixir", ["rune_of_elixir"]), ("X1 Study Soup", ["study_soup"]), ("Christmas | Clashmas Sleigh", ["clashmas_sleigh"]),
    ("x1 Shield Banner + x1 Book of Fighting + x1 Rune of Elixir + x1 Research Potion",
     ["shield_banner", "book_of_fighting", "rune_of_elixir", "research_potion"]),
    ("CLASHMAS 1x Builder Bite", ["builder_bite"]), ("10x Gems", ["gem"]), ("Something new", ["gift"]),
    ("1x Book of Pets", ["book_of_everything"]), ("Mystery Potion", ["potion"]), ("5x Chests", ["treasure_chest_common"]),
    ("200 Sweet Elixir and 200 Cookie Medals", ["gift"]), ("500,000 Gold, 5 Gems", ["gold", "gem"]), ("", ["gift"])])
def test_what_a_link_gives(label, gives):
    assert rewards.items(Reward(VOUCHER, label, GEMS.url)) == gives


# ---- the bot
@pytest.fixture
def bot(tmp_path, monkeypatch):
    told = SimpleNamespace(claimed=[], ends={}, clock=NOW, shown=0, asked=0)

    def claim(game, reward, package):
        told.claimed.append(reward.label)
        return told.ends.get(reward.label, rewards.CLAIMED)

    def latest():
        told.asked += 1
        return rewards.Answer((GEMS, GOLD, Reward(STORE, "Cake", "https://store.supercell.com/x"), SOUP), 1.0)

    monkeypatch.setattr(voucher, "can_claim", lambda game: True)
    monkeypatch.setattr(voucher, "claim", claim)
    monkeypatch.setattr(rewards, "latest", latest)
    told.bot = SimpleNamespace(
        config=SimpleNamespace(bot=SimpleNamespace(claim_rewards=True), device=SimpleNamespace(package="game")),
        game=None, _account="Ava", _now=lambda: told.clock, _rewards_after=None, _rewards_kept={}, status=lambda text: None,
        checkpoint=lambda: None, _village_path=lambda name: tmp_path / f"{name}.village.json",
        _on_rewards=lambda: setattr(told, "shown", told.shown + 1))

    def run(later=timedelta(0)):
        told.clock += later
        told.claimed.clear()
        Bot._claim_rewards(told.bot)
        return list(told.claimed)

    told.run = run
    return told


def test_each_account_claims_each_link_once(bot):
    assert bot.run() == ["5x Gems", "500,000 Gold", "Soup"] and bot.shown == 3  # (never the store's gift)
    assert bot.run(timedelta(hours=1)) == []
    bot.bot._account, bot.bot._rewards_after = "Max", None
    assert bot.run() == ["5x Gems", "500,000 Gold", "Soup"]


def test_an_expired_or_made_up_link_is_tried_once_and_doesnt_stop_the_others(bot):
    bot.ends = {"5x Gems": rewards.EXPIRED, "500,000 Gold": rewards.WRONG}
    assert bot.run() == ["5x Gems", "500,000 Gold", "Soup"]
    assert bot.run(timedelta(days=5)) == []


def test_off_or_without_adb_nothing_is_asked(bot, monkeypatch):
    bot.bot.config.bot.claim_rewards = False
    assert bot.run() == [] and bot.asked == 0
    bot.bot.config.bot.claim_rewards = True
    monkeypatch.setattr(voucher, "can_claim", lambda game: False)
    assert bot.run() == [] and bot.asked == 0


def test_a_game_that_opens_no_links_is_left_alone(bot):
    bot.ends = {"5x Gems": rewards.NOTHING, "500,000 Gold": rewards.NOTHING}
    assert bot.run() == ["5x Gems", "500,000 Gold"]
    assert bot.run(timedelta(hours=1)) == ["Soup"]  # (the other two: tomorrow)


def test_an_account_without_a_file_is_remembered_while_it_runs(bot):
    bot.bot._village_path = lambda name: None
    assert len(bot.run()) == 3 and bot.run(timedelta(hours=1)) == []

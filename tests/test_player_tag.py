"""One account, one profile, whatever its name looks like: before a profile is
made, the account's player tag says whose village shows. (Reported: a name
with emoji in it, read with another stray letter each time, got a new profile
each time: "AvaeKit", "Ava vKit"...)"""
from __future__ import annotations

import json
import os

import cv2
import numpy as np
import pytest

from farmbot import accounts, identity, instances, logshare, screens, townhall
from farmbot.config import Config
from farmbot.tasks import export, switch_account
from farmbot.tasks.switch_account import Card
from test_accounts import village

AVA, MAX, KIT = "#2PP", "#9QJ8", "#LUV0"
LOOKS = ("AvaeKit", "Ava vKit", "XAva-Kit", "AvaaaKit", "Kit")  # one name with emoji in it, look after look


def exported(tag: str, stamp: int = 1_793_915_980) -> str:
    return json.dumps({"tag": tag, "timestamp": stamp, "buildings": [{"data": townhall.TOWN_HALL, "lvl": 12}]})


@pytest.fixture
def profiles(tmp_path):
    return accounts.Profiles(tmp_path / "profiles")


def seen(profiles, look: str, tag: str = "", ask: bool = False, config: Config | None = None, **kw):
    return accounts.for_account(profiles, config or Config(), accounts.name_mask(village(look)), lambda m: look,
                                tag=tag, ask=ask, **kw)


def carded(profiles, look: str, key: str, tag: str = "", ask: bool = False, screen: bool = False):
    mask = accounts.name_mask(village(look)) if screen else None
    return accounts.for_card(profiles, Config(), mask, None, look, lambda m: look, key=key, tag=tag, ask=ask)


# ---- telling


def test_a_name_never_read_the_same_twice_gets_one_profile(profiles):
    assert seen(profiles, LOOKS[0], ask=True) == (accounts.ASK, False)  # (never made on the name alone)
    assert profiles.names() == []
    assert seen(profiles, LOOKS[0], AVA) == (LOOKS[0], True)
    for look in LOOKS[1:]:
        assert seen(profiles, look, AVA) == (LOOKS[0], False)
        assert carded(profiles, look, "avaid", AVA) == (LOOKS[0], False)
    assert profiles.names() == [LOOKS[0]]


def test_a_look_learnt_is_known_without_the_tag_next_time(profiles):
    seen(profiles, LOOKS[0], AVA)
    seen(profiles, LOOKS[1], AVA)
    assert seen(profiles, LOOKS[1], ask=True) == (LOOKS[0], False)


def test_two_accounts_with_one_name_are_two(profiles):
    assert seen(profiles, "Ava", AVA) == ("Ava", True)
    assert seen(profiles, "Ava", MAX) == ("Ava 2", True)
    assert seen(profiles, "Ava", ask=True) == (accounts.ASK, False)  # (both look the same: only the tag tells)
    assert seen(profiles, "Ava", AVA) == ("Ava", False) and seen(profiles, "Ava", MAX) == ("Ava 2", False)
    assert carded(profiles, "Ava", "kitid", KIT, screen=True) == ("Ava 3", True)


def test_a_new_card_asks_before_a_profile_is_made(profiles):
    seen(profiles, "Max", MAX)
    assert carded(profiles, "Kit", "kitid", ask=True) == (accounts.ASK, False)
    assert carded(profiles, "Kit", "kitid", KIT) == ("Kit", True)
    assert profiles.player_tags.load() == {MAX: "Max", KIT: "Kit"}


def test_a_profile_from_before_tags_is_taken_on_not_copied(profiles):
    profiles.create("Ava", Config(), accounts.name_mask(village("Ava")))
    assert seen(profiles, "Ava", AVA) == ("Ava", False) and profiles.player_tags.kept("Ava") == AVA


def test_copies_already_made_come_down_to_one_and_none_is_deleted(profiles):
    """Their village data has the tag already (kept since long before)."""
    for i, name in enumerate(LOOKS[:3]):
        profiles.create(name, Config(), accounts.name_mask(village(name)))
        townhall.save(profiles.village_path(name), exported(AVA), "2026-12-20")
        os.utime(profiles.path(name), (1000 + (i == 1), ) * 2)
    for look in (LOOKS[3], *LOOKS):
        assert seen(profiles, look, AVA) == (LOOKS[1], False)  # (the one used last, from now on)
    assert len(profiles.names()) == 3 and set(profiles.copies(LOOKS[1])) == {LOOKS[0], LOOKS[2]}


def test_a_copy_with_another_accounts_village_data_is_not_picked_over_the_right_one(profiles):
    for name in ("Ava", "Max"):  # (Max's was saved while Ava was playing under its settings)
        profiles.create(name, Config(), accounts.name_mask(village(name)))
        townhall.save(profiles.village_path(name), exported(AVA), "2026-12-20")
    os.utime(profiles.path("Ava"), (1000, 1000))
    assert seen(profiles, "Ava", AVA) == ("Ava", False)


def test_tags_follow_a_profile_renamed_or_deleted(profiles):
    seen(profiles, "Ava", AVA)
    profiles.rename("Ava", "Main")
    assert seen(profiles, LOOKS[3], AVA) == ("Main", False)
    profiles.delete("Main")
    assert profiles.player_tags.load() == {} and seen(profiles, "Ava", AVA) == ("Ava", True)


def test_a_tag_file_that_cant_be_read_is_no_tags(profiles):
    seen(profiles, "Ava", AVA)
    profiles.player_tags.path.write_text("[broken", encoding="utf-8")
    assert seen(profiles, "Ava", AVA) == ("Ava", False) and profiles.player_tags.kept("Ava") == AVA


def test_only_the_games_letters_are_a_tag():
    assert identity.player_tag(" #2pp ") == "#2PP"
    assert not any(map(identity.player_tag, ("2PP", "#ABC", "#2", "", None, 7)))
    assert townhall.parse(exported(AVA)).tag == AVA and "#2PP" not in logshare.scrub("tag #2PP", words=[])


def test_a_cup_emoji_goes_whole():
    """Coffee brown in a white cup with a grey rim: the rim was left, and read as an "e" or a "v"."""
    card = np.full((600, 200, 3), 255, np.uint8)
    cv2.putText(card, "Ab", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (120, 120, 120), 2)
    cv2.ellipse(card, (120, 32), (14, 10), 0, 0, 360, (190, 190, 190), 2)
    cv2.ellipse(card, (120, 28), (10, 14), 0, 0, 360, (30, 60, 110), -1)
    plain = switch_account.without_emoji(card)
    assert (plain[:, 95:] == 255).all() and (plain[:, :90] == card[:, :90]).all()


# ---- the bot


class Farm:
    """A bot over real profiles: ``cards`` is the game's list (Supercell ID,
    player tag); each look at a village's name draws the next of ``LOOKS``."""

    def __init__(self, make_game, monkeypatch, profiles, cards, looks=None):
        from farmbot.bot import Bot

        self.profiles, self.cards, self.at, self.reads, self.shares = profiles, cards, 0, 0, True
        self.looks = looks or {}
        self.config = Config()
        self.shown = {key: 0 for key, _ in cards}
        game, _ = make_game(lambda d: village(self.look()))
        monkeypatch.setattr(instances, "switching", lambda root=None: True)
        monkeypatch.setattr(instances, "accounts_playing", {})
        monkeypatch.setattr(instances, "account_taken", lambda name: False)
        monkeypatch.setattr(instances, "claim_account", lambda name: None)
        monkeypatch.setattr(screens, "settle", lambda g, steps=None: screens.Screen.HOME)
        monkeypatch.setattr(screens, "identify", lambda g: screens.Screen.HOME)
        monkeypatch.setattr(export, "can_copy", lambda g, clipboard=None: True)
        monkeypatch.setattr(export, "copy_village", self.copy)
        monkeypatch.setattr(switch_account, "switch", self.switch)
        self.game = game
        self.bot = self.start(Bot)
        monkeypatch.setattr(self.bot.notifier, "send", lambda *a, **k: None)

    def start(self, Bot):
        self.bot = Bot(self.game, self.config, on_account=self.on_account, supercell_ids=self.profiles.supercell_ids,
                       player_tags=self.profiles.player_tags, village_path=lambda n: self.profiles.village_path(n or "none"))
        self.game.refresh()
        return self.bot

    def look(self) -> str:
        key = self.cards[self.at][0]
        looks = self.looks.get(key, LOOKS)
        return looks[self.shown[key] % len(looks)]

    def copy(self, game):
        self.reads += 1
        return exported(self.cards[self.at][1]) if self.shares else None

    def on_account(self, mask, picture=None, card=None, create=True, tag="", ask=False):
        read = lambda m: self.look()  # noqa: E731
        if card is not None:
            name = accounts.for_card(self.profiles, self.config, mask, card[0], card[1], read, *card[2:], tag=tag, ask=ask)[0]
        else:
            name = accounts.for_account(self.profiles, self.config, mask, read, create, tag, ask)[0]
        if name and name != accounts.ASK:
            self.config.profiles.active = name
        return name

    def switch(self, game, avoid, seen=None):
        for i, (key, _) in enumerate(self.cards):
            self.shown[key] += 1  # (every look at the list, or the village, reads it another way)
            card = Card(555, 156 + 160 * i, 597, 143, (key, self.looks.get(key, LOOKS)[self.shown[key] % 5 % len(
                self.looks.get(key, LOOKS))], "Town Hall: 12"), beside=tuple(k for k, _ in self.cards if k != key))
            if not avoid(card):
                self.at = i
                return card
        return None


CARDS = [("avaid", AVA), ("maxid", MAX), ("kitid", KIT)]


def test_days_of_starting_and_switching_make_one_profile_an_account(make_game, monkeypatch, profiles):
    """The report: accounts named alike with emoji in every name, none ever read the same twice."""
    from farmbot.bot import Bot

    farm = Farm(make_game, monkeypatch, profiles, CARDS,
                {key: tuple(look.replace("Ava", word) for look in LOOKS[:4])
                 for key, word in (("avaid", "Ava"), ("maxid", "Max"), ("kitid", "Jdoe"))})
    for day in range(6):
        farm.at = day % 3  # (the game opens with the account it was left at)
        farm.shown[CARDS[farm.at][0]] += 1
        farm.config.profiles.active = ""
        bot = farm.start(Bot)
        monkeypatch.setattr(bot.notifier, "send", lambda *a, **k: None)
        bot.check_account()
        assert profiles.player_tags.kept(bot._account) == CARDS[farm.at][1]
        for _ in range(2):
            bot._switch_when_full()
            assert profiles.player_tags.kept(bot._account) == CARDS[farm.at][1]  # (never another's settings)
    assert len(profiles.names()) == 3 and len(profiles.player_tags.load()) == 3


def test_a_known_account_costs_no_trip_to_settings(make_game, monkeypatch, profiles):
    farm = Farm(make_game, monkeypatch, profiles, CARDS, {"avaid": ("Ava",)})
    farm.bot.check_account()
    assert farm.reads == 1 and farm.bot._account == "Ava"
    farm.bot.know_village()
    assert farm.reads == 1 and farm.bot.village.town_hall == 12  # (that same reading is the day's village data)
    farm.bot._account = farm.bot._account_mask = None
    farm.bot.check_account()
    assert farm.reads == 1


def test_a_name_changing_mid_run_is_not_asked_about_every_round(make_game, monkeypatch, profiles):
    farm = Farm(make_game, monkeypatch, profiles, CARDS)
    for _ in range(8):
        farm.bot.check_account()
        farm.shown["avaid"] += 1
        farm.game.refresh()
    assert farm.reads <= 2 and len(profiles.names()) == 1


def test_village_data_of_another_account_puts_the_profile_right(make_game, monkeypatch, profiles):
    farm = Farm(make_game, monkeypatch, profiles, CARDS, {"avaid": ("Ava",), "maxid": ("Max",)})
    seen(profiles, "Ava", AVA)
    seen(profiles, "Max", MAX)
    profiles.supercell_ids.link("avaid", "Max")  # (told wrong once: its card leads to Max's settings)
    farm.bot._account, farm.bot._card_key = "Max", "avaid"
    farm.bot.know_village()
    assert farm.bot._account == "Ava" and farm.config.profiles.active == "Ava"
    assert profiles.supercell_ids.get("avaid") == "Ava"
    assert profiles.village_path("Ava").exists() and not profiles.village_path("Max").exists()


def test_the_days_village_data_teaches_a_profile_its_tag(make_game, monkeypatch, profiles):
    farm = Farm(make_game, monkeypatch, profiles, CARDS, {"avaid": ("Ava",)})
    profiles.create("Ava", Config(), accounts.name_mask(village("Ava")))
    farm.bot.check_account()
    farm.bot.know_village()
    assert farm.reads == 1 and profiles.names() == ["Ava"]  # (once: it's kept)
    assert profiles.player_tags.kept("Ava") == AVA


@pytest.mark.parametrize("hidden", [False, True], ids=["another name shows", "no name shows"])
def test_a_card_linked_to_the_wrong_profile_is_put_right(make_game, monkeypatch, profiles, hidden):
    """Linked wrong by an earlier version, and that profile's village data is today's: nothing else would tell."""
    farm = Farm(make_game, monkeypatch, profiles, CARDS[:2], {"avaid": ("Ava",), "maxid": ("" if hidden else "Max",)})
    seen(profiles, "Ava", AVA)
    seen(profiles, "Kit", KIT)
    profiles.supercell_ids.link("avaid", "Ava")
    profiles.supercell_ids.link("maxid", "Kit")
    farm.bot.check_account()
    farm.bot._switch_when_full()
    assert farm.at == 1 and profiles.player_tags.kept(farm.bot._account) == MAX
    assert farm.bot._account != "Kit" and profiles.supercell_ids.get("maxid") == farm.bot._account


def test_old_copies_come_down_to_one_the_first_time_they_are_played(make_game, monkeypatch, profiles):
    """Their pictures match, so nothing about the name would ask."""
    farm = Farm(make_game, monkeypatch, profiles, CARDS)
    for name in LOOKS[:3]:
        profiles.create(name, Config(), accounts.name_mask(village(name)))
        townhall.save(profiles.village_path(name), exported(AVA), "2026-12-20")
    used = set()
    for _ in range(6):
        farm.config.profiles.active, farm.bot._account, farm.bot._account_mask = "", None, None
        farm.bot._account_by_card = False
        farm.bot.check_account()
        used.add(farm.bot._account)
        farm.shown["avaid"] += 1
        farm.game.refresh()
    assert len(used) == 1 and len(profiles.names()) == 3


def test_a_tag_not_read_once_makes_no_copy(make_game, monkeypatch, profiles):
    farm = Farm(make_game, monkeypatch, profiles, CARDS)
    farm.bot.check_account()
    farm.bot._account_by_card, farm.bot._account_mask = False, None
    farm.shown["avaid"] += 1
    farm.game.refresh()
    missed = []
    monkeypatch.setattr(export, "copy_village",
                        lambda g: missed.append(1) if len(missed) < 2 else farm.copy(g))  # (None twice: not copied)
    farm.bot.check_account()
    assert len(missed) == 2 and farm.reads == 2 and len(profiles.names()) == 1


def test_with_no_clipboard_it_plays_on_and_stops_asking(make_game, monkeypatch, profiles, caplog):
    farm = Farm(make_game, monkeypatch, profiles, CARDS, {"avaid": ("Ava",)})
    farm.shares = False
    farm.bot.check_account()
    assert farm.bot._account == "Ava" and "couldn't be read" in caplog.text
    farm.bot._tag_fails = 3
    assert not farm.bot._reads_tags()


def test_an_account_with_no_name_to_read_is_told_by_its_tag(make_game, monkeypatch, profiles):
    farm = Farm(make_game, monkeypatch, profiles, CARDS, {"avaid": ("",)})
    farm.bot.check_account()
    assert farm.bot._account is None and farm.reads == 0  # (no tag known yet: played as before)
    profiles.create("Ava", Config())
    profiles.player_tags.link(AVA, "Ava")
    farm.bot._said_no_name = False
    assert farm.bot.check_account() and farm.bot._account == "Ava"


def test_the_account_befores_export_left_on_the_clipboard_is_not_this_ones(tmp_path):
    from test_village_data import FakeClipboard, FakeGame

    clip = FakeClipboard(exported(AVA))  # (copied seconds ago, and Max's copy never comes)
    game = FakeGame(clip, copies=exported(AVA))
    assert export.copy_village(game, clip, now=lambda: 1_793_915_990, lock=str(tmp_path / "lock")) is None
    clip = FakeClipboard(exported(AVA))
    game = FakeGame(clip, copies=exported(MAX))
    text = export.copy_village(game, clip, now=lambda: 1_793_915_990, lock=str(tmp_path / "lock"))
    assert townhall.parse(text).tag == MAX

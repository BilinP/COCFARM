from collections import Counter
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from farmbot import accounts, catalog, redact, screens
from farmbot.bot import Bot
from farmbot.config import Config, load_config, save_config
from farmbot.device import AdbDevice, DeviceError
from farmbot.game import Game, Stopped
from farmbot.geometry import Rect
from farmbot.tasks import search, village
from farmbot.vision import Match


KINDS = {
    "stone": ("remove_stones", "Stone", "gold"),
    "tree": ("remove_trees", "Tree", "elixir"),
    "bush": ("remove_bushes", "Bush", "elixir"),
    "trunk": ("remove_trunks", "Trunk", "elixir"),
    "mushroom": ("remove_mushrooms", "Mushroom", "elixir"),
    "gem_box": ("remove_gem_boxes", "Gem Box", "elixir"),
}
CASES = [
    ("stone", 500, "paid"), ("stone", 10_000, "crowded"), ("stone", 20_000, "paid"),
    ("stone", 10_000, "clipped price"), ("stone", 10_001, "wrong fallback price"),
    ("tree", 2_000, "paid"), ("tree", 7_500, "paid"), ("tree", 10_000, "paid"),
    ("gem_box", 1_000, "paid"), ("gem_box", 1_000, "ambiguous"),
    ("gem_box", 1_000, "off"), ("gem_box", 1_000, "master off"), ("gem_box", 999, "price"),
    ("gem_box", 1_000, "other enabled"), ("stone", 500, "no ADB"),
    ("bush", 250, "paid"), ("bush", 251, "price"), ("bush", 250, "protected"),
    ("trunk", 1000, "bright title"), ("trunk", 1001, "price"),
    ("trunk", 1000, "seasonal title"), ("trunk", 1000, "OCR dropped suffix"),
    ("trunk", 1000, "tree title"), ("trunk", 1000, "building"), ("trunk", 1000, "floor"),
    ("mushroom", 100, "paid"), ("mushroom", 1_100, "price"),
    ("mushroom", 100, "protected"), ("mushroom", 100, "currency"), ("mushroom", 100, "floor"),
    ("tree", 2_000, "protected"), ("tree", 2_000, "currency"),
    ("stone", 500, "building"), ("stone", 500, "camera"), ("stone", 500, "account"),
    ("tree", 7_500, "bright title"), ("tree", 7_500, "seasonal title"),
    ("tree", 10_000, "bright title with foliage"),
    ("tree", 7_500, "OCR dropped suffix"),
    ("stone", 20_000, "bright title"), ("stone", 20_000, "seasonal title"),
    ("stone", 20_000, "OCR dropped suffix"), ("stone", 500, "floor"), ("tree", 10_000, "floor"), ("gem_box", 1_000, "floor"),
    ("gem_box", 1_000, "disconnect"), ("stone", 500, "wrong debit"),
    ("tree", 7_500, "unknown debit"), ("gem_box", 1_000, "other currency changed"),
]


@pytest.mark.parametrize("kind,price,case", CASES)
def test_obstacle_checkout_in_normal_home(monkeypatch, kind, price, case):
    flag, label, currency = KINDS[kind]
    cfg = Config()
    cfg.bot.remove_obstacles = case != "master off"
    for option, _, _ in KINDS.values():
        setattr(cfg.bot, option, False)
    setattr(cfg.bot, flag, case != "off")
    cfg.bot.remove_stones |= case == "other enabled"
    cfg.storage.read = False
    cfg.storage.gold = cfg.storage.elixir = 100_000
    cfg.search.min_own_gold_share = cfg.walls.keep_elixir = .05
    floor = 5_000
    balance = price + floor - (case == "floor")
    wallet = replace(search.Loot(30_000, 30_000, 9), **{currency: balance})
    expected = replace(wallet, **{currency: balance - price})
    events = []
    panel = False
    pay_sent = False
    now = 0

    bot = Bot.__new__(Bot)
    bot.config = cfg
    bot._left_selected = bot._home_fresh = bot._pending = False
    bot._account_mask = object()
    bot._extra_paused, bot._extra_fails = {}, Counter()
    for name in ("read_storage_max", "know_village", "checkpoint", "_collect", "_loot_cart",
                 "_gravestones", "_treasury", "_snacks", "_clan_visit", "_capital",
                 "_clan_games", "_browse", "_centred", "status"):
        setattr(bot, name, Mock(__name__=name))

    def _upgrades():
        events.append("upgrades")

    bot._upgrades = _upgrades
    game = bot.game = Game(None, SimpleNamespace(scales={}))
    game.rng = None
    game.scale = 1.0
    game.ledger = Mock()
    game.uses = lambda _: False
    game.screen = np.zeros((920, 1177, 3), dtype=np.uint8)
    game.refresh = lambda: game.screen
    game.deselect = Mock()
    game.check_in_front = Mock()
    game.clock = lambda: now
    game.has = lambda _: True
    target = Match(f"obstacles/map/{kind}", 530, 380, .82 if kind == "gem_box" else .95, 22, 30)
    second = Match(target.name, 600, 350, .97, 22, 30)

    def find_all(name, threshold=None, region=None):
        assert name != "obstacles/map/stone" or case != "other enabled"
        if name == target.name:
            assert threshold == (.80 if kind == "gem_box" else .90)
            assert region == Rect(123, 55, 907 if kind == "mushroom" else 897,
                                  {"stone": 617, "tree": 651, "mushroom": 702}.get(kind, 582))
            return [target, second] if case in {"ambiguous", "crowded"} else [target]
        if not panel or case == "building":
            return []
        assert threshold == .90
        panel_currency = ("gold" if currency == "elixir" else "elixir") if case == "currency" else currency
        return {
            f"obstacles/title/{kind}": [Match(name, 589, 669, .99, 62, 24)],
            "obstacles/remove": [Match(name, 589, 774, .99, 35, 15)],
            f"obstacles/{panel_currency}": [Match(name, 589, 739, .99, 14, 14)],
        }.get(name, [])

    def select(match):
        nonlocal panel
        assert match == (second if case == "crowded" else target)
        events.append("select")
        panel = True

    def dispatch(x, y):
        nonlocal pay_sent
        assert (x, y) == (589, 774)
        events.append("pay")
        pay_sent = True
        if case == "disconnect":
            raise DeviceError("simulated ADB response loss")

    def read_bank(*_):
        if not pay_sent:
            return wallet
        if case == "unknown debit":
            return None
        if case == "wrong debit":
            return wallet
        if case == "other currency changed":
            return replace(expected, gold=expected.gold - 1)
        return expected

    def wait(seconds, **_):
        nonlocal now
        now += seconds

    game.find_all = find_all
    game.tap_match = select

    def read_price(region, _font, style=None):
        if kind == "mushroom":
            assert region == Rect(540, 696, 98, 26)
            assert style is not None and style.min_value == 225
        if case in ("clipped price", "wrong fallback price"):
            assert region in (Rect(540, 690, 98, 30), Rect(540, 696, 98, 26))
            return None if region.y == 690 else price
        return price

    game.read_number = read_price
    game.wait = wait
    game.device = SimpleNamespace() if case == "no ADB" else SimpleNamespace(tap_once=dispatch)
    for name in ("leave_battle", "clear_popups", "close_all_windows", "deselect"):
        monkeypatch.setattr(village, name, Mock())
    monkeypatch.setattr(village, "_obstacle_view_offset", lambda *_: None if case == "camera" else (0, 0))
    monkeypatch.setattr(screens, "identify", lambda *_, **__: screens.Screen.HOME)
    monkeypatch.setattr(accounts, "name_mask", lambda _: None if case == "account" else bot._account_mask)
    monkeypatch.setattr(accounts, "likeness", lambda *_: 1.0)
    alternate_titles = {"bright title", "bright title with foliage", "seasonal title", "OCR dropped suffix"}
    if case in alternate_titles:
        band = village.OBSTACLE_TITLE
        pixels = game.screen[band.y:band.y + band.h, band.x:band.x + band.w]
        pixels[12:36, 94:198] = (180, 240, 255)
        pixels[4:10, 27:35] = (180, 240, 255)  # foliage glint above the title
        pixels[22:24, 34:36] = (180, 196, 201)  # small isolated highlight
        if case == "OCR dropped suffix":
            pixels[14:35, 207:218] = (180, 196, 201)  # a pale letter the bright filter would drop
        if case == "bright title with foliage":
            pixels[19:24, 205:208] = (180, 240, 255)
            pixels[21:24, 214:218] = (180, 240, 255)

    def read_title(_, zoom):
        if case in alternate_titles:
            if zoom == 2.0:
                return [(Rect(94, 11, 104, 26), {"stone": "Stoue", "tree": "nee", "trunk": "TRONk"}[kind])]
            if case == "seasonal title":
                return [(Rect(57, 9, 178, 30), f"Winter {label}")]
            if kind == "tree" and zoom != 2.5:
                return [(Rect(94, 9, 102, 30), "Teee")]
            return [(Rect(94, 9, 102, 30), label)]
        title = {"protected": "Curious Stump", "tree title": "Tree"}.get(case, label)
        return [(Rect(100, 10, 88, 25), title)]

    monkeypatch.setattr(redact, "read_text", read_title)
    monkeypatch.setattr(search, "own_resources", read_bank)

    uncertain = {"disconnect", "wrong debit", "unknown debit", "other currency changed"}
    if case in uncertain:
        with pytest.raises(Stopped, match="debit could not be verified"):
            bot.maintain_village()
    else:
        bot.maintain_village()

    verified = case in {"paid", "crowded", "other enabled", "bright title", "bright title with foliage", "clipped price"}
    assert bot._left_selected == verified
    sent = case in uncertain or verified
    selected = case not in {"off", "master off", "ambiguous", "no ADB"}
    assert events == ["upgrades"] + (["select"] if selected else []) + (["pay"] if sent else [])


def test_obstacle_setting_round_trips_with_stock_defaults(tmp_path):
    path = tmp_path / "farmbot.toml"
    cfg = load_config(None)
    assert not cfg.bot.remove_obstacles
    assert all(getattr(cfg.bot, name) is True for name, _, _ in KINDS.values())
    cfg.bot.remove_trees = cfg.bot.remove_stones = False
    save_config(cfg, path)
    cfg = load_config(path)
    assert cfg.bot.remove_gem_boxes and cfg.bot.remove_bushes and cfg.bot.remove_trunks and cfg.bot.remove_mushrooms
    assert not cfg.bot.remove_obstacles
    assert not cfg.bot.remove_trees and not cfg.bot.remove_stones


@pytest.mark.parametrize("old_tree", [False, True])
def test_legacy_obstacle_settings_keep_only_previously_enabled_kinds(tmp_path, old_tree):
    path = tmp_path / "farmbot.toml"
    path.write_text(f"[bot]\n# Keep this comment\nremove_trees = {str(old_tree).lower()}\n")
    cfg = load_config(path)
    assert cfg.bot.remove_obstacles is old_tree
    assert cfg.bot.remove_trees is old_tree
    assert all(not getattr(cfg.bot, name) for name, _, _ in KINDS.values() if name != "remove_trees")
    cfg.bot.remove_obstacles = not old_tree
    save_config(cfg, path)
    assert "# Keep this comment" in path.read_text()
    saved = load_config(path).bot
    assert saved.remove_obstacles is not old_tree
    assert saved.remove_trees is old_tree and not saved.remove_gem_boxes


@pytest.mark.parametrize("flag,contents", [
    ("remove_obstacles", 'remove_obstacles = "false"'),
    ("remove_gem_boxes", 'remove_obstacles = true\nremove_gem_boxes = "false"'),
    ("remove_trees", 'remove_trees = "true"'),
    ("remove_stones", "remove_stones = 1"),
])
def test_obstacle_settings_reject_nonbooleans_on_load(tmp_path, flag, contents):
    path = tmp_path / "farmbot.toml"
    path.write_text(f"[bot]\n{contents}\n")
    with pytest.raises(ValueError, match=rf"bot\.{flag} must be true or false"):
        load_config(path)


def test_adb_payment_tap_does_not_retry():
    device = AdbDevice.__new__(AdbDevice)
    device.adb_path, device.serial, device._server = "adb", "example", []
    device._call = Mock(side_effect=DeviceError("request may have been sent"))
    device._adb = Mock()
    with pytest.raises(DeviceError):
        device.tap_once(15, 30)
    device._call.assert_called_once_with(
        ["adb", "-s", "example", "shell", "input", "tap", "15", "30"],
        ("shell", "input", "tap", "15", "30"),
    )
    device._adb.assert_not_called()


@pytest.mark.parametrize("kind", KINDS)
def test_obstacle_pictures_can_be_added_through_the_catalog(tmp_path, kind):
    from farmbot.vision import TemplateLibrary

    library = TemplateLibrary(tmp_path)
    game = SimpleNamespace(has=library.has)
    assert not village.obstacle_pictures(game, kind)
    keys = (f"obstacles/map/{kind}", f"obstacles/title/{kind}",
            "obstacles/remove", "obstacles/gold", "obstacles/elixir")
    for key in keys:
        picture = catalog.BY_NAME[key]
        assert not picture.required and picture.folder == (key == keys[0])
        catalog.save_crop(tmp_path, picture, np.zeros((20, 30, 3), np.uint8),
                          "variant" if picture.folder else "")
    assert village.obstacle_pictures(game, kind)

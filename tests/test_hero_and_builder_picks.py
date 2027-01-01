"""Picked heroes (upgrade.heroes_only) and the builder base's own picks (builder.upgrade_only,
builder.upgrade_research_only): first picked, first upgraded, and nothing else
(unless the rest are to follow: ``..._then_rest``)."""

from types import SimpleNamespace

import pytest

from farmbot import bob, gamedata, townhall, upgradable
from farmbot.config import Config, load_config, save_config
from farmbot.form import apply_form, form_values
from farmbot.tasks import build_list, row_names, upgrade
from farmbot.tasks.build_list import LOCKED, UPGRADED, Row
from farmbot.tasks.search import Loot


@pytest.fixture
def shop(monkeypatch):
    """A Build list stand-in: ``rows`` is {(filter's type, resource): [(price, name)]}, dearest first."""
    shop = SimpleNamespace(rows={}, spent=[], looks=[], filter=(None, None), locked=(), unreadable=False)
    shop.game = SimpleNamespace(has=lambda name: False, clock=lambda: 0.0, refresh=lambda: None,
                                unupgradable={}, free_rest_until=1.0,  # (free walls: none looked for)
                                list_scrolled=False)  # (a look leaves it scrolled down, whatever it's filtered to)
    resource_of = {b: (lst, r) for lst in (upgrade.HOME, upgrade.BUILDER) for r, b in lst.resource_filter.items()}
    kind_of = {b: k for k, b in upgrade.KIND_FILTER.items()}

    def set_filter(game, resource, kind, sort, lst):
        shop.filter = (kind_of.get(kind), resource_of[resource][1] if resource else "elixir")
        return bool(shop.rows.get(shop.filter))

    def picked_rows(game, budget, lst, picks, skip=None, which="buildings"):
        shop.looks.append(picks)
        if shop.unreadable:
            return None
        if shop.game.list_scrolled:
            return []  # (the picks are above what's on show)
        shop.game.list_scrolled = True
        found = []
        for r in budget:
            for price, n in shop.rows.get((shop.filter[0], r), ()):
                row = Row(r, price, 0, 0, 10)
                if n in picks and price <= budget[r] and not build_list.passed_over(row, skip):
                    found.append((picks.index(n), row, n))
                    if n == picks[0]:
                        return found  # (as the real one: it stops at the top pick)
        return found

    def first_affordable(game, budget, lst, skip=None, only=None, pages=None):
        found = [Row(r, price, 0, 0, 10) for r in budget for price, n in shop.rows.get((shop.filter[0], r), ())
                 if price <= budget[r]]
        return None if not found else found[-1 if shop.game.list_scrolled else 0]  # (the dearest, looked for from the top)

    def spend(game, row, budget, read, what, lst):
        bought = next(x for x in shop.rows[shop.filter[0], row.kind] if x[0] == row.price)
        if bought[1] in shop.locked:
            return LOCKED
        shop.spent.append(bought[1])
        for rows in shop.rows.values():  # (gone from the list, whatever it's filtered to)
            if bought in rows:
                rows.remove(bought)
        budget[row.kind] -= row.price
        return UPGRADED

    def find_row(game, kind, price, name, lst, which="buildings"):
        return Row(kind, price, 0, 0, 10) if (price, name) in shop.rows.get((shop.filter[0], kind), ()) else None

    for name, stub in {"set_filter": set_filter, "picked_rows": picked_rows, "first_affordable": first_affordable,
                       "_spend": spend, "find_row": find_row, "open_tab": lambda *a: None,
                       "_list_open": lambda *a: True, "tab_free": lambda *a: 1, "busy": lambda g: False,
                       "list_shown": lambda g: True, "forget_filters": lambda g: None,
                       "free_builders": lambda g: getattr(g, "free", 2), "free_lab": lambda g: 1, "_open_list": lambda g: True,
                       "close_all_windows": lambda g: None, "_leave": lambda g: None}.items():
        monkeypatch.setattr(upgrade, name, stub)
    monkeypatch.setattr(build_list, "to_top", lambda g: setattr(g, "list_scrolled", False))
    return shop


def _home(shop, kinds, builders, budget, **kw):
    return upgrade._in_order(shop.game, kinds, upgrade.HOME_SPEND, "none", True, budget, builders, None,
                             upgrade.leaving_town_hall(upgrade.HOME), **kw)


def test_the_hero_picked_first_goes_first_even_when_cheaper(shop):
    shop.rows = {("hero", "dark"): [(300, "Archer Queen"), (100, "Barbarian King")],
                 ("hero", "elixir"): [(500, "Grand Warden")]}
    picks = ("Barbarian King", "Grand Warden")
    assert _home(shop, ["hero"], 3, {"dark": 1000, "elixir": 1000}, heroes_only=picks) == 2
    assert shop.spent == ["Barbarian King", "Grand Warden"]  # (never the Queen, though she could be paid for)


def test_an_unpicked_hero_isnt_bought_as_a_building(shop):
    # Unfiltered by type, the list has the heroes in it too: the dearest there is the Queen.
    shop.rows = {(None, "dark"): [(300, "Archer Queen"), (200, "Dark Barracks")],
                 ("army", "dark"): [(200, "Dark Barracks")]}
    _home(shop, ["hero", "building"], 1, {"dark": 1000}, heroes_only=("Barbarian King",))
    assert shop.spent == ["Dark Barracks"]


def test_no_heroes_picked_is_any_hero_as_before(shop):
    shop.rows = {("hero", "dark"): [(300, "Archer Queen"), (100, "Barbarian King")]}
    _home(shop, ["hero"], 1, {"dark": 1000})
    assert shop.spent == ["Archer Queen"]


def test_no_building_picked_found_doesnt_hide_the_heroes_picked(shop):
    shop.rows = {(None, "dark"): [(200, "Dark Barracks")], ("hero", "dark"): [(100, "Barbarian King")]}
    _home(shop, ["building", "hero"], 1, {"dark": 1000}, only=("Cannon",), heroes_only=("Barbarian King",))
    assert shop.spent == ["Barbarian King"]


def _village_round(shop, cfg, toward=None, total=2):
    shop.game.has = lambda name: True
    return upgrade.upgrade_builder_base(shop.game, cfg.builder, lambda *a: Loot(1000, 1000, 0), {"gold", "elixir"},
                                        total=total, toward=toward)


def _builder_config(**values):
    cfg = Config()
    cfg.builder.upgrade, cfg.builder.upgrade_heroes, cfg.builder.upgrade_builders = True, False, 2
    for name, value in values.items():
        assert hasattr(cfg.builder, name), name
        setattr(cfg.builder, name, value)
    return cfg


def test_the_builder_base_upgrades_only_whats_picked_first_to_last(shop):
    shop.rows = {(None, "gold"): [(400, "Giant Cannon"), (300, "Roaster"), (200, "Crusher")],
                 (None, "elixir"): [(500, "Drop Ship"), (100, "Bomber")]}
    cfg = _builder_config(upgrade_only=["Crusher", "Roaster"], upgrade_research_only=["Bomber"])
    assert _village_round(shop, cfg) == 3
    assert shop.spent == ["Bomber", "Crusher", "Roaster"]


def test_bobs_picks_go_before_the_players_and_dont_hide_them(shop):
    shop.rows = {(None, "gold"): [(300, "Roaster"), (200, "Crusher")], (None, "elixir"): [(100, "Bomber")]}
    cfg = _builder_config(upgrade_only=["Crusher"], upgrade_research_only=["Bomber"])
    # What B.O.B wants isn't in the list: the player's picks are still looked for, the same round.
    _village_round(shop, cfg, bob.Picks(("B.O.B Control",), ("Night Witch",), heroes=False))
    assert shop.spent == ["Bomber", "Crusher"]


def test_the_rest_of_the_heroes_follow_the_picked_with_the_switch_on(shop):
    shop.rows = {("hero", "dark"): [(300, "Archer Queen"), (200, "Minion Prince"), (100, "Barbarian King")]}
    budget = {"dark": 1000}
    assert _home(shop, ["hero"], 3, budget, heroes_only=("Barbarian King",), then_rest=("hero",)) == 3
    assert shop.spent == ["Barbarian King", "Archer Queen", "Minion Prince"]


def test_the_rest_get_no_builder_the_picks_took(shop):
    shop.rows = {("hero", "dark"): [(300, "Archer Queen"), (100, "Barbarian King")]}
    _home(shop, ["hero"], 1, {"dark": 1000}, heroes_only=("Barbarian King",), then_rest=("hero",))
    assert shop.spent == ["Barbarian King"]


def test_every_pick_goes_before_the_rest_in_the_builder_base(shop):
    # The look through the list stops at the top pick: the second pick still goes before the dearest.
    rows = [(400, "Giant Cannon"), (300, "Roaster"), (200, "Crusher")]
    shop.rows = {(None, "gold"): list(rows), ("defense", "gold"): list(rows)}
    shop.game.free = 3
    cfg = _builder_config(upgrade_only=["Roaster", "Crusher"], upgrade_then_rest=True, upgrade_lab=False,
                          upgrade_builders=3)
    _village_round(shop, cfg, total=3)
    assert shop.spent == ["Roaster", "Crusher", "Giant Cannon"]


def test_a_locked_top_pick_doesnt_let_the_rest_past_the_second(shop):
    rows = [(400, "Giant Cannon"), (300, "Roaster"), (200, "Crusher")]
    shop.rows, shop.locked = {(None, "gold"): list(rows), ("defense", "gold"): list(rows)}, ("Roaster",)
    cfg = _builder_config(upgrade_only=["Roaster", "Crusher"], upgrade_then_rest=True, upgrade_lab=False,
                          upgrade_builders=1)
    _village_round(shop, cfg)
    assert shop.spent == ["Crusher"]


def test_other_research_starts_when_none_picked_can(shop):
    shop.rows = {(None, "elixir"): [(500, "Drop Ship"), (100, "Bomber")]}
    cfg = _builder_config(upgrade_research_only=["Night Witch"], upgrade_buildings=False)
    assert _village_round(shop, cfg) == 0
    cfg.builder.upgrade_research_then_rest = True
    assert _village_round(shop, cfg) == 1
    assert shop.spent == ["Drop Ship"]


def test_a_pick_paid_with_the_second_resource_is_looked_for_from_the_top_too(shop):
    shop.rows = {(None, "gold"): [(300, "Giant Cannon")], (None, "elixir"): [(200, "Army Camp"), (100, "Star Laboratory")]}
    _village_round(shop, _builder_config(upgrade_only=["Army Camp"], upgrade_lab=False))
    assert shop.spent == ["Army Camp"]


def test_picked_research_still_goes_before_the_rest(shop):
    shop.rows = {(None, "elixir"): [(500, "Drop Ship"), (100, "Bomber")]}
    cfg = _builder_config(upgrade_research_only=["Bomber"], upgrade_research_then_rest=True, upgrade_buildings=False)
    _village_round(shop, cfg)
    assert shop.spent == ["Bomber"]


def test_with_the_names_unreadable_the_rest_dont_go_ahead_of_the_picks(shop):
    shop.unreadable = True
    shop.rows = {(None, "gold"): [(400, "Giant Cannon")], ("defense", "gold"): [(400, "Giant Cannon")],
                 (None, "elixir"): [(500, "Drop Ship")]}
    cfg = _builder_config(upgrade_only=["Crusher"], upgrade_then_rest=True,
                          upgrade_research_only=["Bomber"], upgrade_research_then_rest=True)
    assert _village_round(shop, cfg) == 0 and shop.spent == []


def test_every_pick_is_a_name_the_list_can_be_read_for():
    assert set(row_names.PICKS["home_heroes"]) == set(gamedata.HEROES.values()) - {"Battle Machine", "Battle Copter"}
    assert set(row_names.PICKS["home_heroes"]) <= set(row_names.KNOWN)
    buildings, research = row_names.PICKS["builder_buildings"], row_names.PICKS["builder_research"]
    assert set(buildings) <= set(row_names.KNOWN) and set(research) <= set(row_names.RESEARCH_KNOWN)
    assert len(set(buildings)) == len(buildings) and len(set(research)) == len(research)
    # Walls and the heroes have switches of their own.
    assert not {"Wall", "Battle Machine", "Battle Copter"} & set(buildings)
    assert {gamedata.BUILDINGS[i] for i in townhall.BB_DEFENSES} <= set(buildings)
    # More camps can be built (a Reinforcement Camp was in the list for 4,000,000 elixir on 30 Dec 2026).
    assert {"Army Camp", "Reinforcement Camp"} <= set(buildings)


def test_the_picks_round_trip_in_the_order_picked(tmp_path):
    cfg = Config()
    form = form_values(cfg)
    assert form["upgrade.heroes_only"] == form["builder.upgrade_only"] == form["builder.upgrade_research_only"] == []
    form.update({"upgrade.heroes_only": ["Royal Champion", "Cannon", "Archer Queen"],
                 "builder.upgrade_only": ["Roaster", "Wizard Tower", "Crusher"],
                 "builder.upgrade_research_only": ["Night Witch", "Golem", "Bomber"]})
    switches = ("upgrade.heroes_then_rest", "builder.upgrade_then_rest", "builder.upgrade_research_then_rest")
    assert not any(form[s] for s in switches)  # (off: only what's picked)
    form.update(dict.fromkeys(switches, True))
    apply_form(cfg, form)
    save_config(cfg, tmp_path / "farmbot.toml")
    cfg = load_config(tmp_path / "farmbot.toml")
    assert cfg.upgrade.heroes_only == ["Royal Champion", "Archer Queen"]
    assert cfg.builder.upgrade_only == ["Roaster", "Crusher"]
    assert cfg.builder.upgrade_research_only == ["Night Witch", "Bomber"]
    assert all(form_values(cfg)[s] is True for s in switches)


def test_a_hero_not_picked_isnt_left_to_start(tmp_path, monkeypatch):
    from farmbot.botparts.upgrades import UpgradesMixin

    village = townhall.Village(14, {townhall.LABORATORY: (12, 1)})
    survey = tmp_path / "upgradable.json"
    monkeypatch.setattr(upgradable, "path_for", lambda path: survey)
    cfg = Config()
    from datetime import datetime

    bot = SimpleNamespace(config=cfg, village=village, _account=None, _village_path=lambda a: None,
                          _now=datetime.now, locked=lambda: {}, _planned_upgrade=lambda: cfg.upgrade)

    def left(names):
        upgradable.save(survey, "buildings", village, names, "2026-12-30")
        return not UpgradesMixin._slots_left(bot, {"builders": True, "lab": False})["builders"]

    cfg.upgrade.heroes_only = ["Barbarian King"]
    assert left({"Barbarian King"}) and left({"Cannon"})
    assert not left({"Archer Queen"})  # (any building, but only the King)
    cfg.upgrade.heroes_then_rest = True
    assert left({"Archer Queen"})
    cfg.upgrade.heroes_then_rest = False
    cfg.upgrade.only = ["Mortar"]
    assert left({"Barbarian King"}) and not left({"Archer Queen", "Cannon"})

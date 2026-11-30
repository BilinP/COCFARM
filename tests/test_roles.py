"""Troops and spells by role: each card told apart by its picture, troops
going in tanks first and Wall Breakers in groups, a Jump on the way in,
Rage with the troops, and a Freeze, Heal or Poison a while later."""

import math
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from farmbot import armybar, redline, roles
from farmbot.armybar import Card
from farmbot.config import Config
from farmbot.tasks import attack

from test_plan import CountingBattle, facing, one_side, sides_of
from conftest import draw_button
from test_redline import CX, CY, base_screen, diamond_distance


# -- telling cards apart -------------------------------------------------------
def _card(left: int, kind: str = "troop") -> Card:
    return Card(left, left + 90, 700, 810, kind, 120.0)


def _bar(patterns: list[np.ndarray], kinds: list[str]) -> tuple[np.ndarray, list[Card]]:
    """A screen whose cards show ``patterns`` where a card's picture is."""
    screen = np.zeros((920, 1177, 3), np.uint8)
    cards = [_card(100 + i * 100, kind) for i, kind in enumerate(kinds)]
    for card, pattern in zip(cards, patterns):
        art = armybar.card_art(screen, card)
        art[:] = cv2.resize(pattern, (art.shape[1], art.shape[0]), interpolation=cv2.INTER_NEAREST)
    return screen, cards


def _pattern(seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 255, (8, 8, 3), dtype=np.uint8)


def test_each_card_is_the_unit_its_picture_matches_best():
    screen, cards = _bar([_pattern(1), _pattern(2), _pattern(3)], ["troop", "spell", "single"])
    known = {"giant": [armybar.card_art(screen, cards[0])], "rage_spell": [armybar.card_art(screen, cards[1])],
             "archer": [armybar.card_art(screen, cards[2])]}
    found = roles.identify(screen, cards, known)
    assert found == {cards[0]: "giant", cards[1]: "rage_spell"}  # (a hero card is never a troop or spell)
    assert roles.label(cards[0], found) == "troop giant" and roles.label(cards[2], found) == "single"


def test_a_card_two_pictures_match_about_as_well_is_left_unknown():
    # (The Heal and the Jump bottle look alike: the best has to be clearly the best.)
    screen, cards = _bar([_pattern(1)], ["spell"])
    picture = armybar.card_art(screen, cards[0])
    near = picture.copy()
    half = len(near) // 2
    near[:half] = 255 - near[:half]  # half of it the same
    assert roles.identify(screen, cards, {"healing_spell": [picture], "jump_spell": [picture]}) == {}
    assert roles.identify(screen, cards, {"healing_spell": [picture], "jump_spell": [near]}) == {
        cards[0]: "healing_spell"}
    assert roles.identify(screen, cards, {"healing_spell": [near]}) == {}  # (not alike enough: unknown)


def test_another_look_of_a_unit_counts_too():
    screen, cards = _bar([_pattern(5)], ["troop"])
    other, _ = _bar([_pattern(6)], ["troop"])
    looks = [armybar.card_art(other, cards[0]), armybar.card_art(screen, cards[0])]
    assert roles.identify(screen, cards, {"barbarian": looks}) == {cards[0]: "barbarian"}


def test_the_shipped_pictures_are_found_by_name(tmp_path):
    from farmbot.vision import TemplateLibrary

    from farmbot.catalog import PICTURES
    from farmbot.game import T

    assert roles.UNIT_DIR == T.UNIT_CARDS and any(p.name == T.UNIT_CARDS and p.folder for p in PICTURES)
    library = TemplateLibrary("templates")
    known = roles.pictures(library)
    assert {"barbarian", "archer", "barch_squad", "giant", "wall_breaker", "rage_spell", "healing_spell",
            "jump_spell", "freeze_spell", "poison_spell", "haste_spell", "bat_spell"} <= set(known)
    assert set(known) - set(roles.OLDER) <= set(roles.TROOP_ROLES) | set(roles.SPELL_ROLES)  # each has a role
    (tmp_path / "cards" / "units" / "giant").mkdir(parents=True)
    cv2.imwrite(str(tmp_path / "cards" / "units" / "giant" / "old.png"), _pattern(1))
    assert list(roles.pictures(TemplateLibrary(tmp_path))) == ["giant"]  # (a folder of looks)
    assert roles.pictures(TemplateLibrary(tmp_path / "none")) == {}


def test_troops_go_tanks_first_then_up_close_then_wall_breakers_then_ranged():
    archer, breaker, giant, unknown, barch = (_card(i * 100) for i in range(5))
    found = {archer: "archer", breaker: "wall_breaker", giant: "giant", barch: "barch_squad"}
    assert roles.troop_order([archer, breaker, giant, unknown, barch], found) == [giant, unknown, barch, breaker,
                                                                                  archer]
    assert roles.troop_order([archer, unknown], {}) == [archer, unknown]  # (none told apart: as the bar has them)


def test_wall_breakers_go_a_group_to_a_spot():
    assert list(roles.grouped(iter([(1, 1), (2, 2)]))) == [(1, 1)] * 3 + [(2, 2)] * 3


# -- in a battle ---------------------------------------------------------------
def screen_with(sim):
    shown = base_screen()
    sim.draw(shown)
    return shown


@pytest.fixture(autouse=True)
def _results_elsewhere(monkeypatch, tmp_path):
    monkeypatch.setattr(attack, "RESULT_SCREENS", tmp_path / "results")


def battle(make_game, monkeypatch, cards, names, for_stars=False, on=True):
    """A battle with ``cards`` ((kind, count) each), the bar's troop and
    spell cards being ``names`` (None: no picture matches it)."""
    sim = CountingBattle(cards)
    line = redline.detect(screen_with(CountingBattle(cards)), Config().redline)
    drops = []  # (card index, point, time)
    holder = {}

    def tap(x, y):
        before = len(sim.deployed)
        sim.tap(x, y)
        if len(sim.deployed) > before:
            drops.append((sim.selected, sim.deployed[-1][1], holder["game"].clock()))

    def identify(screen, bar, known):
        units = sorted((c for c in bar if c.kind in ("troop", "spell")), key=lambda c: c.left)
        return {c: n for c, n in zip(units, names) if n}

    def screen(device):
        # The battle is over (its result showing) once the whole bar is out.
        shown = screen_with(sim)
        if all(c["count"] == 0 for c in sim.cards):
            draw_button(shown, "buttons/return_home", 1400, 300)
        return shown

    def count(game, card, cfg):  # (the simulated bar draws no count the bot can read)
        return next((c["count"] for c in sim.cards if abs(c["left"] - card.left) < 20 and c["count"]), None)

    monkeypatch.setattr(roles, "pictures", lambda library: {"giant": [np.zeros((4, 4, 3), np.uint8)]})
    monkeypatch.setattr(roles, "identify", identify)
    monkeypatch.setattr(attack, "read_count", count)
    game, _ = make_game(screen, on_tap=tap)
    holder["game"] = game
    cfg = Config()
    cfg.attack.spells, cfg.attack.unit_roles, cfg.attack.waves = "all", on, 1
    cfg.human.enabled = False
    attack.attack(game, cfg, for_stars=for_stars)
    return drops, line


ARMY = [("troop", 8), ("troop", 6), ("troop", 4), ("spell", 2), ("spell", 1), ("spell", 1)]
NAMES = ["archer", "wall_breaker", "giant", "rage_spell", "healing_spell", "poison_spell"]


def _first(drops, index):
    return next(i for i, (card, _, _) in enumerate(drops) if card == index)


def test_farming_by_role(make_game, monkeypatch):
    drops, line = battle(make_game, monkeypatch, ARMY, NAMES)
    assert _first(drops, 2) < _first(drops, 1) < _first(drops, 0)  # Giants, Wall Breakers, Archers
    breakers = [p for card, p, _ in drops if card == 1]
    assert len(breakers) == 6 and all(math.dist(a, b) < 10 for a, b in zip(breakers[0::3], breakers[1::3]))
    assert all(math.dist(a, b) < 10 for a, b in zip(breakers[0::3], breakers[2::3]))  # three to a spot
    last_troop = max(t for card, _, t in drops if card in (0, 1, 2))
    rages = [(p, t) for card, p, t in drops if card == 3]
    assert len(rages) == 2 and all(t - last_troop < 3 for _, t in rages)  # with the troops...
    assert len({facing(p, line) for p, _ in rages}) == 2 and all(diamond_distance(p) < 0.8 for p, _ in rages)
    # ...round the base's outer part, where they are. The Heal and Poison a while after.
    (heal_at, heal_t), = [(p, t) for card, p, t in drops if card == 4]
    (poison_at, poison_t), = [(p, t) for card, p, t in drops if card == 5]
    rage_t = min(t for _, t in rages)
    assert heal_t - rage_t == pytest.approx(roles.LATER[roles.HEAL], abs=2.5)
    assert poison_t - rage_t == pytest.approx(roles.LATER[roles.POISON], abs=2.5)
    assert math.dist(poison_at, (CX, CY)) < math.dist(heal_at, (CX, CY))  # the Poison on the middle


def test_off_or_with_no_card_told_apart_the_bar_plays_as_before(make_game, monkeypatch):
    def plays(names, on):
        drops, _ = battle(make_game, monkeypatch, ARMY, names, on=on)
        return [card for card, _, _ in drops]

    before = plays(NAMES, on=False)
    assert before[:8] == [0] * 8 and before.index(1) < before.index(2)  # bar order, spells after the troops
    assert plays([None] * 6, on=True) == before


def test_a_star_battle_jumps_the_walls_in_its_way_first(make_game, monkeypatch):
    cards = [("troop", 10), ("spell", 1), ("spell", 2)]
    drops, line = battle(make_game, monkeypatch, cards, ["archer", "jump_spell", "freeze_spell"], for_stars=True)
    order = [card for card, _, _ in drops]
    assert order[0] == 1  # the Jump before anyone goes in
    side = one_side([p for card, p, _ in drops if card == 0], line)
    jump = drops[0][1]
    assert side and facing(jump, line) == side and diamond_distance(jump) < 0.85
    freezes = [(p, t) for card, p, t in drops if card == 2]
    last_troop = max(t for card, _, t in drops if card == 0)
    assert len(freezes) == 2 and all(facing(p, line) == side for p, _ in freezes)  # further in on the push
    assert all(t - last_troop >= Config().attack.star_spell_delay + roles.LATER[roles.FREEZE] - 1 for _, t in freezes)


def test_a_heal_goes_as_soon_as_a_hero_is_hurt(monkeypatch):
    hero, heal = _card(100, "single"), _card(300, "spell")
    cast = []
    monkeypatch.setattr(attack, "cast_at", lambda game, card, *a: cast.append(card))
    health = {"now": 0.9}
    monkeypatch.setattr(armybar, "hero_health", lambda screen, card: health["now"])
    game = SimpleNamespace(clock=lambda: 10.0, screen=np.zeros((4, 4, 3), np.uint8))
    game.later_spells = [attack.LaterSpell(heal, roles.HEAL, 18.0, None, 1, heroes=[hero])]
    attack.cast_due(game, Config())
    assert cast == []  # healthy, and not its time yet
    health["now"] = 0.5
    attack.cast_due(game, Config())
    assert cast == [heal] and game.later_spells == []


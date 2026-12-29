"""The builder hero left on the bar (27 Dec 2026, a phone's screen): the hero's tap was
refused, colours of the map behind the card passed for a health bar, and the troops were
sent to the same refused spot. The green swap button shows only while a hero waits."""

from __future__ import annotations

import random
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from farmbot.builderparts import heroes
from farmbot.config import BuilderConfig
from farmbot.tasks import builder
from conftest import fixture


@pytest.mark.parametrize("name", ["bb_ready.webp", "bb_stage2.webp", "bb_rocky.webp"])
@pytest.mark.parametrize("colour", [(40, 40, 230), (30, 210, 240), (60, 230, 120)])
def test_colours_behind_a_waiting_heros_card_are_no_health_bar(name, colour):
    cfg, screen = BuilderConfig(), fixture(name).copy()
    x, y = cfg.hero_x, cfg.card_y
    screen[y - 66:y - 48, x - 38:x + 40] = colour
    assert heroes.hero_waits(screen, cfg) and not heroes.hero_out(screen, cfg)


def test_a_hero_on_the_field_has_no_swap_button():
    screen = fixture("bb_mixed.webp")
    assert not heroes.hero_waits(screen, BuilderConfig()) and heroes.hero_out(screen, BuilderConfig())


@pytest.mark.parametrize("refused", [0, 6, 99])
def test_a_hero_still_waiting_goes_in_where_the_troops_did(monkeypatch, refused):
    """Six taps refused: placed after the troops, on their spot. Refused for good: no endless tries."""
    cfg, ready, state = BuilderConfig(switch_hero=False), [1, 2], {"on": None, "left": refused, "hero": None, "taps": 0}

    def tap(x, y, **kw):
        if y == cfg.card_y:
            state["on"] = "hero" if x == cfg.hero_x else "troop"
        elif state["on"] == "hero":
            state["taps"] += 1
            if state["left"]:
                state["left"] -= 1
            else:
                state["hero"] = state["hero"] or (x, y)
        elif ready:
            ready.pop(0)

    screen = np.zeros((920, 1177, 3), np.uint8)
    game = SimpleNamespace(rng=random.Random(0), vision=object(), screen=screen, clock=lambda: 0.0, tap=tap,
                           refresh=lambda: screen, wait=lambda *a, **k: None, uses=lambda name: False,
                           note=lambda *a: None, zoom_out=lambda **k: None, stop_fast_taps=lambda: None,
                           tap_many=lambda points, **k: [tap(*p) for p in points])

    def card(screen, x, cfg):
        return "ready" if x in [builder.slot_x(i, cfg) for i in ready] else "out"

    monkeypatch.setattr(builder, "pick_corner", lambda *a: ("left", (200, 468)))
    monkeypatch.setattr(builder, "base_centre", lambda *a: (590, 450))
    monkeypatch.setattr(builder, "hero_out", lambda *a: state["hero"] is not None)
    monkeypatch.setattr(builder, "hero_waits", lambda *a: state["hero"] is None)
    monkeypatch.setattr(builder, "troop_count", lambda *a: 1)
    monkeypatch.setattr(builder, "card_state", card)
    monkeypatch.setattr("farmbot.builderparts.cards.card_state", card)
    builder.deploy_stage(game, cfg)
    assert not ready and state["taps"] == {0: 1, 6: 7, 99: 12}[refused]
    assert (state["hero"] is None) == (refused == 99)


def test_a_hurt_hero_only_selected_is_still_waiting():
    """Live (28 Dec): tapping the hero's card lifts it, and the bar of a hero hurt on the first base
    with it, up to where a placed hero's shows."""
    screen = np.zeros((778, 1735, 3), np.uint8)
    screen[600:778, 250:900] = fixture("bb_hero_selected_hurt.png")
    cfg = replace(BuilderConfig(), hero_x=315, card_y=683, card_step=103.6 * 1.06)
    assert heroes.hero_waits(screen, cfg) and not heroes.hero_out(screen, cfg)

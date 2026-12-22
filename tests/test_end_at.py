"""Ending a battle once the Overall Damage or the stars reach what's set
(attack.end_at_damage / end_at_stars, builder.end_at_damage / end_at_stars)."""

import pytest

from conftest import fixture
from farmbot import result
from farmbot.config import BuilderConfig, Config
from farmbot.tasks import attack, search
from farmbot.tasks.search import Loot


def _font():
    from test_league_bonus import _font as font

    return font()


@pytest.mark.parametrize("name, lit", [
    ("battle_live.webp", ["silver"]),  # Home: one white star
    # (Clan Capital raids: the same corner, the stars not earned dark.)
    ("capital_fortress_fine.webp", ["silver", "silver"]),  # two, the third dark
    ("capital_rings.webp", ["silver"]),  # one, two dark
    ("battle_dragons_out.jpg", []),  # 0%: none shown
    ("bb_copter.webp", ["silver", "bronze", "bronze"]),  # 124%: the second base's first star on the first
    ("bb_mixed.webp", []),  # 40%: three dark ones
])
def test_the_stars_lit_during_a_battle(name, lit):
    assert result.battle_stars(fixture(name)) == lit


@pytest.mark.parametrize("name", ["th2_battle.webp", "bar_queen_bob.webp"])
def test_no_stars_read_while_scouting(name):
    assert result.battle_stars(fixture(name)) is None


def test_stars_earned_at_home_and_on_the_builder_base():
    assert result.stars_earned(["silver", "silver"]) == 2
    # Builder Base: the first base's three bronze, one turned silver by the second base's first star.
    assert result.stars_earned(["silver", "bronze", "bronze"], builder=True) == 4
    assert result.stars_earned(["bronze", "bronze"], builder=True) == 2
    assert result.stars_earned(["silver"] * 3, builder=True) == 6


def test_builder_base_damage_reads_past_100():
    assert result.overall_damage(fixture("bb_copter.webp"), _font(), most=200) == 124
    assert result.overall_damage(fixture("bb_copter.webp"), _font()) is None  # (home: never over 100)


def _home_battle(make_game, monkeypatch, cfg, damage=None, stars=None, no_loot=False, **kwargs):
    """A home battle whose loot never changes; ``damage(look)`` and
    ``stars(look)`` what the corner shows. Returns the look End Battle was
    pressed at and when (s into the battle), or Nones."""
    from conftest import draw_button
    from test_flow import near, scout_screen

    state = {"looks": 0}

    def screen_of(device):
        state["looks"] += 1
        screen = scout_screen((20_000, 20_000))
        draw_button(screen, "buttons/end_battle", 100, 700)
        return screen

    def on_tap(x, y):
        if near((x, y), 130, 720) and "ended_at" not in state:
            state["ended_at"], state["ended_t"] = state["looks"], game.clock() - started

    game, _ = make_game(screen_of, on_tap=on_tap)
    started = game.clock()
    monkeypatch.setattr(attack, "damage_font", lambda g: object())
    monkeypatch.setattr(attack.result, "overall_damage",
                        lambda screen, font: damage(state["looks"]) if damage else None)
    monkeypatch.setattr(attack.result, "battle_stars",
                        lambda screen: ["silver"] * stars(state["looks"]) if stars else [])
    cfg.attack.end_when_no_loot, cfg.attack.end_at_loot_share, cfg.attack.end_when_full = no_loot, 0, False
    cfg.attack.no_loot_seconds = 5
    cfg.attack.battle_timeout = 60
    try:
        attack.finish_battle(game, cfg, **kwargs)
    except attack.ResultNotFound:
        pass  # (no result screen drawn: only when it was left matters)
    return state.get("ended_at"), state.get("ended_t")


def test_a_home_battle_ends_at_the_damage_set(make_game, monkeypatch):
    cfg = Config()
    cfg.attack.end_at_damage = 0.6
    ended, when = _home_battle(make_game, monkeypatch, cfg, damage=lambda look: 30 + look * 2)
    assert ended is not None and when < 30  # (well before the time limit, 60 s)
    assert 30 + (ended - 1) * 2 >= 60  # not before 60% was read (twice)


def test_a_home_battle_ends_at_the_stars_set(make_game, monkeypatch):
    cfg = Config()
    cfg.attack.end_at_stars = 2
    ended, when = _home_battle(make_game, monkeypatch, cfg, stars=lambda look: min(look // 10, 3))
    assert ended is not None and ended >= 21 and when < 30  # two stars from the 20th look, read twice


def test_rising_damage_doesnt_hold_off_leaving_when_the_loot_stops(make_game, monkeypatch):
    """Rising damage keeps a league battle going (defences give damage, no
    loot); with only End at this damage set, the loot rule stays as it was."""
    cfg = Config()
    cfg.attack.end_at_damage = 0.95
    ended, when = _home_battle(make_game, monkeypatch, cfg, damage=lambda look: min(30 + look, 90), no_loot=True)
    assert ended is not None and when < 15  # no loot for ~5 s (and a little spread), the damage still rising


def test_league_battles_leave_at_the_league_damage_only():
    cfg = Config()
    cfg.attack.end_at_damage, cfg.attack.end_at_stars = 0.5, 1
    league = attack.league_settings(cfg).attack
    assert (league.end_at_damage, league.end_at_stars) == (0, 0)


def test_a_misread_star_doesnt_end_a_home_battle(make_game, monkeypatch):
    cfg = Config()
    cfg.attack.end_at_stars = 1
    ended, when = _home_battle(make_game, monkeypatch, cfg, stars=lambda look: 1 if look == 5 else 0)
    assert when is None or when >= 60  # (only the time limit, 60 s, ends it)


def test_both_off_a_home_battle_isnt_ended_by_damage_or_stars(make_game, monkeypatch):
    ended, when = _home_battle(make_game, monkeypatch, Config(), damage=lambda look: 100,
                                stars=lambda look: 3)
    assert when is None or when >= 60  # (only the time limit, 60 s, ends it)


def test_a_battle_fought_for_stars_isnt_ended_at_the_damage_set(make_game, monkeypatch):
    cfg = Config()
    cfg.attack.end_at_damage, cfg.attack.end_at_stars = 0.5, 1
    ended, when = _home_battle(make_game, monkeypatch, cfg, damage=lambda look: 80, stars=lambda look: 1,
                                for_stars=True)
    assert when is None or when >= 60  # (the time limit)


def _builder_battle(make_game, monkeypatch, cfg, damage=None, lit=None):
    """A one-base builder battle that ends by itself after 60 s. Returns
    when (s) End Battle was pressed, or None."""
    from conftest import blank_screen
    from farmbot.game import T
    from farmbot.tasks import builder

    game, _ = make_game(lambda d: blank_screen())
    game.clock.now = 0.0
    ended = []
    monkeypatch.setattr(builder, "start_battle", lambda g: None)
    monkeypatch.setattr(builder, "deploy_stage", lambda g, c, first=False: (0.0, []))
    monkeypatch.setattr(builder, "stage_reset", lambda g: False)
    monkeypatch.setattr(builder, "_finish", lambda g, stages: builder.BattleResult(stages))
    monkeypatch.setattr(builder, "end_battle", lambda g: ended.append(game.clock()) or True)
    monkeypatch.setattr(attack, "damage_font", lambda g: object())
    monkeypatch.setattr(builder.result, "overall_damage",
                        lambda screen, font, most=100: None if not damage or damage(game.clock()) > most
                        else damage(game.clock()))
    monkeypatch.setattr(builder.result, "battle_stars", lambda screen: lit(game.clock()) if lit else [])
    real_find = game.find
    monkeypatch.setattr(game, "find", lambda name, *a, **k: game.clock() > 60
                        if name == T.BB_RETURN_HOME else real_find(name, *a, **k))
    builder.attack(game, cfg)
    return ended[0] if ended else None


def test_a_builder_battle_ends_at_the_damage_set_both_bases_together(make_game, monkeypatch):
    cfg = BuilderConfig(troop_abilities=False, speed_up=False, use_hero=False, end_at_damage=1.2)
    ended = _builder_battle(make_game, monkeypatch, cfg, damage=lambda t: round(t * 4))  # 120% at 30 s
    assert ended is not None and 30 <= ended < 33


def test_a_builder_battle_ends_at_the_stars_set(make_game, monkeypatch):
    # The first base's three bronze stars by 20 s; at 40 s the second base's first star.
    def lit(t):
        return ["bronze"] * 3 if t < 40 else ["silver", "bronze", "bronze"]

    cfg = BuilderConfig(troop_abilities=False, speed_up=False, use_hero=False, end_at_stars=4)
    ended = _builder_battle(make_game, monkeypatch, cfg, lit=lit)
    assert ended is not None and 40 <= ended < 43


def test_both_off_a_builder_battle_isnt_ended_by_damage_or_stars(make_game, monkeypatch):
    cfg = BuilderConfig(troop_abilities=False, speed_up=False, use_hero=False)
    assert _builder_battle(make_game, monkeypatch, cfg, damage=lambda t: 200, lit=lambda t: ["silver"] * 3) is None


# ------------------------------------------------- a dark elixir run (attack.dark_run)
GOLD, DARK = 500_000, 4000


@pytest.fixture
def dark_battle(make_game, caplog):
    """A battle whose loot shows as ``loot(seconds in)``, watched by the real
    finish_battle. Returns when it was left (s; None: it wasn't), what the
    log said and the share returned."""
    from conftest import draw_button
    from test_flow import near, scout_screen

    def fight(loot, target=(GOLD, GOLD, DARK), dark=True, room=None, **settings):
        state = {}

        def screens(device):
            screen = scout_screen(loot(game.clock() - started))
            draw_button(screen, "buttons/end_battle", 100, 700)
            if "left" in state and "home" not in state:
                draw_button(screen, "buttons/return_home", 900, 300)
            return screen

        def on_tap(x, y):
            if near((x, y), 130, 720):
                state.setdefault("left", game.clock() - started)
            elif "left" in state and near((x, y), 930, 320):
                state["home"] = True

        game, _ = make_game(screens, on_tap=on_tap)
        started = game.clock()
        cfg = Config()
        cfg.human.enabled = False  # (the waits as set)
        cfg.attack.battle_timeout = 60
        for name, value in settings.items():
            setattr(cfg.attack, name, value)
        caplog.clear()
        caplog.set_level("INFO")
        taken = attack.finish_battle(game, cfg, target=target and Loot(*target), room=room, dark=dark)
        return state.get("left"), caplog.text, taken
    return fight


@pytest.mark.parametrize("kind", [0, 1])
def test_other_loot_coming_in_keeps_a_dark_run_going_until_its_first_dark_elixir(dark_battle, kind):
    # The army is still on its way to a storage in the middle of the base.
    def loot(t):
        left = [GOLD, GOLD, DARK]
        left[kind] -= int(t) * 1000
        return left

    when, said, _ = dark_battle(loot)
    assert when >= 60 and "time limit" in said


def test_gold_still_coming_in_does_not_keep_a_dark_run_going_after_it(dark_battle):
    def loot(t):
        return GOLD - int(t) * 1000, GOLD, DARK if t < 20 else 3000

    when, said, _ = dark_battle(loot)
    assert 35 <= when < 41 and "no dark elixir gained for 15s" in said
    when, said, _ = dark_battle(loot, dark=False)  # (any other battle goes on for the gold)
    assert when >= 60 and "time limit" in said


def test_dark_elixir_coming_in_keeps_a_dark_run_going(dark_battle):
    when, _, _ = dark_battle(lambda t: (GOLD, GOLD, DARK - int(t) * 20))
    assert when >= 60


def test_a_dark_run_no_loot_comes_in_from_is_left(dark_battle):
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, DARK))
    assert 15 <= when < 20 and "no loot gained for 15s" in said


def test_a_dark_run_leaves_once_the_share_of_dark_elixir_is_taken(dark_battle):
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, DARK if t < 10 else 300))
    assert 10 <= when < 14 and "92% of the base's dark elixir taken" in said


def test_the_share_counts_what_the_drills_gave_before_the_army(dark_battle):
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, 1000 if t < 10 else 300))
    assert 10 <= when < 14 and "92% of the base's dark elixir taken" in said


def test_most_of_the_gold_and_elixir_taken_does_not_end_a_dark_run(dark_battle):
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, 500) if t < 10 else (1000, 1000, 500), target=(GOLD, GOLD, 500))
    assert 25 <= when < 31 and "no loot gained" in said


def test_a_loot_boost_leaves_the_share_right(dark_battle, make_game, monkeypatch):
    # The search judges a base with the boost taken off, but gives its loot as shown, as the battle shows it.
    from test_flow import scout_screen

    monkeypatch.setattr(search, "loot_boost", lambda *args: 2)
    game, _ = make_game(lambda d: scout_screen((GOLD, GOLD, DARK)))
    cfg, judged = Config(), []
    cfg.search.min_gold = cfg.search.min_elixir = cfg.search.min_dark = 0
    target = search.search(game, cfg.search, cfg.regions, lambda loot, ok: judged.append(loot))
    assert judged == [Loot(GOLD // 2, GOLD // 2, DARK // 2)]
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, DARK if t < 10 else 300),
                                target=(target.gold, target.elixir, target.dark))
    assert 10 <= when < 14 and "92% of the base's dark elixir taken" in said


@pytest.mark.parametrize("room", [{"gold": 1}, {"gold": 1, "dark": 9999}])
def test_full_gold_storages_do_not_end_a_dark_run(dark_battle, room):
    when, said, _ = dark_battle(lambda t: (GOLD - int(t) * 1000, GOLD, DARK), room=room)
    assert when >= 60 and "full" not in said


def test_a_full_dark_elixir_storage_does(dark_battle):
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, DARK if t < 10 else 3400), room={"gold": 9_000_000, "dark": 500})
    assert 12 <= when < 17 and "the dark elixir storage is full" in said  # (read twice)


@pytest.mark.parametrize("at", [0, 6])
def test_a_single_0_is_not_all_the_dark_elixir_taken(dark_battle, at):
    # (read_loot gives 0 for a number it can't make out)
    def loot(t):
        return GOLD, GOLD, 0 if at <= t < at + 2 else DARK

    when, said, _ = dark_battle(loot, room={"dark": 500})
    assert 15 <= when < 20 and "no loot gained for 15s" in said


def test_a_0_after_the_first_dark_elixir_is_no_dark_elixir_gained(dark_battle):
    def loot(t):
        return GOLD - int(t) * 1000, GOLD, DARK if t < 10 else 0 if 16 <= t < 20 else 3000

    when, said, _ = dark_battle(loot, room={"dark": 3500})
    assert 25 <= when < 31 and "no dark elixir gained for 15s" in said


def test_dark_elixir_never_read_leaves_the_other_rules(dark_battle):
    when, said, taken = dark_battle(lambda t: (GOLD - min(int(t), 20) * 1000, GOLD, 0), room={"dark": 500})
    assert 34 <= when < 41 and "no loot gained for 15s" in said
    assert taken is None and "Took" not in said
    when, said, _ = dark_battle(lambda t: (GOLD - int(t) * 1000, GOLD, 0), room={"dark": 500})
    assert when >= 60 and "time limit" in said


@pytest.mark.parametrize("target", [None, (GOLD, GOLD, 0)])
@pytest.mark.parametrize("room", [None, {"dark": 0}])
def test_a_base_whose_dark_elixir_wasnt_scouted(dark_battle, target, room):
    when, said, _ = dark_battle(lambda t: (GOLD, GOLD, DARK if t < 10 else 300), target=target, room=room)
    assert 25 <= when < 31 and "no dark elixir gained for 15s" in said


def test_misread_gold_does_not_hide_the_dark_elixir(dark_battle):
    # Its last digits missed once: every reading after it looks like more loot than before.
    def loot(t):
        return 500 if 4 <= t < 6 else GOLD, GOLD, DARK if t < 12 else 300

    when, said, _ = dark_battle(loot)
    assert 12 <= when < 16 and "92% of the base's dark elixir taken" in said


def by_look(*dark, gold_too=True):
    """The dark elixir each look reads (they're 2 s apart), the last one from
    then on; the gold still coming in, or not."""
    return lambda t: (GOLD - int(t) * 1000 * gold_too, GOLD, dark[min(int(t / 2 + 0.01), len(dark) - 1)])


def test_one_cut_off_dark_elixir_number_is_dropped(dark_battle):
    # 4000 read as 300 once: kept, it would end the battle, and hide every right reading after it.
    when, said, _ = dark_battle(by_look(4000, 300, 3900, 3800, 3700, 3500))
    assert 25 <= when < 29 and "no dark elixir gained for 15s" in said  # (from the last drop, 10 s in)
    assert "Took 12% of the base's dark elixir" in said


def test_a_cut_off_number_does_not_start_the_second_stage(dark_battle):
    when, said, _ = dark_battle(by_look(4000, 300, 4000))
    assert when >= 60 and "time limit" in said and "Took 0% of" in said


def test_a_cut_off_number_is_no_loot_coming_in(dark_battle):
    when, said, _ = dark_battle(by_look(*[4000] * 5, 300, 4000, gold_too=False))
    assert 15 <= when < 19 and "no loot gained for 15s" in said


def test_a_second_low_reading_in_a_row_ends_a_dark_run(dark_battle):
    when, said, _ = dark_battle(by_look(4000, 300, 300))
    assert 4 <= when < 6 and "92% of the base's dark elixir taken" in said


def test_a_look_not_read_between_two_low_readings_says_nothing(dark_battle):
    when, said, _ = dark_battle(by_look(4000, 300, 0, 300))
    assert 6 <= when < 8 and "92% of the base's dark elixir taken" in said
    when, said, _ = dark_battle(by_look(4000, 300, 0, 4000, 300, 4000))  # (back up: the low one is forgotten)
    assert when >= 60 and "time limit" in said


def test_a_dark_run_returns_the_share_of_all_the_loot(dark_battle):
    # (The window shows it beside all the base offered.) Dark elixir counts 100 times: 370,000 of 1,400,000.
    _, said, taken = dark_battle(lambda t: (GOLD, GOLD, DARK if t < 10 else 300))
    assert "Took 92% of the base's dark elixir" in said
    assert taken == pytest.approx(370_000 / 1_400_000)


@pytest.mark.parametrize("rule", [{"damage": lambda look: 80}, {"stars": lambda look: 2}])
def test_the_damage_and_the_stars_set_end_a_dark_run_too(make_game, monkeypatch, rule):
    cfg = Config()
    cfg.attack.end_at_damage, cfg.attack.end_at_stars = 0.6, 2
    ended, when = _home_battle(make_game, monkeypatch, cfg, dark=True, **rule)
    assert ended is not None and when < 5


def test_dark_only_keeps_the_dark_elixir():
    assert attack.dark_only(Loot(1, 2, 3)) == Loot(0, 0, 3)


def test_the_settings_are_in_the_form():
    from farmbot.form import apply_form, form_values, validate

    cfg = Config()
    form = form_values(cfg)
    assert form["attack.end_at_damage"] == "0" and str(form["builder.end_at_stars"]) == "0"  # off at first
    form["attack.end_at_damage"], form["attack.end_at_stars"] = "65", "2"
    form["builder.end_at_damage"], form["builder.end_at_stars"] = "150", "5"
    assert not validate(form)[1]
    apply_form(cfg, form)
    assert (cfg.attack.end_at_damage, cfg.attack.end_at_stars) == (0.65, 2)
    assert (cfg.builder.end_at_damage, cfg.builder.end_at_stars) == (1.5, 5)
    form["builder.end_at_stars"] = "7"
    assert "builder.end_at_stars" in validate(form)[1]


def test_end_when_full_turned_off_in_the_window_is_kept():
    # It wasn't a form field: the window showed it off, the bot kept it on and ended battles on full storages
    # (Discord, 11 Dec 2026). The Clock Tower's switch was the same.
    from farmbot.form import apply_form, form_values

    cfg = Config()
    apply_form(cfg, {**form_values(cfg), "attack.end_when_full": False, "builder.clock_tower": False})
    assert cfg.attack.end_when_full is False and cfg.builder.clock_tower is False
    assert form_values(cfg)["attack.end_when_full"] is False

"""One minimum on gold + elixir added up (search.min_gold_elixir), in place of the two separate ones."""

import logging
import random
from dataclasses import replace
from datetime import datetime

import pytest

from farmbot import playmodes
from farmbot.config import Config, SearchConfig, load_config, save_config
from farmbot.form import form_values, plan_facts, plan_summary, plan_warning, validate
from farmbot.tasks import search
from farmbot.tasks.search import Loot, closeness, eased, is_worth_attacking, near_miss, without_full


def wants(total=2_000_000, **kw):
    return SearchConfig(**{"min_gold": 1_200_000, "min_elixir": 1_200_000, "min_dark": 0,
                           "min_gold_elixir": total, **kw})


UNEVEN = Loot(2_000_000, 500_000, 0)


def test_off_by_default_the_separate_minimums_alone_decide():
    assert Config().search.min_gold_elixir == 0
    off = wants(0)
    assert not is_worth_attacking(UNEVEN, off) and is_worth_attacking(Loot(1_200_000, 1_200_000, 0), off)
    assert closeness(UNEVEN, off) == 500_000 / 1_200_000
    # Any one enough, all three set: the total at 0 is no fourth one, always met.
    assert not is_worth_attacking(Loot(1, 1, 1), wants(0, min_dark=5_000, match_any=True))


def test_gold_and_elixir_added_up_take_the_place_of_the_two():
    assert is_worth_attacking(UNEVEN, wants())
    assert is_worth_attacking(Loot(0, 2_000_000, 0), wants())
    assert not is_worth_attacking(Loot(1_000_000, 999_999, 50_000), wants())  # (dark elixir isn't in it)


def test_the_dark_elixir_minimum_still_counts():
    both = wants(min_dark=5_000)
    assert not is_worth_attacking(UNEVEN, both) and is_worth_attacking(replace(UNEVEN, dark=5_000), both)
    either = replace(both, match_any=True)
    assert is_worth_attacking(UNEVEN, either) and is_worth_attacking(Loot(0, 0, 5_000), either)
    assert not is_worth_attacking(Loot(900_000, 900_000, 4_999), either)
    assert not is_worth_attacking(Loot(9, 9, 9), wants(match_any=True))  # (no dark minimum: not one that's met)


def test_a_full_storage_is_left_out_and_half_asked_of_the_other():
    for any_one in (False, True):
        left = without_full(wants(match_any=any_one), {"gold"})
        assert is_worth_attacking(Loot(0, 1_000_000, 0), left)
        assert not is_worth_attacking(Loot(9_000_000, 999_999, 0), left)  # its gold would be lost
        left = without_full(wants(match_any=any_one), {"elixir"})
        assert is_worth_attacking(Loot(1_000_000, 0, 0), left)
        assert not is_worth_attacking(Loot(999_999, 9_000_000, 0), left)


def test_a_full_storage_with_a_dark_elixir_minimum_too():
    left = without_full(wants(min_dark=5_000), {"gold"})
    assert is_worth_attacking(Loot(0, 1_000_000, 5_000), left)
    assert not is_worth_attacking(Loot(0, 1_000_000, 4_999), left)
    left = without_full(wants(min_dark=5_000, match_any=True), {"gold"})
    assert is_worth_attacking(Loot(0, 0, 5_000), left) and is_worth_attacking(Loot(0, 1_000_000, 0), left)
    assert not is_worth_attacking(Loot(9_000_000, 999_999, 4_999), left)
    # Gold and elixir both full: dark elixir alone decides.
    for any_one in (False, True):
        left = without_full(wants(min_dark=5_000, match_any=any_one), {"gold", "elixir"})
        assert is_worth_attacking(Loot(0, 0, 5_000), left)
        assert not is_worth_attacking(Loot(9_000_000, 9_000_000, 4_999), left)
    # Dark elixir full: the total alone decides.
    for any_one in (False, True):
        left = without_full(wants(min_dark=5_000, match_any=any_one), {"dark"})
        assert is_worth_attacking(UNEVEN, left) and not is_worth_attacking(Loot(1, 1, 90_000), left)


@pytest.mark.parametrize("full", [{"gold", "elixir"}, {"gold", "elixir", "dark"}])
def test_the_total_stays_when_nothing_else_would_be_left(full):
    assert without_full(wants(), full) == wants()


def test_a_long_search_lowers_it_and_the_league_bonus_drops_it():
    long = wants(lower_after=10, lower_by=0.2)
    assert eased(long, 10) is long and eased(long, 11).min_gold_elixir == 1_600_000
    assert eased(long, 500).min_gold_elixir == 1_000_000  # (half at most)
    assert is_worth_attacking(Loot(0, 0, 0), long.scaled(0))
    half = without_full(long, {"gold"})  # (a full storage's half is lowered as well)
    assert is_worth_attacking(Loot(0, 800_000, 0), eased(half, 11))


def test_a_near_miss_and_the_look_at_a_base_go_by_it():
    only = wants(min_gold=0, min_elixir=0)
    assert closeness(Loot(500_000, 500_000, 0), only) == 0.5
    assert closeness(Loot(2_000_000, 500_000, 1_000), wants(min_dark=5_000)) == 0.2
    rng = random.Random(1)
    assert {near_miss(rng, Loot(990_000, 990_000, 0), only, False) for _ in range(60)} == {True, None}
    assert {near_miss(rng, Loot(300_000, 300_000, 0), only, False) for _ in range(60)} == {None}


def test_the_search_says_what_it_lowers_it_to(make_game, caplog):
    from test_flow import next_presses, scout_screen

    def screens(device):
        screen = scout_screen((700_000, 100_000, 0))
        screen[300:700, 0:1600] = 60 + 50 * next_presses(device)
        return screen

    game, device = make_game(screens)
    with caplog.at_level(logging.INFO):
        got = search.search(game, wants(1_000_000, lower_after=2, lower_by=0.2), Config().regions)
    assert got == Loot(700_000, 100_000, 0) and next_presses(device) == 2
    assert "2 bases without a match: now taking gold + elixir 800,000, dark 0" in caplog.text


def test_the_bot_leaves_a_full_storage_out(make_game, monkeypatch, caplog):
    from test_flow import FULL, _dark_bot, _searches

    caplog.set_level("INFO")
    mine = {"attack__dark_run": False, "search__min_gold_elixir": 1_000}
    bot = _dark_bot(make_game, monkeypatch, **mine)
    assert _searches(bot) and bot.searched_for[-1][0].min_gold_elixir == 1_000
    bot = _dark_bot(make_game, monkeypatch, **mine, search__min_dark=70, **FULL)
    assert _searches(bot)
    asked = bot.searched_for[-1][0]
    assert (asked.min_gold_elixir, asked.min_gold, asked.min_elixir, asked.min_dark) == (0, 0, 0, 70)
    assert "gold and elixir storages are full" in caplog.text
    assert bot.config.search.min_gold_elixir == 1_000  # your settings stay


def test_a_clan_games_loot_challenge_still_gets_its_base(make_game):
    from test_clan_games import _games_bot
    from test_gameslearn import tile

    bot, _, _ = _games_bot(make_game, datetime(2026, 11, 23, 12, 0))
    bot._games_going = ("Gold Challenge", "loot")
    bot._games_memory.began(tile("Gold CHaIIeNge", "loot", text="ab loasb 200000 Gdd From a single Battle."))
    got = bot._games_wants(wants())
    assert is_worth_attacking(Loot(230_000, 0, 0), got)
    assert not is_worth_attacking(Loot(229_999, 9_000_000, 0), got)


def test_the_dark_elixir_mode_drops_it():
    own = Config()
    own.search.min_gold_elixir = 2_000_000
    modes = playmodes.starting(own)
    assert modes["Dark elixir"]["search"]["min_gold_elixir"] == 0
    assert playmodes.apply(Config(), modes["Farm"]).search.min_gold_elixir == 2_000_000
    old = modes["Farm"]
    del old["search"]["min_gold_elixir"]  # (a mode saved before the setting)
    assert playmodes.apply(own, old).search.min_gold_elixir == 0


def test_saved_and_an_old_files_total_stays_gone(tmp_path):
    path = tmp_path / "farmbot.toml"
    path.write_text("[search]\nmin_total = 500000\n")  # (a setting of the first versions)
    cfg = load_config(path)
    assert cfg.search.min_gold_elixir == 0
    cfg.search.min_gold_elixir = 2_000_000
    save_config(cfg, path)
    assert load_config(path).search.min_gold_elixir == 2_000_000


def _values(**search_settings):
    cfg = Config()
    for key, value in search_settings.items():
        setattr(cfg.search, key, value)
    values, errors = validate(form_values(cfg))
    assert not errors
    return values


def test_the_plan_names_it():
    values = _values(min_gold_elixir=2_000_000)
    assert "attacks bases with 2M gold + elixir" in plan_summary(values)
    assert "300k" not in plan_summary(values)  # (the two it takes the place of)
    assert dict(plan_facts(values))["Attacks"].replace("\u00a0", " ") == "Bases with 2M gold + elixir"
    assert "2M gold + elixir and 5k dark" in plan_summary(_values(min_gold_elixir=2_000_000, min_dark=5_000))


def test_one_no_base_meets_is_warned_of():
    assert "No base offers 20,000,000 gold + elixir (under 10M): every base will be skipped" in \
        plan_warning(_values(min_gold_elixir=20_000_000))
    assert plan_warning(_values(min_gold_elixir=20_000_000, match_any=True))
    assert not plan_warning(_values(min_gold_elixir=20_000_000, match_any=True, min_dark=5_000))
    assert not plan_warning(_values(min_gold_elixir=6_000_000))
    assert not plan_warning(_values(min_gold_elixir=2_000_000, min_gold=10_000_000))  # (not asked for)


def test_words_and_share_codes_know_it():
    from farmbot import aicommand, sharing

    assert aicommand.allowed("search.min_gold_elixir") and "search.min_gold_elixir" in aicommand.ABOUT
    mine = Config()
    mine.search.min_gold_elixir = 2_000_000
    shared = sharing.read_code(sharing.make_code(mine, "all"))
    assert sharing.applied(Config(), shared).search.min_gold_elixir == 2_000_000


# -- bases whose loot can't be read --------------------------------------------------
def _unreadable(make_game, tmp_path, monkeypatch, bases):
    from test_flow import NEXT_AT, blank_screen, draw_button, next_presses, scout_screen

    def screens(device):
        loot = bases[min(next_presses(device), len(bases) - 1)]
        if loot is not None:
            return scout_screen(loot)
        screen = blank_screen()
        draw_button(screen, "buttons/next", *NEXT_AT)
        return screen

    monkeypatch.setattr(search, "UNREAD_SCREENS", tmp_path / "unread")
    return make_game(screens)[0]


def test_a_base_whose_loot_cant_be_read_is_kept_to_look_at(make_game, tmp_path, monkeypatch):
    good = (450_000, 380_000, 2_000)
    game = _unreadable(make_game, tmp_path, monkeypatch, [good])
    search.search(game, Config().search, Config().regions)
    assert not (tmp_path / "unread").exists()  # (read: nothing kept)
    game = _unreadable(make_game, tmp_path, monkeypatch, [None, good])
    assert search.search(game, Config().search, Config().regions).gold == 450_000
    assert len(list((tmp_path / "unread").glob("*.png"))) == 1


def test_only_the_last_few_unread_bases_are_kept(make_game, tmp_path, monkeypatch):
    from farmbot.tasks.village import SCREENS_KEPT

    folder = tmp_path / "unread"
    folder.mkdir()
    for n in range(SCREENS_KEPT):
        (folder / f"20260101-0000{n:02d}.png").write_bytes(b"old")
    game = _unreadable(make_game, tmp_path, monkeypatch, [None, (450_000, 380_000, 2_000)])
    search.search(game, Config().search, Config().regions)
    kept = sorted(p.name for p in folder.glob("*.png"))
    assert len(kept) == SCREENS_KEPT and "20260101-000000.png" not in kept


# -- the window -----------------------------------------------------------------------
@pytest.fixture
def window(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from farmbot.gui import FarmbotWindow

    app = QApplication.instance() or QApplication([])
    w = FarmbotWindow(str(tmp_path / "farmbot.toml"))
    w.build_all_pages()
    yield w
    w.close()
    app.processEvents()


def test_the_window_greys_out_the_two_it_takes_the_place_of(window):
    gold, elixir, dark = (window.bindings[f"search.min_{k}"].widgets[0] for k in ("gold", "elixir", "dark"))
    total = window.bindings["search.min_gold_elixir"]
    assert total.get() == "0" and gold.isEnabled() and elixir.isEnabled()
    before = window.bindings["search.min_gold"].get()
    total.set("2.4m")
    window._changed(save=False)
    assert not gold.isEnabled() and not elixir.isEnabled() and dark.isEnabled()
    assert window.bindings["search.min_gold"].get() == before  # (kept, for when it's off again)
    assert "gold + elixir 2,400,000, dark elixir any" in window.loot_row.contentLabel.text()
    total.set("20m")
    window._changed(save=False)
    assert "No base offers 20,000,000 gold + elixir" in window.cards["search.min_gold_elixir"].contentLabel.text()
    total.set("0")
    window._changed(save=False)
    assert gold.isEnabled() and elixir.isEnabled()
    assert "together" not in window.loot_row.contentLabel.text()


def test_it_is_hidden_with_attacks_off(window):
    window._set_value("search.maintain_only", True)
    window._changed(save=False)
    assert window.cards["search.min_gold_elixir"].isHidden()


def test_the_dashboard_judges_a_seen_base_by_it(window):
    window._show_base(UNEVEN, True)
    assert "together" not in window.loot_note["elixir"].text()
    window.config.search.min_gold_elixir = 2_000_000
    window._show_base(UNEVEN, True)
    assert [window.loot_note[k].text() for k in ("gold", "elixir")] == ["✓  together 2,000,000"] * 2
    window._show_base(Loot(900_000, 900_000, 0), False)
    assert window.loot_note["gold"].text() == "✗  together 2,000,000"


def test_a_small_model_only_sets_it_when_a_total_is_asked_for():
    from farmbot import aicommand

    said = aicommand._ONLY_SAID["search.min_gold_elixir"]
    import re
    assert not re.search(said, "i want 500k gold and 500k elixir per base")
    assert re.search(said, "at least 2m gold and elixir together") and re.search(said, "2m gold + elixir")


def test_an_older_share_codes_two_amounts_arent_stood_in_for():
    from farmbot import sharing

    config = Config()
    config.search.min_gold_elixir = 2_000_000
    code = sharing.Shared("all", "", {"search": {"min_gold": 800_000, "min_elixir": 700_000}})
    assert sharing.applied(config, code).search.minimums() == {"gold": 800_000, "elixir": 700_000}
    code.settings["search"]["min_gold_elixir"] = 1_000_000
    assert sharing.applied(config, code).search.min_gold_elixir == 1_000_000


def test_a_gold_minimum_said_in_words_ends_the_one_that_stands_in_for_it():
    from farmbot import aicommand

    settings = [aicommand.Setting("search.min_gold", "Gold", "amount", 500_000),
                aicommand.Setting("search.min_elixir", "Elixir", "amount", 500_000),
                aicommand.Setting("search.min_gold_elixir", "Together", "amount", 2_000_000)]
    out = aicommand.Proposal()
    out.values["search.min_gold"] = out.changes["search.min_gold"] = 600_000
    aicommand.complete(out, settings, "only bases with at least 600k gold")
    assert out.changes["search.min_gold_elixir"] == aicommand._value(settings[2], 0)


def test_the_log_names_a_full_storage_instead_of_a_huge_minimum():
    from farmbot.tasks.search import NEVER, asked

    said = asked(SearchConfig(min_gold=360_000, min_elixir=NEVER * 9 // 10, min_dark=4500))
    assert said == "gold 360,000, elixir not looked for, dark 4,500"

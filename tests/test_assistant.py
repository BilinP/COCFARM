"""The Setup assistant (farmbot/assistant.py) and its window."""

import pytest

from farmbot import assistant, knownfixes
from farmbot.config import Config, town_hall_minimums
from farmbot.form import form_values, validate


@pytest.fixture(scope="module")
def app():
    from farmbot.gui import create_app

    return create_app()


def _with(config, *args, **kwargs):
    return assistant.changed(config, assistant.recommend(config, *args, **kwargs))


@pytest.mark.parametrize("goal", assistant.GOALS)
@pytest.mark.parametrize("busy", assistant.BUSY_MODES)
@pytest.mark.parametrize("both", (True, False))
def test_what_it_suggests_can_be_saved_and_is_then_all_there(goal, busy, both):
    """Auto switch came without the storages that make it switch: settings COCFARM refuses."""
    for town_hall in (1, 6, 7, 12, 19):
        config = Config()
        new = _with(config, town_hall, goal, both, busy)
        new.validate()
        assert validate(form_values(new))[1] == {}
        assert assistant.recommend(new, town_hall, goal, both, busy) == []
        assert assistant.busy_mode(new) == busy
        assert form_values(config) == form_values(Config())  # (the settings themselves aren't touched)


def test_amounts_of_a_goal_are_kept_and_the_town_halls_own_follow_it():
    """Without minimums_by_hand the bot put the Town Hall's amounts back at once."""
    gold = _with(Config(), 12, "gold", known_town_hall=12)
    assert gold.search.minimums_by_hand and gold.search.min_gold > 0 and gold.search.min_elixir == 0
    plain = _with(gold, 12, "balanced", known_town_hall=12)
    assert not plain.search.minimums_by_hand and plain.search.min_gold == town_hall_minimums(12)["gold"]
    assert _with(Config(), 9, "balanced", known_town_hall=12).search.minimums_by_hand  # (another level's, on purpose)


def test_no_dark_elixir_before_town_hall_7():
    early, later = _with(Config(), 6, "dark"), _with(Config(), 7, "dark")
    assert not early.attack.dark_run and early.search.min_dark == 0 and early.search.min_gold > 0
    assert later.attack.dark_run and later.search.min_dark == 2_000


def test_the_storages_picked_for_auto_switch_stay():
    config = Config()
    config.bot.stop_when_full = ["dark"]
    assert _with(config, 12).bot.stop_when_full == ["dark"]


def test_settings_that_dont_go_together():
    config = Config()
    config.search.min_gold = 100_000
    assert assistant.check_conflicts(config, 12) == []
    config.upgrade.enabled = config.upgrade.fill_then_pause = config.walls.enabled = True
    config.walls.only_when_full = config.bot.read_village = False
    said = " ".join(title for _, title, _ in assistant.check_conflicts(config, 12))
    assert "village data" in said and "Walls spend the loot" in said
    config.upgrade.enabled = config.builder.upgrade = False
    assert any("never closes" in title for _, title, _ in assistant.check_conflicts(config, 12))
    config.attack.dark_run = True
    assert any("no dark elixir" in title for _, title, _ in assistant.check_conflicts(config, 6))


def test_an_ordinary_log_has_no_problem_and_a_known_one_is_told():
    assert knownfixes.find("device: screen 1177x920, window scale 0.94") == []
    assert knownfixes.find("StuckError: couldn't get back to a village (saw: unknown)")
    assert knownfixes.find("Storage full in both villages: stopping") and not knownfixes.find(
        "Storage full (gold): not attacking; donating, collecting and upgrades go on")


def test_its_window_shows_what_changes_and_apply_keeps_it(app, tmp_path, monkeypatch):
    from farmbot import gui, snapshots
    from farmbot.config import load_config

    window = gui.FarmbotWindow(str(tmp_path / "farmbot.toml"))
    try:
        window.resize(1100, 760)
        seen = []

        def press_apply(dialog):
            dialog.goal_box.setCurrentIndex(list(assistant.GOALS).index("gold"))
            dialog.busy_box.setCurrentIndex(list(assistant.BUSY_MODES).index("fill"))
            seen.append(dialog.preview_label.text())
            dialog.log_input.setPlainText("adb timed out: shell")
            assert "stopped answering" in dialog.log_result.text()
            return True

        monkeypatch.setattr(gui.SetupAssistantDialog, "exec", press_apply)
        window._open_assistant()
        window._flush_save()
        assert "search.min" not in seen[0] and "→" in seen[0]  # (the settings by their names in the window)
        kept = load_config(tmp_path / "farmbot.toml")
        assert kept.upgrade.fill_then_pause and kept.search.min_elixir == 0 and kept.search.minimums_by_hand
        window._load()  # (the window opened again: the bot's own fitting leaves them)
        assert window.config.search.min_elixir == 0
        assert snapshots.load(snapshots.path_for(window.config_path), "")  # History can undo it
    finally:
        window.close()

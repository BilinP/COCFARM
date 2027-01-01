"""Tests for the rule-based (no AI) Setup Assistant."""

from farmbot import assistant
from farmbot.config import Config


def test_recommend_fill_then_pause_and_restore():
    cfg = Config()
    cfg.bot.keep_on_when_full = True
    cfg.bot.read_village = False

    changes = assistant.recommend(cfg, town_hall=12, goal="balanced", include_builder=True, close_when_busy="fill")
    paths = {p for p, _, _, _ in changes}
    assert "upgrade.fill_then_pause" in paths
    assert "bot.read_village" in paths
    assert "bot.keep_on_when_full" in paths

    before_keep = cfg.bot.keep_on_when_full
    snap = assistant.apply_changes(cfg, changes)
    assert cfg.upgrade.fill_then_pause is True
    assert cfg.bot.read_village is True
    assert cfg.bot.keep_on_when_full is False

    assistant.restore_snapshot(cfg, snap)
    assert cfg.bot.keep_on_when_full is before_keep
    assert cfg.upgrade.fill_then_pause is False


def test_check_conflicts_flags_keep_on_and_missing_read_village():
    cfg = Config()
    cfg.upgrade.fill_then_pause = True
    cfg.bot.read_village = False
    cfg.bot.keep_on_when_full = True
    titles = {t for _, t, _ in assistant.check_conflicts(cfg)}
    assert "Busy-builder rest needs village data" in titles
    assert "keep_on_when_full prevents closing" in titles


def test_diagnose_log_matches_common_errors():
    sample = (
        "The emulator's Android is in German (de-DE)\n"
        "StuckError: couldn't get back to a village\n"
        "AttributeError: 'FarmbotWindow' object has no attribute '_by_keys'\n"
    )
    issues = {issue for issue, _ in assistant.diagnose_log(sample)}
    assert "Emulator Android language is German" in issues
    assert "Bot got stuck on an unrecognized screen" in issues
    assert "FarmbotWindow focus state initialization error" in issues

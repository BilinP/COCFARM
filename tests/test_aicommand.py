"""Settings changed by a sentence (farmbot/aicommand.py): the model faked."""

import json

import pytest

from farmbot import ai, aicommand
from farmbot.aicommand import Setting

SETTINGS = [
    Setting("search.min_gold", "At least this much gold", "amount", "300,000"),
    Setting("search.max_searches", "Searches at most", "int", "50", 1, 1000),
    Setting("attack.placement", "Troops go", "text", "spread",
            choices={"spread": "Spread", "loot": "Toward the loot", "layout": "By the base"}),
    Setting("schedule.breaks", "Take breaks", "bool", False),
    Setting("schedule.break_play_min", "Every", "int", "30", 1, 1440, help="Minutes of play",
            needs="schedule.breaks"),
    Setting("schedule.break_every_min", "Every", "int", "15", 1, 500, help="Attacks"),
    Setting("schedule.active_hours", "Hours", "hours", [9, 10]),
    Setting("notify.discord_webhook", "Discord webhook", "text", "https://example.invalid/x"),
]


def _answer(changes, note="ok"):
    return json.dumps({"changes": [{"setting": k, "value": v} for k, v in changes], "note": note})


def test_changes_checked_and_shown_as_the_window_shows_them():
    got = aicommand.read_answer(_answer([("search.min_gold", 600000), ("attack.placement", "loot"),
                                         ("schedule.breaks", "true"), ("schedule.active_hours", [18, 19])]),
                                SETTINGS)
    assert got.changes == {"search.min_gold": "600,000", "attack.placement": "loot", "schedule.breaks": True,
                           "schedule.active_hours": [18, 19]}
    assert not got.refused and got.note == "ok"


def test_what_cant_be_set_is_refused():
    got = aicommand.read_answer(_answer([("search.max_searches", 5000), ("attack.placement", "center"),
                                         ("notify.discord_webhook", "https://elsewhere.invalid"),
                                         ("bot.no_such_thing", 1), ("schedule.breaks", "maybe")]), SETTINGS)
    assert got.changes == {}
    assert len(got.refused) == 5
    assert any("1 to 1000" in r for r in got.refused) and any("choices" in r for r in got.refused)
    assert any(r.startswith("notify.discord_webhook") for r in got.refused)  # (personal: never)


def test_unchanged_values_arent_proposed():
    got = aicommand.read_answer(_answer([("search.min_gold", "300k"), ("search.max_searches", 50)]), SETTINGS)
    assert got.changes == {}


def test_a_dict_of_changes_and_words_around_the_json_are_taken():
    text = 'Sure! {"changes": {"search.min_gold": "1.2m"}, "note": "done"} Hope that helps.'
    assert aicommand.read_answer(text, SETTINGS).changes == {"search.min_gold": "1,200,000"}


def test_an_answer_not_json_is_told():
    with pytest.raises(ai.AIError):
        aicommand.read_answer("I would set the gold higher.", SETTINGS)


def test_the_prompt_leaves_out_personal_settings_and_explains_shared_titles():
    text = aicommand.prompt(SETTINGS)
    assert "discord" not in text.lower() and "example.invalid" not in text
    assert "Break after this many minutes of play (lowest)" in text and "Break after this many attacks" in text 
    assert "Where troops go (text, choices: spread=Spread; loot=Toward the loot" in text
    assert "Attack only bases with at least this much gold (amount)" in text  # (said more plainly than its title)
    assert aicommand.label(SETTINGS[4], SETTINGS) == "Every (lowest) - Minutes of play"


def test_ask_goes_through_the_model(monkeypatch):
    seen = {}

    def chat(base, model, messages, timeout, json_answer=False, context=0, temperature=0.1):
        seen.update(model=model, messages=messages, json_answer=json_answer)
        return _answer([("attack.placement", "layout")])

    monkeypatch.setattr(ai, "chat", chat)
    got = aicommand.ask("http://localhost:11434", "qwen3", "troops by the base", SETTINGS)
    assert got.changes == {"attack.placement": "layout"}
    asked = seen["messages"][-1]["content"]
    assert asked.endswith("The player says: troops by the base") and "Where troops go" in asked
    offered = seen["json_answer"]["properties"]["changes"]["items"]["properties"]["setting"]["enum"]
    assert "attack.placement" in offered and "notify.discord_webhook" not in offered


def test_a_question_changes_nothing_and_asks_no_model(monkeypatch):
    monkeypatch.setattr(ai, "chat", lambda *a, **k: pytest.fail("asked"))
    got = aicommand.ask("", "qwen3", "Why did my last attack fail?", SETTINGS)
    assert not got.changes and "question" in got.note


def test_a_number_nobody_said_is_refused():
    read = lambda said, path, value: aicommand.read_answer(_answer([(path, value)]), SETTINGS, said).changes  # noqa: E731
    assert read("at least 600k gold", "search.min_gold", 600000) == {"search.min_gold": "600,000"}
    assert read("at least 600k gold", "search.min_gold", 60000) == {}
    assert read("mindestens 600k für Gold", "search.min_gold", 50000)  # (not English: numbers may be spelled out)
    for said, value in (("1.2m gold", 1200000), ("1,200,000 gold", 1200000), ("1.200.000 gold", 1200000),
                        ("2 million gold", 2000000), ("no gold minimum", 0)):
        assert float(value) in aicommand.numbers(said), said
    assert {30.0, 120.0} <= aicommand.numbers("half an hour after 2 hours") and 15.0 in aicommand.numbers("fifteen")


def test_a_range_gets_both_ends_and_a_setting_its_switch():
    breaks = [Setting("schedule.breaks", "Take breaks", "bool", False),
              Setting("schedule.break_play_min", "Every", "int", "30", 1, 1440, needs="schedule.breaks"),
              Setting("schedule.break_play_max", "Every", "int", "60", 1, 1440)]
    got = aicommand.read_answer(_answer([("schedule.break_play_min", 45)]), breaks, "break every 45 minutes")
    assert got.changes == {"schedule.break_play_min": "45", "schedule.break_play_max": "45", "schedule.breaks": True}
    both = aicommand.read_answer(_answer([("schedule.break_play_min", 45), ("schedule.break_play_max", 60)]), breaks,
                                 "break every 45 to 60 minutes")
    assert both.changes == {"schedule.break_play_min": "45", "schedule.breaks": True}  # (60 it is already)


def test_attack_bases_is_told_and_set_the_way_the_window_shows_it():
    """The window's "Attack bases" is search.maintain_only the other way round: the model was told it was off."""
    s = Setting("search.maintain_only", "Attack bases", "bool", False, backwards=True)
    assert "now true" in aicommand.line(s)
    got = aicommand.read_answer(_answer([("search.maintain_only", False)]), [s])
    assert got.changes == {"search.maintain_only": True} and s.told(True) is False
    assert aicommand.read_answer(_answer([("search.maintain_only", True)]), [s]).changes == {}


def test_the_short_list_holds_what_the_sentence_is_about():
    few = aicommand.shortlist("take a break every hour", SETTINGS)
    assert {"schedule.breaks", "schedule.break_play_min"} <= {s.path for s in few}
    assert "attack.placement" not in {s.path for s in few}
    everything = [s for s in SETTINGS if aicommand.allowed(s.path)]
    assert aicommand.shortlist("金币至少六十万", SETTINGS) == everything  # (words it can't match: all of them)


def test_first_sentence():
    assert aicommand.first_sentence("Bases offering less are skipped. More text.") == "Bases offering less are skipped"
    assert len(aicommand.first_sentence("word " * 60)) <= aicommand.HELP_LENGTH


def test_personal_device_and_network_settings_are_never_offered():
    for path in ("notify.discord_webhook", "device.serial", "ai.model", "web.lan", "web.port", "web.enabled"):
        assert not aicommand.allowed(path), path
    assert aicommand.allowed("search.min_gold")

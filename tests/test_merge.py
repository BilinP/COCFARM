"""Profiles made for one account by mistake, put together again: only those with
the very same player tag, everything kept first, and undone whole."""
from __future__ import annotations

import json
import os
from datetime import datetime

import pytest

from farmbot import accounts, history, merge, townhall
from farmbot.config import Config
from farmbot.tasks.search import Loot
from test_accounts import village

AVA, MAX = "#2PP", "#9QJ8"


def exported(tag: str) -> str:
    return json.dumps({"tag": tag, "timestamp": 1_793_915_980, "buildings": [{"data": townhall.TOWN_HALL, "lvl": 12}]})


def make(profiles, name: str, tag: str, at: int, attacks: int = 1) -> None:
    config = Config()
    config.bot.max_attacks = attacks
    profiles.create(name, config, accounts.name_mask(village(name)))
    if tag:
        townhall.save(profiles.village_path(name), exported(tag), "2026-12-20")
    os.utime(profiles.path(name), (at, at))


@pytest.fixture
def profiles(tmp_path):
    found = accounts.Profiles(tmp_path / "profiles")
    make(found, "Ava", AVA, 100, attacks=11)
    make(found, "Ava 2", AVA, 300, attacks=22)
    make(found, "AvavKit", AVA, 200, attacks=33)
    make(found, "Max", MAX, 400)
    make(found, "Kit", "", 500)  # (its tag isn't known)
    return found


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "attacks.csv"
    for minute, name in enumerate(("Ava", "Max", "Ava 2", "AvavKit", "Ava", "")):
        history.append(path, history.AttackRecord(datetime(2026, 12, 20, 10, minute), Loot(1, 2, 3), None, account=name))
    return path


def everything(folder) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def names_in(path) -> list[str]:
    return [row.account for row in history.read_all(path)]


def test_only_profiles_with_the_very_same_tag_are_offered_the_last_used_first(profiles):
    assert merge.groups(profiles) == [["Ava 2", "AvavKit", "Ava"]]
    profiles.player_tags.link("#LUV0", "Ava")  # (its village data was saved while Ava was taken for it: the tag kept wins)
    assert merge.groups(profiles) == [["Ava 2", "AvavKit"]]
    profiles.player_tags.link("~2PPLLL", "AvavKit")  # (only read off the screen, and not alike)
    assert merge.groups(profiles) == []


def test_two_supercell_ids_are_never_offered(profiles):
    profiles.supercell_ids.link("firstid", "Ava 2")
    profiles.supercell_ids.link("anotherid", "Ava")
    assert merge.groups(profiles) == [["Ava 2", "AvavKit"]]


def test_merging_keeps_one_with_its_settings_and_everyones_history(profiles, log):
    profiles.supercell_ids.link("avaid", "Ava")
    profiles.army_path("Ava").write_text("{}")
    folder = merge.merge(profiles, "Ava 2", ["Ava", "AvavKit"], [log])
    assert profiles.names() == ["Ava 2", "Kit", "Max"]
    assert profiles.load("Ava 2", Config()).bot.max_attacks == 22
    assert names_in(log) == ["Ava 2", "Max", "Ava 2", "Ava 2", "Ava 2", ""]
    assert profiles.supercell_ids.get("avaid") == "Ava 2" and profiles.player_tags.kept("Ava 2") == AVA
    assert profiles.army_path("Ava 2").is_file()  # (what only the others had)
    assert profiles.look(accounts.name_mask(village("AvavKit")), "Ava 2")[0] == "same"  # (known by their looks too)
    assert merge.groups(profiles) == [] and folder.is_dir()


def test_undone_it_is_as_before_and_not_offered_again(profiles, log):
    profiles.supercell_ids.link("avaid", "Ava")
    profiles.searches_path("Ava 2").write_text('{"n": 1}\n')
    profiles.searches_path("Ava").write_text('{"n": 2}\n')
    before, attacks = everything(profiles.folder), names_in(log)
    merge.merge(profiles, "Ava 2", ["Ava", "AvavKit"], [log])
    assert profiles.searches_path("Ava 2").read_text().splitlines() == ['{"n": 2}', '{"n": 1}']
    history.append(log, history.AttackRecord(datetime(2026, 12, 21), Loot(1, 2, 3), None, account="Ava 2"))
    assert merge.undo(profiles, merge.last(profiles, "Ava 2")) == ["Ava", "AvavKit"]
    assert names_in(log) == [*attacks, "Ava 2"]  # (an attack since stays where it was made)
    after = everything(profiles.folder)
    changed = {name for name in {*before, *after} if before.get(name) != after.get(name)}
    # Told to be other accounts: the village data that said otherwise goes, and the tag stays with the one kept.
    assert changed == {"Ava.village.json", "AvavKit.village.json", accounts.PLAYER_TAGS}
    assert merge.groups(profiles) == [] and merge.last(profiles, "Ava 2") is None


def test_undo_follows_a_rename_and_never_writes_over_a_profile(profiles, log):
    merge.merge(profiles, "Ava 2", ["Ava"], [log])
    profiles.rename("Ava 2", "Main")
    make(profiles, "Ava", "", 600)
    with pytest.raises(ValueError):
        merge.undo(profiles, merge.last(profiles, "Main"))
    assert merge.last(profiles, "Main") is not None
    profiles.rename("Ava", "New")
    assert merge.undo(profiles, merge.last(profiles, "Main")) == ["Ava"]
    assert profiles.load("Ava", Config()).bot.max_attacks == 11


@pytest.mark.parametrize("breaks", ["history", "delete"])
def test_a_merge_that_fails_midway_changes_nothing(profiles, log, monkeypatch, breaks):
    before, attacks = everything(profiles.folder), log.read_bytes()
    if breaks == "history":  # (open in a spreadsheet)
        second = log.with_name("two.csv")
        second.write_bytes(attacks)
        real = os.replace
        monkeypatch.setattr(history.os, "replace", lambda a, b: real(a, b) if "two.csv" not in str(b) else (_ for _ in ()).throw(PermissionError("open")))
        logs = [log, second]
    else:
        real_delete = accounts.Profiles.delete
        monkeypatch.setattr(accounts.Profiles, "delete", lambda self, name: real_delete(self, name) if name == "Ava"
                            else (_ for _ in ()).throw(PermissionError("in use")))
        logs = [log]
    with pytest.raises(OSError):
        merge.merge(profiles, "Ava 2", ["Ava", "AvavKit"], logs)
    assert everything(profiles.folder) == before and names_in(log) == names_in(log.with_name("attacks.csv"))
    assert log.read_bytes() == attacks


def test_a_merge_of_profiles_that_arent_one_account_is_refused(profiles, log):
    before = everything(profiles.folder)
    with pytest.raises(ValueError):
        merge.merge(profiles, "Ava 2", ["Ava", "Max"], [log])
    assert everything(profiles.folder) == before


def test_a_history_from_before_accounts_were_kept_is_left_alone(profiles, tmp_path):
    old = tmp_path / "old.csv"
    old.write_text("time,target_gold\n2026-01-01T10:00:00,5\n")
    odd = tmp_path / "odd.csv"
    odd.write_text("time,account\nt1,Ava,a note\nt2\nt3,Max\n")
    merge.merge(profiles, "Ava 2", ["Ava"], [old, odd, tmp_path / "none.csv"])
    assert odd.read_text().splitlines() == ["time,account", "t1,Ava 2,a note", "t2", "t3,Max"]  # (nothing else of it lost)
    assert old.read_text() == "time,target_gold\n2026-01-01T10:00:00,5\n" and not (tmp_path / "none.csv").exists()

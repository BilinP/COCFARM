"""What COCFARM opens on: the farm that ran last, and never BlueStacks just because nothing is saved."""

from __future__ import annotations

import json
import os

import pytest

from farmbot import instances
from farmbot.config import DeviceConfig, ensure_config, load_config

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
pytest.importorskip("qfluentwidgets")


@pytest.fixture(scope="module")
def app():
    from farmbot.gui import create_app

    return create_app()


@pytest.fixture(autouse=True)
def _here(tmp_path, monkeypatch):
    from farmbot import onboarding

    monkeypatch.setattr(instances, "ROOT", tmp_path)
    monkeypatch.setattr(instances, "emulators", lambda: [])
    monkeypatch.setattr(instances, "choices", lambda cfg=None: [])
    monkeypatch.setattr(onboarding, "installed_elsewhere", lambda folder: False)


@pytest.fixture
def window(app, tmp_path):
    """Farm 1's window, made on what the test wrote before calling it."""
    from farmbot.gui import FarmbotWindow

    made = []

    def make():
        made.append(FarmbotWindow(str(tmp_path / "farmbot.toml")))
        return made[-1]

    yield make
    for w in made:
        w.close()


def two_farms(tmp_path):
    ensure_config(tmp_path / "farmbot.toml")
    return instances.add(DeviceConfig(mode="mumu", mumu_index=1))


# ---- which farm
def test_the_farm_that_ran_last_is_remembered(tmp_path):
    assert two_farms(tmp_path) == 2
    instances.save_last_run(2)
    assert instances.last_run() == 2
    instances.save_last_run(1)
    assert instances.last_run() == 1


def test_with_none_remembered_its_the_farm_start_plays(tmp_path):
    two_farms(tmp_path)
    assert instances.last_run() == 1  # both are picked
    instances.pick(1, False)
    assert instances.last_run() == 2


def test_a_farm_removed_since_isnt_opened(tmp_path):
    two_farms(tmp_path)
    instances.save_last_run(2)
    instances.remove(2)
    assert instances.last_run() == 1


@pytest.mark.parametrize("text", ["", "[2]", "true", "99", '"2"'])
def test_an_unreadable_note_opens_farm_1(tmp_path, text):
    two_farms(tmp_path)
    (tmp_path / "instances" / instances.LAST).write_text(text)
    assert instances.last_run() == 1


def test_one_farm_writes_no_note(tmp_path):
    ensure_config(tmp_path / "farmbot.toml")
    instances.save_last_run(1)
    assert not (tmp_path / "instances").exists()


def test_cocfarm_opens_on_the_farm_that_ran_last(tmp_path, window):
    two_farms(tmp_path)
    instances.save_last_run(2)
    hub = window()
    shown = hub.opens_on()
    assert shown.farm == 2 and shown.config.device.mode == "mumu" and hub.main_view == 2


def test_a_new_install_opens_on_its_setup(tmp_path, window):
    two_farms(tmp_path)
    instances.save_last_run(2)
    (tmp_path / "onboarding.json").write_text(json.dumps({"done": False}))
    hub = window()
    assert hub.opens_on() is hub


def test_a_farm_whose_window_cant_be_made_leaves_farm_1(tmp_path, window, monkeypatch):
    two_farms(tmp_path)
    instances.save_last_run(2)
    hub = window()
    monkeypatch.setattr(hub, "farm_window", lambda n, create=True: (_ for _ in ()).throw(ValueError("broken settings")))
    assert hub.opens_on() is hub and hub.main_view == 1


def test_starting_a_farm_notes_it_and_others_started_beside_it_dont(tmp_path, window, monkeypatch):
    import threading

    two_farms(tmp_path)
    hub = window()
    farm2 = hub.farm_window(2)
    let_go = threading.Event()
    for w in (hub, farm2):
        w.config.search.maintain_only = True
        monkeypatch.setattr(w, "_run_bot", lambda stop: let_go.wait(20))
        monkeypatch.setattr(w, "_autosave", lambda: True)
    try:
        farm2.start(show=False)
        assert instances.last_run() == 2
        hub.start(show=False)
        assert instances.last_run() == 2
    finally:
        let_go.set()


# ---- which emulator
def test_a_farm_never_used_takes_an_emulator_thats_installed(tmp_path, window, monkeypatch):
    monkeypatch.setattr(instances, "installed_modes", lambda: ["mumu", "bluestacks"])
    assert window().config.device.mode == "mumu"
    assert load_config(tmp_path / "farmbot.toml").device.mode == "mumu"


@pytest.mark.parametrize("sign", ["attacks", "account", "instance", "tour", "mode"])
def test_a_farm_used_on_bluestacks_stays_on_it(tmp_path, window, monkeypatch, sign):
    """Its file may not name BlueStacks: it was the starting setting."""
    monkeypatch.setattr(instances, "installed_modes", lambda: ["mumu", "bluestacks"])
    path = tmp_path / "farmbot.toml"
    ensure_config(path)
    text = path.read_text(encoding="utf-8")
    if sign == "attacks":
        (tmp_path / "attacks.csv").write_text("")
    elif sign == "account":
        path.write_text(text + '\n[profiles]\nactive = "Ava"\n', encoding="utf-8")
    elif sign == "tour":
        (tmp_path / "onboarding.json").write_text(json.dumps({"done": True}))
    else:
        line = 'mode = "bluestacks"' if sign == "mode" else 'bluestacks_instance = "Second"'
        path.write_text(text.replace("[device]", "[device]\n" + line, 1), encoding="utf-8")
    assert window().config.device.mode == "bluestacks"


def test_an_unused_farm_doesnt_take_another_farms_instance(tmp_path, window, monkeypatch):
    ensure_config(tmp_path / "farmbot.toml")
    instances.add(DeviceConfig(mode="mumu", mumu_index=0))
    monkeypatch.setattr(instances, "installed_modes", lambda: ["mumu", "ldplayer"])
    assert window().config.device.mode == "ldplayer"

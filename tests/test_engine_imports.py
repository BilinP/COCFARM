"""The engine (the farming loop, the tasks and what they detect) imports
nothing Windows-only and nothing of the window: the Android app ships it as
it is (its android/check_imports.py checks the same, on the phone's side).

Each engine module is imported first of all COCFARM's, in a Python where Qt,
Windows' own modules and COCFARM's Windows-only modules can't be imported.
(One such Python per test worker: between two modules it forgets all of
COCFARM, but not numpy and OpenCV, which took a second each time.)
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Not there on a phone: Qt, Windows' registry and sound, pywin32.
BLOCKED_THIRD_PARTY = ("PySide6", "shiboken6", "qfluentwidgets", "qframelesswindow", "winreg", "winsound",
                       "win32api", "win32con", "win32gui", "pywintypes")
# COCFARM's window and its Windows-only parts (the Android app leaves them out: bot-excludes.txt).
BLOCKED_OWN = ("gui", "gui_wake", "splash", "tour", "icons", "glyphs", "window", "bluestacks", "ldplayer", "mumu",
               "ports", "open_now", "installed", "whatsnew", "cli", "guiparts")

ENGINE = ["bot", "game", "screens", "vision", "text", "geometry", "redline", "deployzone", "lootspots", "armybar",
          "roles", "darkelixir", "result", "starbonus", "bubbles", "basescore", "buildings", "plan", "config",
          "human", "timings", "friendly", "commander", "history", "accounts", "redact", "notify", "instances",
          "catalog", "townhall", "tuner", "searchlog",
          # the platform layer's interface, the clipboard and ADB: importable without Windows' modules
          "platform", "platform.base", "platform.win_clipboard", "device", "touch", "adb_server",
          # Bot's parts (farmbot/botparts)
          *[f"botparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "botparts").glob("*.py")) if p.stem != "__init__"],
          # the battle's parts (farmbot/attackparts)
          *[f"attackparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "attackparts").glob("*.py")) if p.stem != "__init__"],
          # the builder base round's parts (farmbot/builderparts)
          *[f"builderparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "builderparts").glob("*.py")) if p.stem != "__init__"],
          # the village chores' parts (farmbot/villageparts)
          *[f"villageparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "villageparts").glob("*.py")) if p.stem != "__init__"],
          # the Clan Games' parts (farmbot/clangamesparts)
          *[f"clangamesparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "clangamesparts").glob("*.py")) if p.stem != "__init__"],
          # the settings' parts (farmbot/configparts)
          *[f"configparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "configparts").glob("*.py")) if p.stem != "__init__"],
          # the Build list's parts (farmbot/buildlistparts)
          *[f"buildlistparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "buildlistparts").glob("*.py")) if p.stem != "__init__"],
          # the upgrades' parts (farmbot/upgradeparts)
          *[f"upgradeparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "upgradeparts").glob("*.py")) if p.stem != "__init__"],
          # Learn from my battles' parts (farmbot/tunerparts)
          *[f"tunerparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "tunerparts").glob("*.py")) if p.stem != "__init__"],
          # the game's screen parts (farmbot/gameparts)
          *[f"gameparts.{p.stem}" for p in sorted((ROOT / "farmbot" / "gameparts").glob("*.py")) if p.stem != "__init__"],
          *[f"tasks.{p.stem}" for p in sorted((ROOT / "farmbot" / "tasks").glob("*.py")) if p.stem != "__init__"]]

PROBE = r"""
import importlib, importlib.abc, json, sys, traceback
blocked = set(sys.argv[1].split(",")) | {"farmbot." + m for m in sys.argv[2].split(",")}
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name in blocked or name.split(".")[0] in blocked:
            raise ImportError(f"{name} is Windows- or window-only")
        return None
sys.meta_path.insert(0, Block())
import cv2, numpy
for name in blocked & set(sys.modules):  # (Python itself loads winreg)
    del sys.modules[name]
# What's in memory before anything of COCFARM is.
own = set(sys.modules)
for line in sys.stdin:
    for name in [n for n in sys.modules if n.split(".")[0] == "farmbot"]:
        del sys.modules[name]
    try:
        importlib.import_module("farmbot." + line.strip())
        problem = ""
    except BaseException:
        problem = traceback.format_exc()
    # (a library that tried for a blocked one and went on without it is tried afresh for the next module)
    for name in [n for n in sys.modules if n not in own]:
        del sys.modules[name]
    print(json.dumps(problem), flush=True)
"""


@pytest.fixture(scope="module")
def probe():
    """Says what went wrong importing a module of farmbot ("" for nothing)."""
    python = subprocess.Popen([sys.executable, "-c", PROBE, ",".join(BLOCKED_THIRD_PARTY), ",".join(BLOCKED_OWN)],
                              cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(module: str) -> str:
        python.stdin.write(module + "\n")
        python.stdin.flush()
        return json.loads(python.stdout.readline())

    yield ask
    python.stdin.close()
    python.wait(30)


@pytest.mark.parametrize("module", ENGINE)
def test_engine_module_imports_without_windows_or_the_window(probe, module):
    problem = probe(module)
    assert not problem, problem[-2000:]


def test_the_probe_tells_what_cant_be_imported(probe):
    assert "farmbot.gui is Windows- or window-only" in probe("gui")
    assert "Windows- or window-only" in probe("mumu")
    assert probe("geometry") == ""

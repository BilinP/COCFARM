"""What COCFARM's window costs: how long it takes to open, and what it uses while it's left open.

    python tools/app_bench.py --save before.json
    python tools/app_bench.py --base ../other-copy         # both, turn about

Each go is a new process: the real window, drawn off screen, in a folder of its own that's thrown away after. No
emulator is looked for, no farm can start, nothing is sent, and your settings aren't read.

  splash   s from the process's start until the loading card is up
  window   s from the process's start until the window is drawn and the card has gone
  made     s until every page is made ahead (as it is while nobody uses the window)
  idle     processor time used in each second of the window left open, every page made (ms)
  MB       working set (what it holds in RAM), and private (what is its own, in RAM or not)
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class _Memory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD),
                *((n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile",
                                                 "private"))]


def memory() -> dict[str, float]:
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    m = _Memory()
    m.cb = ctypes.sizeof(m)
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(m), m.cb)
    return {"ws": m.ws / 2**20, "peak": m.peak_ws / 2**20, "private": m.private / 2**20}


def measure(folder: Path, code: Path, began: float, idle: float) -> None:
    sys.path.insert(0, str(code))
    os.chdir(folder)
    out: dict[str, float] = {}

    from farmbot import splash

    splash.show()
    out["splash"] = time.time() - began
    from farmbot import claims, instances, onboarding, open_now
    from farmbot.config import Config, save_config

    instances.emulators = lambda: []
    instances.choices = lambda cfg=None: []
    open_now.open_choices = lambda: []
    onboarding.start_if_new = lambda path: False
    claims.FOLDER = folder / "claims"
    config = Config()
    config.bot.check_updates = False
    save_config(config, folder / "farmbot.toml")
    from PySide6.QtCore import QEventLoop, QTimer

    from farmbot import gui

    assert Path(gui.__file__).resolve().is_relative_to(code), f"measuring {gui.__file__}, not {code}"
    window_class = gui.FarmbotWindow
    window_class.scan_emulators = lambda self, *a, **k: None
    window_class.start = lambda self, *a, **k: None
    window_class._whats_new = window_class._after_update = lambda self, *a, **k: None
    app = gui.create_app()

    def wait(ms: int) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    window = window_class(str(folder / "farmbot.toml"))
    splash.finish(window)
    while splash.leaving() or not window.isVisible():
        wait(2)
    window.repaint()
    app.processEvents()
    out["window"] = time.time() - began
    for k, v in memory().items():
        out[f"{k} opened"] = v
    until = time.time() + 60
    while (window._making or window._idle_build() is not None) and time.time() < until:
        wait(100)
    out["made"] = time.time() - began
    wait(1500)
    used, at = time.process_time(), time.perf_counter()
    wait(int(idle * 1000))
    out["idle"] = (time.process_time() - used) * 1000 / (time.perf_counter() - at)
    for k, v in memory().items():
        out[f"{k} all made"] = v
    (folder / "result.json").write_text(json.dumps(out), encoding="utf-8")
    kernel = ctypes.WinDLL("kernel32")  # (ended here, at once: Qt's off-screen windows can fail while closing down)
    kernel.TerminateProcess(ctypes.c_void_p(-1), 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--code", type=Path, default=ROOT)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--idle", type=float, default=8.0, help="s the window is left open")
    parser.add_argument("--save", type=Path)
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--began", type=float, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one:
        measure(args.one, args.code, args.began, args.idle)
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QPA_FONTDIR": "C:/Windows/Fonts", "PYTHONUTF8": "1"}
    env.pop("PYTHONDONTWRITEBYTECODE", None)  # (compiled files are kept, as in the app)
    copies = {"base": args.base, "now": args.code} if args.base else {"now": args.code}
    runs: dict[str, list[dict]] = {c: [] for c in copies}
    for turn in range(-1, args.runs):  # (the first goes only fill the caches)
        for label, code in copies.items():
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                subprocess.run([sys.executable, str(Path(__file__).resolve()), "--one", folder, "--code",
                                str(code.resolve()), "--idle", str(args.idle if turn >= 0 else 0),
                                "--began", str(time.time())],
                               env=env, cwd=folder, check=True, timeout=300, stdout=subprocess.DEVNULL)
                if turn >= 0:
                    runs[label].append(json.loads((Path(folder) / "result.json").read_text(encoding="utf-8")))
    rows = {c: {k: statistics.median(r[k] for r in rs) for k in rs[0]} for c, rs in runs.items()}
    print(f"{'':22}" + "".join(f"{c:>12}" for c in copies))
    for k in rows["now"]:
        print(f"{k:22}" + "".join(f"{rows[c][k]:12.2f}" for c in copies)
              + (f"{rows['base'][k] / max(rows['now'][k], 1e-9):9.2f}x" if args.base else ""))
    if args.save:
        args.save.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

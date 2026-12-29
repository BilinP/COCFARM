"""Whether two copies of COCFARM see the same things on saved screenshots.

    python tools/detection_compare.py --base ../other-copy              # tests/fixtures and a spread of saved frames
    python tools/detection_compare.py --base ../other-copy --every 1    # every saved frame (long)
    python tools/detection_compare.py --base ../other-copy --quick 60   # only that many, spread over them all

Every detector of tests/detection_baseline.py answers for every frame, and every picture is looked for at two
thresholds, at the pictures' own size and as on an emulator that draws the game's windows smaller (window size 0.95,
where the size search runs; one frame in four). Nothing is remembered from frame to frame, so the order doesn't matter. The base copy's
answers are kept in .perf/, frame by frame, and used again (a run that's stopped goes on where it was). Any difference is listed; scores may differ by 0.0005 (rounding).

The frames are the player's own (never published): only their file names are printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
SAVED = ("screens", "recordings", "logs/dark", "logs/experiments")
KEPT = ROOT / ".perf"
CLOSE = 0.0005
KINDS = (".png", ".webp", ".jpg", ".jpeg")


def frames(saved: Path, every: int) -> list[str]:
    fixtures = [p for p in FIXTURES.rglob("*") if p.suffix.lower() in KINDS]
    others = [p for d in SAVED for p in sorted((saved / d).rglob("*")) if p.suffix.lower() in KINDS]
    return [str(p) for p in sorted(fixtures) + others[::every]]


def look(name: str) -> dict:
    import cv2

    cv2.setNumThreads(1)
    import detection_baseline as d

    from farmbot import buildings, imagefile

    image = imagefile.read(name)
    if image is None or min(image.shape[:2]) < 400:
        return {}
    vision = d._vision()

    def afresh(window: float) -> None:
        vision.window_scale = window
        for kept in ("scales", "_rest", "_nearly"):
            getattr(vision, kept).clear()

    afresh(1.0)
    out = d.detect(name)
    afresh(1.0)
    out["at 0.7"] = {t: d.plain(vision.find_all(image, t, 0.7)) for t in d.template_names()}
    if hashlib.sha256(Path(name).name.encode()).digest()[0] % 4 == 0:  # (a minute of computing: one frame in four)
        afresh(0.95)
        out["smaller windows"] = {t: d.plain(vision.find_all(image, t)) for t in d.template_names()}
    afresh(1.0)
    bars = {"air_defense": buildings.AIR_DEFENSE_LIKENESS, "air_sweeper": buildings.AIR_SWEEPER_LIKENESS,
            "wizard_tower": buildings.WIZARD_TOWER_LIKENESS}
    for folder in sorted(p for p in (d.TEMPLATES / "buildings").iterdir() if p.is_dir()):
        found = buildings.find(vision, image, f"buildings/{folder.name}", bars.get(folder.name, buildings.LIKENESS))
        out[f"building {folder.name}"] = d.plain(found)
    return json.loads(json.dumps(out))


def answers(code: Path, names: list[str], workers: int, file: Path) -> None:
    """This process's copy of COCFARM on every frame not in ``file`` yet, added to it a line a frame."""
    have = kept(file)
    todo = [n for n in names if n not in have]
    began = time.perf_counter()
    with ProcessPoolExecutor(workers, initializer=_from, initargs=(str(code),)) as pool, \
            file.open("a", encoding="utf-8") as out:
        for n, (name, seen) in enumerate(pool.map(_named, todo), 1):
            out.write(json.dumps([name, seen]) + "\n")
            out.flush()
            if n % 25 == 0 or n == len(todo):
                print(f"{file.stem}: {n} of {len(todo)} frames, {time.perf_counter() - began:.0f} s", flush=True)


def kept(file: Path) -> dict:
    if not file.exists():
        return {}
    rows = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        try:
            name, seen = json.loads(line)
        except ValueError:  # (stopped halfway through a line)
            continue
        rows[name] = seen
    return rows


def _named(name: str) -> tuple[str, dict]:
    return name, look(name)


def _from(code: str) -> None:
    sys.path[:0] = [code, str(Path(code) / "tests")]
    os.chdir(code)
    import farmbot

    assert Path(farmbot.__file__).resolve().is_relative_to(Path(code).resolve())
    from farmbot import game, vision

    game.FIND_THREADS = vision.SCALE_THREADS = 1  # a worker a core: threads inside them would only get in the way


def differences(a, b, at: str = "") -> list[str]:
    if isinstance(a, float) and isinstance(b, (int, float)) or isinstance(b, float) and isinstance(a, (int, float)):
        return [] if abs(a - b) <= CLOSE else [f"{at}: {a} -> {b}"]
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(a.keys() | b.keys()) for d in differences(a.get(k), b.get(k), f"{at}/{k}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in differences(x, y, f"{at}[{i}]")]
    return [] if a == b else [f"{at}: {str(a)[:150]} -> {str(b)[:150]}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--code", type=Path, default=ROOT)
    parser.add_argument("--saved", type=Path, default=ROOT.parents[2], help="where screens/ and recordings/ are")
    parser.add_argument("--every", type=int, default=12)
    parser.add_argument("--quick", type=int, default=0, metavar="FRAMES")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--base-only", action="store_true", help="record the base copy's answers, compare nothing")
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    names = frames(args.saved.resolve(), args.every)
    if args.quick:
        names = names[::max(len(names) // args.quick, 1)]
    if args.one:
        if os.name == "nt":  # (gives way to whatever else the PC is doing)
            import ctypes

            ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)
        answers(args.code.resolve(), names, args.workers, args.one)
        return 0
    KEPT.mkdir(exist_ok=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=args.base, capture_output=True, text=True, check=True)
    key = hashlib.sha256((head.stdout + Path(__file__).read_text(encoding="utf-8").split("def answers(")[0]).encode())
    was_file, now_file = KEPT / f"seen-{key.hexdigest()[:12]}.jsonl", KEPT / "seen-now.jsonl"
    now_file.unlink(missing_ok=True)
    took = {}
    for label, code, file in (("base", args.base, was_file), ("now", args.code, now_file)):
        if set(names) <= kept(file).keys():
            continue
        began = time.perf_counter()
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--one", str(file), "--base", str(args.base),
                        "--code", str(code.resolve()), "--saved", str(args.saved), "--every", str(args.every),
                        "--quick", str(args.quick), "--workers", str(args.workers)], check=True)
        took[label] = time.perf_counter() - began
        if args.base_only:
            break
    if args.base_only:
        return 0
    was, now = kept(was_file), kept(now_file)
    wrong = 0
    for name in names:
        found = differences(was[name], now[name])
        wrong += bool(found)
        for line in found[:6]:
            print(f"{Path(name).parent.name}/{Path(name).name} {line}")
    seen = sum(bool(was[n]) for n in names)
    print(f"{seen} frames ({len(names) - seen} too small to be a screen), {wrong} seen differently; took "
          + ", ".join(f"{k} {v:.0f} s" for k, v in took.items()))
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())

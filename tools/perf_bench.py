"""How long COCFARM's work on a screenshot takes, in time and in computing.

    python tools/perf_bench.py --save before.json                 # this copy
    python tools/perf_bench.py --base ../other-copy --save x.json # both, turn about, and how many times quicker

Each copy is measured in processes of its own, the two taking turns (old, new, old, new...), so what else the
PC does falls on both alike. Per task: the median and the slowest 5% of at least ``--least`` timed goes, and the
processor time (all threads) a go takes. Every go gets a fresh copy of its screenshot, as a new screen is in the
bot: nothing remembered from the go before helps it. Pictures and fonts are loaded already, as in a running bot.

The screenshots are tests/fixtures' (not published): tasks whose pictures are missing are left out, and named.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
SCOUTS = ["scout_860x672.webp", "th14_city_scenery.webp", "layout_obstructed.webp", "war_base.png",
          "ld_loot_over_snow.png"]
HOMES = ["home.webp", "home_nov2026.webp", "home_centred_bob.webp", "home_slid_bob.webp"]
BATTLES = ["bar_barch_bob.webp", "bar_queen_bob.webp", "battle_dragons_out.jpg", "walk_champion_grass_bob.webp"]
BB = ["bb_village.webp", "bb_copter.webp", "bb_mixed.webp", "bb_stage2.webp"]
RAIDS = ["capital_battle_start.png", "capital_bars_hurt.png", "capital_rings.webp", "capital_drop_strip.webp"]
RESULTS = ["result_2_stars_71.png", "result_2_stars_88.jpg", "result_3_stars_100.jpg"]


def tasks(code: Path) -> tuple[dict, list[str]]:
    """name -> (pictures, what's done to one)."""
    sys.path[:0] = [str(code), str(code / "tests")]
    os.chdir(code)
    import detection_baseline as d

    d._quiet()
    import cv2
    import numpy as np

    from farmbot import (armybar, basescore, buildings, deployzone, game as game_module, redact, redline, result, screens,
                         starbonus, touch)
    from farmbot.config import Config
    from farmbot.tasks import attack, builder, capital, search

    cfg, vision, make = Config(), d._vision(), d._game
    zone, line = cfg.zone, cfg.redline

    def raw(image):
        h, w = image.shape[:2]
        rgba = np.dstack([image[..., ::-1], np.full((h, w), 255, np.uint8)])
        return np.array([w, h, 1, 0], "<u4").tobytes() + rgba.tobytes()

    rows = {
        "capture: decode the raw screen": (HOMES, touch.decode_raw, raw),
        "capture: bring to the usual size": (HOMES, lambda i: game_module.normalize(i, 920, 1.0),
                                                 lambda i: cv2.resize(i, (860, 672), interpolation=cv2.INTER_AREA)),
        "screen: which one is it (home)": (HOMES, lambda i: screens.identify(make(i)), None),
        "screen: which one is it (battle)": (BATTLES, lambda i: screens.identify(make(i)), None),
        "screen: which one is it (builder base)": (BB, lambda i: screens.identify(make(i)), None),
        "screen: which one is it (raid)": (RAIDS, lambda i: screens.identify(make(i)), None),
        "match: one button on a full screen": (HOMES, lambda i: vision.find_all(i, "buttons/attack"), None),
        "match: Air Defenses on a base": (SCOUTS, lambda i: buildings.find(
            vision, i, "buildings/air_defense", buildings.AIR_DEFENSE_LIKENESS), None),
        "match: Wizard Towers on a base": (SCOUTS, lambda i: buildings.find(
            vision, i, "buildings/wizard_tower", buildings.WIZARD_TOWER_LIKENESS), None),
        "read: a base's loot": (SCOUTS, lambda i: search.read_loot(make(i), cfg.regions), None),
        "read: your own resources": (HOMES, lambda i: search.own_resources(make(i), cfg.regions), None),
        "read: a battle's result": (RESULTS, lambda i: result.read(i, attack.damage_font(make(i))), None),
        "read: text with Windows' OCR": (["scout_860x672.webp"], lambda i: redact.read_text(i[:200, :500], 1.5), None),
        "read: the star bonus": (HOMES, lambda i: starbonus.read(make(i)), None),
        "base: red line": (SCOUTS, lambda i: redline.detect(i, line), None),
        "base: deploy zone": (SCOUTS, lambda i: deployzone.detect(i, zone), None),
        "base: deploy zone, busy scenery": (SCOUTS, lambda i: deployzone.detect_busy(i, zone), None),
        "base: how far out the loot is": (SCOUTS, lambda i: basescore.reach(i, zone), None),
        "battle: the army bar's cards": (BATTLES, lambda i: armybar.find_cards(i, cfg.bar), None),
        "zoom/pan: how far the view moved": (HOMES, lambda i: game_module.view_shift(i, np.roll(i, (12, 30), (0, 1))), None),
        "builder base: full collectors": (BB, lambda i: builder.full_tags(i), None),
        "builder base: hero, cards, corner": (BB, lambda i: (builder.hero_health(i, cfg.builder), [
            builder.card_state(i, builder.slot_x(n, cfg.builder), cfg.builder) for n in range(6)],
            builder.pick_corner(i, cfg.builder)), None),
        "raid: enemy bars and health": (RAIDS, lambda i: (capital.enemy_bars(i), capital.health_bars(i)), None),
        "raid: where troops go down": (RAIDS, lambda i: capital.drop_points(i), None),
        "raid: lightning spots": (RAIDS, lambda i: capital.lightning_spots(i, 3), None),
    }
    missing = []
    for name, (pictures, _, _) in list(rows.items()):
        have = [p for p in pictures if (FIXTURES / p).is_file()]
        missing += [p for p in pictures if p not in have]
        if have:
            rows[name] = (have, *rows[name][1:])
        else:
            del rows[name]
    return rows, sorted(set(missing))


def measure(code: Path, seconds: float, only: str) -> dict:
    """One process's goes: task -> {wall: [...ms], cpu: ms a go}."""
    rows, missing = tasks(code)
    from farmbot import imagefile

    import farmbot

    assert Path(farmbot.__file__).resolve().is_relative_to(code.resolve()), f"measuring {farmbot.__file__}, not {code}"
    out: dict = {}
    for name, (pictures, work, ready) in rows.items():
        if only.lower() not in name.lower():
            continue
        images = [imagefile.read(FIXTURES / p) for p in pictures]
        given = [ready(i) if ready else i for i in images]
        fresh = (lambda g: g.copy()) if ready is None else (lambda g: g)
        for g in given:  # (pictures, fonts and threads loaded)
            work(fresh(g))
        wall, cpu, until = [], 0.0, time.perf_counter() + seconds
        while len(wall) < 2 * len(given) or time.perf_counter() < until:
            for g in given:
                screen = fresh(g)
                c, t = time.process_time(), time.perf_counter()
                work(screen)
                wall.append((time.perf_counter() - t) * 1000)
                cpu += (time.process_time() - c) * 1000
        out[name] = {"wall": wall, "cpu": cpu, "pictures": len(given)}
    return {"tasks": out, "missing": missing}


def summary(runs: list[dict]) -> dict:
    rows = {}
    for name in runs[0]["tasks"]:
        wall = sorted(w for r in runs for w in r["tasks"][name]["wall"])
        rows[name] = {"median": statistics.median(wall), "p95": wall[min(int(len(wall) * 0.95), len(wall) - 1)],
                      "cpu": sum(r["tasks"][name]["cpu"] for r in runs) / len(wall), "goes": len(wall)}
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--code", type=Path, default=ROOT)
    parser.add_argument("--base", type=Path, help="another copy of COCFARM to measure beside it")
    parser.add_argument("--turns", type=int, default=3)
    parser.add_argument("--seconds", type=float, default=0.15, help="for each task, each turn")
    parser.add_argument("--least", type=int, default=20, help="timed goes a task needs")
    parser.add_argument("--only", default="", metavar="WORDS")
    parser.add_argument("--save", type=Path)
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one:
        args.one.write_text(json.dumps(measure(args.code.resolve(), args.seconds, args.only)), encoding="utf-8")
        return 0
    copies = {"base": args.base, "now": args.code} if args.base else {"now": args.code}
    runs: dict[str, list[dict]] = {label: [] for label in copies}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for turn in range(args.turns):
            order = list(copies) if turn % 2 == 0 else list(copies)[::-1]
            for label in order:
                file = Path(folder) / f"{label}{turn}.json"
                subprocess.run([sys.executable, str(Path(__file__).resolve()), "--one", str(file), "--only", args.only,
                                "--code", str(copies[label].resolve()), "--seconds", str(args.seconds)],
                               check=True, stdout=subprocess.DEVNULL)
                runs[label].append(json.loads(file.read_text(encoding="utf-8")))
    rows = {label: summary(r) for label, r in runs.items()}
    if missing := runs["now"][0]["missing"]:
        print("Pictures not here:", ", ".join(missing))
    print(f"{'ms':42}" + "".join(f"{label + ' median':>13}{'slowest 5%':>12}{'computing':>11}" for label in copies)
          + (f"{'quicker':>9}{'lighter':>9}" if args.base else ""))
    for name, now in rows["now"].items():
        line = f"{name:42}" + "".join(f"{rows[c][name]['median']:13.2f}{rows[c][name]['p95']:12.2f}"
                                      f"{rows[c][name]['cpu']:11.2f}" for c in copies)
        if args.base:
            was = rows["base"][name]
            line += f"{was['median'] / max(now['median'], 1e-6):8.2f}x{was['cpu'] / max(now['cpu'], 1e-6):8.2f}x"
        print(line + ("" if now["goes"] >= args.least else f"  (only {now['goes']} goes)"))
    if args.save:
        args.save.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

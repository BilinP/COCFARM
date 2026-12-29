# Performance

What COCFARM costs in time, processor, memory and size: the numbers before this work started, every change tried,
and what was kept. All numbers were measured, none estimated; where something couldn't be measured, it says so.

## How it is measured

| What | With |
|---|---|
| Work on a screenshot (time and processor time, median and slowest 5%, at least 20 goes) | `python tools/perf_bench.py --base <old copy>` |
| The window: opening, memory, idle processor use | `python tools/app_bench.py --base <old copy>` |
| The window: clicks, pages, folds, scrolling | `python tools/gui_bench.py` |
| Every detector and every picture, on saved screens, old copy against new | `python tools/detection_compare.py --base <old copy>` |

- PC: Ryzen 7 5700X (8 cores, 16 threads), 64 GB, Windows 11. Python 3.11.0, numpy 2.4.6, PySide6 6.12.0, and the
  release's own trimmed OpenCV 5.1.0.95. (The release itself is built with Python 3.12, numpy 2.5.5 and PySide6
  6.12.1, which weren't on this PC.)
- "Computing" is processor time added up over all threads: work shared out over 8 cores takes less time but no less of it.
- The same code against itself differs by up to 20% in time from run to run. Anything smaller counts as no change.
- The window is measured off screen. Real frames on a real monitor were not recorded.
- The saved screens hold players' names, so they aren't published. Without them the comparisons can't be run.

## Baseline (1.16.0, commit 08a0edc)

### Work on a screenshot (ms)

| Task | Median | Slowest 5% | Computing |
|---|---:|---:|---:|
| Decode the raw screen | 0.74 | 1.04 | 8.9 |
| Bring it to the usual size | 0.80 | 1.01 | 8.5 |
| Which screen is it: home village | 116.5 | 167.6 | 510 |
| Which screen is it: battle | 76.2 | 101.3 | 242 |
| Which screen is it: builder base | 71.7 | 98.0 | 325 |
| Which screen is it: raid | 74.1 | 97.6 | 244 |
| One button on a full screen | 7.8 | 10.2 | 14.3 |
| Air Defenses on a base | 174.8 | 237.8 | 927 |
| Wizard Towers on a base | 161.2 | 219.2 | 907 |
| A base's loot | 1.86 | 3.58 | 12.8 |
| Your own resources | 1.75 | 7.40 | 15.9 |
| A battle's result | 1.46 | 2.12 | 8.6 |
| The star bonus | 20.3 | 25.9 | 25.4 |
| Text with Windows' OCR (only 6 goes) | 770 | 1806 | not counted (a PowerShell of its own) |
| Red line | 45.1 | 60.1 | 210 |
| Deploy zone | 61.8 | 98.0 | 173 |
| Deploy zone, busy scenery | 38.9 | 47.9 | 231 |
| How far out the loot is | 84.3 | 109.8 | 299 |
| The army bar's cards | 3.75 | 6.15 | 7.9 |
| How far the view moved | 62.0 | 100.9 | 205 |
| Builder base: full collectors | 4.07 | 5.21 | 25.7 |
| Builder base: hero, cards, corner | 14.4 | 16.9 | 33.4 |
| Raid: enemy bars and health | 10.0 | 13.2 | 71.0 |
| Raid: where troops go down | 84.9 | 90.7 | 280 |
| Raid: lightning spots | 38.5 | 44.4 | 124 |

### Window, build and tests

(Taken first, on a busier PC. The results below set old and new side by side in one sitting, so the old copy's numbers
there are often lower: those are the ones to compare.)

| | Baseline |
|---|---:|
| Loading card up | 1.4 to 2.8 s |
| Window drawn | 4.1 to 5.4 s |
| Every page made ahead | 14.4 s |
| Memory, just opened | 172 MB |
| Memory, every page made | 393 MB |
| Processor, window left open | 0.0% |
| A page's first open: worst answer / longest freeze / all there | 58 / 73 / 489 ms |
| A fold's first open: worst answer / all there | 57 / 557 ms |
| A fold opened again: worst answer | 22 ms |
| Scrolling: slowest frame | 15 ms |
| Download (zip) | 71.75 MB |
| Installed | 173.7 MB, 1331 files |
| Build | 130 s |
| Full test suite (4801 tests, 16 at once) | 551 s |

The suite before any change: 4424 passed, 372 skipped, 5 failed. The 5 have nothing to do with this work: three in
`test_web` need the PC's own network without Cloudflare WARP, two in `test_builder_speed` call an OpenCV function that
the release's trimmed OpenCV leaves out.

### Live: farming on MuMu, 2 hours, the unchanged 1.16.0

54 attacks, 9031 screenshots at 0.276 s each. The bot alone, without its window; the emulator isn't counted.

| | Average | Peak |
|---|---:|---:|
| Processor, share of one core: all | 16.7% | 229% |
| ...at the village and between attacks | 28.7% | 229% |
| ...during attacks | 12.6% | 127% |
| Memory at the village / in attacks (MB) | 135 / 141 | 577 |

Private memory by eighth of the run (MB): 101, 115, 134, 135, 138, 128, 129, 126. It fills its caches in the first half hour
and is flat from then on: nothing leaked, before or after.

### What cost the most (baseline)

| | Time and processor | Memory | Size (zip) | Tests |
|---|---|---|---|---|
| 1 | OpenCV threads working against each other | Any-size buttons: 8 full looks at once, 400 MB | OpenCV 21.3 MB | Building the window, about 40% |
| 2 | Pictures over the whole screen, half size | One 8,000-letter style per button, 90 MB | COCFARM.exe (our code) 9.1 MB | Simulated battles |
| 3 | The screen's own variation, per picture | Qt and Python themselves, 45 MB | Pictures 4.5 MB | Closed windows restyled by later tests |
| 4 | Halving each screenshot | Pictures kept, 6 MB | OpenBLAS 6.3 MB | Finding pictures |
| 5 | PowerShell started per OCR question | Halved screens kept, up to 12 | Qt6Gui 4.2 MB | Refused connections, 2 s each |
| 6 | Red line: every stroke over the full screen | numpy 11 MB | Qt6Core 3.6 MB | Waiting on real programs (updates, recovery) |
| 7 | Deploy zone: texture over the full screen | Every page made ahead | Qt6Widgets 2.9 MB | One Python per engine module |
| 8 | Building levels one picture at a time | OCR's PowerShell (its own process) | python311 2.2 MB | Drawing the same base again |
| 9 | File checks (`stat`) per picture | | QtWidgets.pyd 1.5 MB | Pictures written per test |
| 10 | Raid bars over the full screen | | QtGui.pyd 1.3 MB | Marking the window tests |
| 11 | View shift (ORB) | | libcrypto 1.3 MB | |
| 12 | Two Python filters on every widget | | numpy core 1.2 MB | |
| 13 | Settings checked 4 times per change | | QtCore.pyd 1.2 MB | |
| 14 | Unit names searched for one by one | | numpy random 0.9 MB | |
| 15 | Resizing to the usual size | | Qt6Network 0.8 MB | |

Memory and tests had fewer than 15 costs worth listing.

## Changes

Each was measured on its own and checked against the unchanged copy before it was kept.

| Change | Expected | Risk | Result | Kept |
|---|---|---|---|---|
| One thread per OpenCV call; red line, deploy zone and view shift with cheaper arithmetic | 2 to 4x less computing | Rounding | Same answers on 412 screens | Yes |
| Windows' OCR asked directly, not through a new PowerShell | 10x and more | A crash when Windows drops its runtime (met, fixed, tested) | 770 to about 12 ms; the same text on 204 pictures | Yes |
| Each button given only the style rules it can use | 90 MB | A look that changes | All pages: about 395 to 300 MB; every picture of the window the same at 100, 125, 150 and 200%, dark and light | Yes |
| Pictures packed tighter, without loss | 1 MB | None (each compared pixel by pixel) | 4.49 to 3.62 MB | Yes |
| Build leaves out what's never loaded, keeps what hasn't changed, packs two at a time | 4x | A part missing in the exe (the exe tests itself) | Zip 71.8 to 67.1 MB; see "What only the packaged app showed" | Yes |
| Finder: most of the screen ruled out at quarter size; the screen's variation worked out once per size | 2 to 3x | A picture missed (met on 1 screen of 412, bar lowered, now a test) | 0 differences on 412 screens | Yes |
| Any-size buttons: a quick look per size | 400 MB off the peak | A size missed | 1236 looks, 0 differences; live peak over 2 hours 577 to 375 MB | Yes |
| The library's two filters on every widget only when needed | 10% of building a page | A theme missed | All pages made: 4.5 to 3.0 s; pictures the same | Yes |
| A changed setting checked once, not 4 times; unit names looked up | 1.5x | None found | 24.6 to 15.4 ms a change | Yes |
| Raid health bars: only where there's green | 1.5x | A bar missed | 8.1 to 6.2 ms; 843 bars on 316 screens the same | Yes |
| Tests: one Python for the engine's imports; bases drawn once; windows deleted after their test; no 2 s refusals; marking reads each file once | 1.5x | A test that checks less | See "The tests still catch breaks" | Yes |
| Finder: quarter size for pictures from 14 px | 5% | | A real find lost | No |
| Finder: halving cut to even sizes | 2% | | A real find lost | No |
| Finder: quarter-size bar without a share of the score | | | A Super Wizard Tower lost | No |
| OpenCV without IPP | 11 MB | | Near ties fall the other way: other answers | No |
| LZMA zip | 10 MB and more | | Windows' Explorer can't open it | No |
| View movement: both views looked at side by side | 1.5x | Two threads at once | 78 to 60 ms; 300 pairs of views the same | Yes |
| Finder: no quarter-size look for a match bar set below 0.8 | None (a safeguard) | | 0 differences on 412 screens at the usual bar | Yes |
| Finder: with a bar below 0.8, a button's size by the whole screen again | None (a repair) | | 28 to 24 differing low-bar searches of 21,478 | Yes |
| Limit OpenBLAS's threads | 480 MB reserved | | COCFARM already does | No |
| Window tests making pages only when opened | 2x on the tests | | They would check less | No |

No tests were merged, deleted or skipped, no expected result was changed and no threshold was loosened. Two window tests
now wait for the thing itself instead of a set time (they failed on a busy PC), and one test is told "refused" at once
instead of waiting for Windows to say so (`test_ai.py` still asks it for real).


## Results

### Work on a screenshot (ms)

Old and new copy turn about on a quiet PC, at least 20 goes each. "Quicker" is elapsed time, "lighter" processor time.

| Task | Before (median / slowest 5%) | Now | Quicker | Lighter |
|---|---:|---:|---:|---:|
| Capture: decode the raw screen | 0.72 / 1.74 | 0.74 / 1.15 | 0.97x | 9.18x |
| Capture: bring to the usual size | 0.87 / 2.07 | 1.63 / 2.13 | 0.53x | 5.64x |
| Screen: which one is it (home) | 123.97 / 177.75 | 74.48 / 103.88 | 1.66x | 2.06x |
| Screen: which one is it (battle) | 76.84 / 112.89 | 58.14 / 62.41 | 1.32x | 1.72x |
| Screen: which one is it (builder base) | 76.79 / 128.06 | 42.46 / 69.37 | 1.81x | 1.90x |
| Screen: which one is it (raid) | 71.31 / 109.31 | 50.98 / 63.99 | 1.40x | 1.73x |
| Match: one button on a full screen | 7.40 / 14.67 | 4.04 / 4.58 | 1.83x | 3.62x |
| Match: Air Defenses on a base | 173.51 / 239.23 | 147.79 / 171.21 | 1.17x | 1.41x |
| Match: Wizard Towers on a base | 150.84 / 242.56 | 152.21 / 243.13 | 0.99x | 1.22x |
| Read: a base's loot | 1.89 / 3.54 | 1.21 / 2.34 | 1.56x | 8.10x |
| Read: your own resources | 1.77 / 8.75 | 1.16 / 4.15 | 1.54x | 6.84x |
| Read: a battle's result | 1.63 / 3.64 | 1.73 / 2.65 | 0.94x | 5.14x |
| Read: text with Windows' OCR | 473.39 / 902.86 | 15.65 / 17.38 | 30.24x | a PowerShell less (not counted) |
| Read: the star bonus | 23.93 / 42.87 | 13.40 / 21.29 | 1.79x | 2.11x |
| Base: red line | 48.67 / 100.69 | 39.10 / 46.60 | 1.24x | 6.52x |
| Base: deploy zone | 64.71 / 138.30 | 46.99 / 72.19 | 1.38x | 4.86x |
| Base: deploy zone, busy scenery | 37.50 / 65.65 | 15.54 / 18.07 | 2.41x | 15.58x |
| Base: how far out the loot is | 84.90 / 150.18 | 56.60 / 74.69 | 1.50x | 4.39x |
| Battle: the army bar's cards | 3.81 / 7.67 | 4.23 / 5.26 | 0.90x | 5.44x |
| Zoom/pan: how far the view moved | 65.2 / 104.1 | 59.9 / 84.2 | 1.09x | 1.88x |
| Builder base: full collectors | 3.93 / 4.67 | 6.89 / 7.40 | 0.57x | 5.12x |
| Builder base: hero, cards, corner | 13.30 / 16.70 | 11.83 / 14.20 | 1.12x | 2.51x |
| Raid: enemy bars and health | 10.12 / 12.03 | 10.58 / 12.28 | 0.96x | 5.97x |
| Raid: where troops go down | 82.05 / 93.98 | 65.17 / 73.11 | 1.26x | 3.59x |
| Raid: lightning spots | 35.09 / 38.96 | 34.90 / 40.49 | 1.01x | 3.87x |

**A trade:** every OpenCV call now uses one thread. That is most of the "lighter" column, and it made two short tasks slower
in elapsed time: bringing a screenshot to the usual size (0.8 ms more) and the builder base's full collectors (3 ms more).
A screenshot takes 100 ms and more to fetch from the emulator, so neither changes when the bot acts.

### Window

| | Before | Now | |
|---|---:|---:|---:|
| Loading card up | 0.41 s | 0.42 s | 1.0x |
| Window drawn | 3.01 s | 2.69 s | 1.1x |
| Every page made ahead | 10.8 s | 8.3 s | 1.3x |
| Memory, just opened | 172 MB | 161 MB | 1.1x |
| Memory, every page made | 392 MB | 284 MB | 1.4x |
| Processor, window left open | 0.0% | 0.0% | nothing to gain |
| A page's first open: worst answer / longest freeze / all there | 62 / 71 / 439 ms | 56 / 56 / 332 ms | 1.1x / 1.3x / 1.3x |
| A fold's first open: worst answer / all there | 57 / 560 ms | 58 / 460 ms | 1.0x / 1.2x |
| A fold opened again: worst answer | 21 ms | 22 ms | 1.0x |
| Scrolling: slowest frame | 12 ms | 13 ms | 1.0x |
| A setting changed | 24.6 ms | 15.4 ms | 1.6x |

Opened 5 times (memory, start) and 3 times (clicks). Looks: every page and fold, dark and light, at 100, 125, 150 and 200%,
the same pixel by pixel, except the marks that slide on the side bar and tabs, which also differ between two runs of the old copy.

### App, build and tests

| | Before | Now | |
|---|---:|---:|---:|
| Download (zip) | 71.75 MB | 67.07 MB | 1.07x |
| Installed | 173.7 MB, 1331 files | 165.9 MB, 1249 files | 1.05x |
| Release build | 130 s | 48 s | 2.7x |
| Build after a change (`--folder`, no zips) | 130 s | 29 s | 4.5x |
| Full test suite, one right after the other | 478 s (551 s the first time) | 308 s | 1.6x |
| Only the tests a change touches (`pytest --testmon`) | the same command, not timed | 33 s (`capital.py`), 59 s (`clan_games.py`), 90 s (`redline.py`), 149 s (`castle.py`), over 5 min (`vision.py`) | |

### The tests still catch breaks

The same 14 breaks were made in both copies, and the tests of the files that use the code were run (not the whole suite each time):

| Break | Old suite | New suite |
|---|---:|---:|
| Pictures match far too loosely | 39 fail | 39 fail |
| Every find 6 px to the right | 10 fail | 10 fail |
| The result screen taken for a battle | 2 fail | 2 fail |
| Yellow (boosted) loot not read | 2 fail | 2 fail |
| A raid troop low on health not seen | 5 fail | 5 fail |
| "0 Dragon" accepted | 1 fail | 1 fail |
| Return Home never pressed | 2 fail | 2 fail |
| The emulator's answers misread | 7 fail | 7 fail |
| A used-up card not noticed | 45 fail | 45 fail |
| A wrong setting not marked in the window | 2 fail | 2 fail |
| Errors never shown | 2 fail | 2 fail |
| The red line 25 px off | 2 fail | 2 fail |
| Too small a number accepted in the settings | none fail | none fail, so a test was added |
| The engine needing Windows' registry | none fail | 5 fail |

The failing tests were the same ones each time.

### What only the packaged app showed

The first slimmer build left out `numpy.ma`. Every test passed, the exe's own self-test passed, and every attack failed: numpy
loads it by itself inside `percentile`, which the red line uses. It is back in, the self-test now runs the detectors on a drawn
base (it fails without `numpy.ma`), and the whole suite was run with an alarm on every part left out: nothing else is asked for.

### Live: farming on MuMu, 2 hours, before and after

The same account, settings and length; the bot alone, the emulator not counted. The guard for low match bars was added after this run.

| | Before | Now | |
|---|---:|---:|---:|
| Processor, share of one core: all | 16.7% | 6.3% | 2.6x |
| ...at the village and between attacks | 28.7% | 12.1% | 2.4x |
| ...during attacks | 12.6% | 4.7% | 2.7x |
| ...highest | 229% | 92% | 2.5x |
| Memory at the village / in attacks | 135 / 141 MB | 136 / 138 MB | 1.0x |
| Highest memory | 577 MB | 375 MB | 1.5x |
| A screenshot, fetched and used | 0.276 s | 0.139 s | 2.0x |
| Attacks in 2 hours | 54 | 65 | 1.2x |
| From the army bar read to the last hero down | 31.1 s | 24.1 s | 1.3x |
| Share of a base's loot taken | 60% | 60% | the same |
| Damage / stars, average | 60% / 1.13 | 58% / 0.97 | within chance (p 0.55 / 0.26) |
| Loot per attack (gold + elixir) | 1.40 M | 1.17 M | bases offered less: 1.74 M against 1.45 M |

- Private memory by eighth of the run (MB): 103, 114, 121, 121, 127, 126, 126, 128. Flat after the first hour: no leak.
- No pause was shortened: every step of an attack starts sooner because less time goes on looking at the screen.
- The red line was found on 85% of the sides (220 of 260), against 69% (149 of 216) before. On the saved screens both copies find
  the same line on every one, so this comes from other bases or an earlier screenshot, not from finding it better; which, isn't known.
- The 375 MB is one moment of 2 seconds, while the bot picked walls to upgrade. Not looked into further.
- One run each. The game's bases differ from run to run, so small differences in results can't be told from chance.

### Live: the packaged app

| Mode | Processor (one core) | Memory, average / highest | Went |
|---|---:|---:|---|
| Home village, 3 attacks | 8.2% | 118 / 160 MB | without errors |
| Builder base, 3 attacks | 8.8% | 108 / 160 MB | without errors (6, 5 and 0 stars) |
| Raid Weekend on, 1 home attack | 8.9% | 103 / 130 MB | no raid was fought: no raid badge, and the airship not recognised. The old copy says the same there |

The old copy in the builder base, run from its source: 3 attacks, 12.5% of a core, 2, 4 and 6 stars, highest memory 471 MB. A base
where the hero's ability is never charged (the 0 stars above) happens with it too.

### Live: one raid

One raid attack, from the source, on a second MuMu emulator (860x672): a district at 81% brought to 100%. The map, the
district's %, the Attack buttons, the army (5 super wizards, a golem, 2 jumps, a frost) and the result were read right, by eye,
and the troops and spells went beside the last buildings standing. The battle took 25.5 s and 2.3 s of processor time (9% of a
core). Its 55 screenshots, read again by the old copy and the new: 1815 looks, 0 differences.

That army has no Heal Spell, so healing by the troops' health bars wasn't used live. There is no raid with the old copy to
compare the result with.

### Detection before and after

412 saved screens, every detector and every picture, old copy against new:

| | Differences |
|---|---:|
| Every detector, and every picture at the usual match bar (0.85) | 0 |
| Any-size buttons, 1236 looks | 0 |
| Raid health bars, 843 on 316 screens | 0 |
| Loot, read the bot's way in 107 battles | 0 |
| How far the view moved, 300 pairs | 0 |
| Searches with a bar of their own (0.7 to 0.8, and the battle speed's 0.3), 21,478 | 24, all the builder base's gold bubble at 0.7 |

The 24 are not bubbles: they lie on plain edges whose scores are level to within 0.0002, where the new arithmetic (off by
up to 0.00016) picks a neighbour. That bar is only used round the elixir cart's bubble, and none lies within 60 px of one.
This check first showed 28: with a bar below 0.8, a button's size could be settled on from its first three places. The whole
screen decides again there, with a test. The match bar can also be lowered by hand in the settings file; below 0.8 such
level edges may be picked differently, for the same reason.

Accuracy itself, by eye: all 252 loot numbers on 84 bases right; screen names and deploy edges right on the roughly 240 screens looked at.
The other categories were compared old against new, not counted by eye, so there is no percentage for them.

### Tests and coverage

| | Before | Now |
|---|---:|---:|
| Tests | 4801 | 4864 |
| Lines of `farmbot` run by them | 89.7% (43,949 of 48,969) | 89.8% (44,434 of 49,479) |

## What stands in the way of 10x

| Target | Reached | What limits it | What it would take |
|---|---:|---|---|
| Tasks | 1 to 2.4x (OCR 30x) | The pictures' own arithmetic at full size; one thread each, by choice | Fewer pictures to look for, or a trained detector instead of pictures: other finds than today's |
| Processor | 2.6x | Fetching and unpacking screenshots, and looking at them | A video stream from the emulator; slower looking would cost reaction time |
| Memory | 1.0x average, 1.5x highest | Python, Qt, OpenCV and numpy loaded, about 80 MB before the first screenshot | Another language or window library |
| Size | 1.07x | OpenCV 21 MB, Qt 15 MB, our code 9 MB of the 67 MB zip | A rebuilt, smaller OpenCV (without IPP it finds other things: tried), or another window library |
| Build | 2.7x, 4.5x after a change | PyInstaller working out what's needed, and zipping | Little is left to skip |
| Test suite | 1.5x | Window tests build real windows; simulated battles compute real screens | Splitting windows from their rules, or more computers |
| Window | 1.1 to 1.6x | Loading the program's parts (0.9 s, with the import timer on), and the animations' own length, kept as they were | Another window library |

## Not tested

- Raids: healing the troops live, any army but the one above, a raid with the old copy, and a raid with the packaged app.
- The packaged app's window: never opened by hand or clicked through (the clicks were made on the window off screen, from its source).
- The packaged app was run live at the end, not after every 5 changes.
- Frame rate of each animation, before and after: only the slowest frame while pages, folds and lists move.
- The window on a real monitor: times and pictures are from off screen, and no recordings were made.
- Installed with the release's own Python 3.12 and numpy 2.5.5, which weren't on this PC.
- Emulators other than MuMu, live.

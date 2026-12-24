"""Settings changed by a sentence: the local AI model (Ollama, ``farmbot/ai.py``)
turns "only bases with 600k gold, a break every hour" into changes to
settings, which are checked here and shown for the player to approve.

Nothing is applied or saved here: the window shows what would change and
sets it only once approved, and the settings are saved by Save as always.
The model sees the settings' names, kinds, ranges, choices and current
values, never personal ones: alerts (webhook, Telegram), the device, the
AI's own settings and file paths are left out, and changes to them refused.

A small model reads a short list far better than a long one, so it is shown
only the settings whose words fit the sentence (:func:`shortlist`), and can
only answer with those (:func:`schema`). What a rule can do is done by one
here, not asked of it: a number nobody said is refused (:func:`numbers`),
both ends of a range are set, and the switch a setting needs is turned on
(:func:`complete`).
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, field, replace
from typing import Any

from farmbot import ai
from farmbot.form import BY_PATH, _parse

log = logging.getLogger(__name__)

# Settings never offered nor changed (personal, or where files and the device are).
BLOCKED = ("notify.", "device.", "ai.", "web.", "profiles.", "bot.templates", "bot.history", "bot.error_screens",
           "bot.theme", "bot.check_updates")
# The kinds a sentence can set (lists of names, armies and plans are picked on their pages).
KINDS = ("amount", "int", "float", "percent", "bool", "text", "hours", "sides", "resources")
ANSWER_TIMEOUT = 180
MAX_CHANGES = 12
COMMAND_CONTEXT = 16384  # tokens: every setting fits, with room for the answer
SHORT_CONTEXT = 4096  # ...the short list does in this (more takes memory a small graphics card hasn't got)

SYSTEM = (
    "You change the settings of COCFARM, a bot that farms Clash of Clans, as the player asks. You are given "
    "every setting you may change: its id, what it is, its kind, its range or choices, and its value now. "
    "Answer with JSON only: {\"changes\": [{\"setting\": id, \"value\": new value}], \"note\": one short "
    "sentence}. Change only what the player asks for, nothing else: most sentences change one setting. Values: "
    "amount: a whole number (600k = 600000, 1.2m = 1200000); percent: 0-100; bool: true or false; text: one of "
    "its choices (the part before =); hours: the list of hours 0-23 it plays in (6pm to 9pm = [18, 19, 20]); "
    "sides and resources: a list of its choices. If the player asks a question, or for something no setting "
    "here does, answer with no changes and say so in the note. A setting in the builder base is changed only if "
    "the player says builder base. A lowest/highest pair is a range picked from at random. "
    "Examples: \"a break every hour for 10 minutes\": schedule.breaks true, schedule.break_by minutes, "
    "schedule.break_play_min 60, schedule.break_play_max 60, schedule.break_minutes_min 10, "
    "schedule.break_minutes_max 10. \"don't buy walls\": walls.enabled false. \"tell me a joke\": no changes.")

# What a setting is, for the model, where its title in the window doesn't tell it apart from another (or is read
# with the page round it).
ABOUT = {
    "bot.mode": "Which village to farm", "bot.auto_first": "With Auto switch: the village it starts with",
    "bot.language": "Language of COCFARM's window",
    "search.maintain_only": "Attack bases (off: only looks after the village, no attacks)",
    "search.min_gold": "Attack only bases with at least this much gold",
    "search.min_elixir": "Attack only bases with at least this much elixir",
    "search.min_dark": "Attack only bases with at least this much dark elixir",
    "search.match_any": "One of the minimums (gold, elixir or dark) is enough, not all of them",
    "search.max_searches": "Give up a search after this many bases",
    "search.lower_after": "Lower the minimums after this many bases searched",
    "search.lower_by": "...by this much each time",
    "attack.sides": "Sides of the base troops are deployed from",
    "attack.placement": "Where troops go", "attack.waves": "Troops in this many waves",
    "attack.end_at_damage": "End the battle at this much damage (0: off)",
    "attack.end_at_stars": "End the battle at this many stars (0: off)",
    "attack.end_when_no_loot": "Leave the battle when no more loot comes in",
    "attack.no_loot_seconds": "Leave the battle after this many seconds without loot",
    "attack.end_at_loot_share": "Leave the battle once this share of the base's loot is taken",
    "attack.hero_ability_delay": "Use hero abilities this many seconds after the heroes go down",
    "attack.ability_health": "Use a hero's ability when their health drops to this",
    "attack.unit_roles": "Tanks (Giants, Golems) go in first, then the damage troops",
    "attack.push_lead": "In an attack for stars, who goes in first",
    "attack.super_troops": "Activate (boost) super troops",
    "attack.zap_air_defenses": "Drop Lightning Spells on the Air Defenses",
    "bot.collect_resources": "Empty the collectors and mines",
    "bot.collect_gold": "Collect from the gold mines", "bot.collect_elixir": "Collect from the elixir collectors",
    "bot.collect_dark": "Collect from the dark elixir drills", "bot.collect_ice": "Collect from the ice collectors",
    "bot.collect_every": "Empty the collectors every this many attacks",
    "bot.collect_minutes_min": "Empty the collectors every this many minutes",
    "bot.collect_minutes_max": "Empty the collectors every this many minutes",
    "bot.remove_obstacles": "Remove obstacles in the home village (the switch for all kinds)",
    "bot.remove_trees": "...trees", "bot.remove_bushes": "...bushes", "bot.remove_trunks": "...trunks",
    "bot.remove_mushrooms": "...mushrooms", "bot.remove_stones": "...stones", "bot.remove_gem_boxes": "...gem boxes",
    "storage.gold": "How much gold the home storages can hold (their size)",
    "storage.elixir": "How much elixir the home storages can hold (their size)",
    "storage.dark": "How much dark elixir the home storages can hold (their size)",
    "storage.read": "Read the home storages' size once a day",
    "upgrade.enabled": "Upgrade the home village by itself (the switch for all upgrades)",
    "upgrade.pets": "Upgrade pets", "upgrade.heroes": "Upgrade heroes", "upgrade.lab": "Upgrade troops in the lab",
    "upgrade.equipment": "Upgrade hero equipment", "upgrade.buildings": "Upgrade buildings",
    "upgrade.first": "Which kind of building is upgraded first",
    "upgrade.builders": "How many builders upgrades may use (0: all but one, -1: every one)",
    "upgrade.pause_when_idle": "Close the game while every builder is busy",
    "upgrade.wake_up": "Start again once an upgrade is done",
    "upgrade.start_gold": "Start upgrading once there is this much gold",
    "upgrade.start_elixir": "Start upgrading once there is this much elixir",
    "upgrade.start_dark": "Start upgrading once there is this much dark elixir",
    "walls.enabled": "Upgrade walls in the home village with spare loot",
    "walls.use": "What home village walls are paid with",
    "walls.keep_gold": "Walls: keep this share of the gold", "walls.keep_elixir": "Walls: keep this share of the elixir",
    "walls.only_when_full": "Walls: only when a storage is full",
    "clan.donate": "Donate troops to clan mates who ask",
    "clan.donate_every_min": "Look for donation requests every this many minutes",
    "clan.donate_every_max": "Look for donation requests every this many minutes",
    "clan.donate_by": "What to donate", "clan.donate_fill": "Fill the rest of a request with other troops",
    "clan.request_troops": "Ask the clan for Clan Castle troops",
    "clan.request_every_minutes": "Ask the clan again after this many minutes",
    "clan_games.goal": "Clan Games: points to play up to",
    "builder.corner": "Builder base: corner the attack goes in from",
    "builder.end_at_damage": "Builder base: end the battle at this much damage (0: off)",
    "builder.end_at_stars": "Builder base: end the battle at this many stars (0: off)",
    "builder.collect_minutes": "Builder base: empty the mines every this many minutes",
    "builder.cart_every_min": "Builder base: collect the elixir cart every this many battles",
    "builder.cart_every_max": "Builder base: collect the elixir cart every this many battles",
    "storage.builder_read": "Builder base: read the storages' size once a day",
    "storage.builder_gold": "Builder base: how much gold the storages can hold (their size)",
    "storage.builder_elixir": "Builder base: how much elixir the storages can hold (their size)",
    "builder.upgrade": "Builder base: upgrade by itself (the switch for all upgrades there)",
    "builder.upgrade_lab": "Builder base: upgrade troops in the lab",
    "builder.upgrade_heroes": "Builder base: upgrade heroes",
    "builder.upgrade_buildings": "Builder base: upgrade buildings",
    "builder.upgrade_first": "Builder base: which kind of building is upgraded first",
    "builder.upgrade_builders": "Builder base: how many builders upgrades may use",
    "builder.walls": "Builder base: upgrade walls with spare loot",
    "builder.walls_use": "Builder base: what walls are paid with",
    "builder.walls_keep_gold": "Builder base walls: keep this share of the gold",
    "builder.walls_keep_elixir": "Builder base walls: keep this share of the elixir",
    "war.enabled": "Make your clan war attacks", "war.target": "Clan war: which base to attack",
    "war.max_stars": "Clan war: attack only bases with at most this many stars taken",
    "war.donate": "Fill your clan's war bases with troops",
    "schedule.enabled": "Only play at certain hours", "schedule.active_hours": "The hours of the day it plays in",
    "schedule.breaks": "Take breaks (the switch)", "schedule.break_by": "Breaks come after attacks, or minutes of play",
    "schedule.break_every_min": "Break after this many attacks",
    "schedule.break_every_max": "Break after this many attacks",
    "schedule.break_play_min": "Break after this many minutes of play",
    "schedule.break_play_max": "Break after this many minutes of play",
    "schedule.break_minutes_min": "How many minutes a break lasts",
    "schedule.break_minutes_max": "How many minutes a break lasts",
    "schedule.day_off_every": "A day off about every this many days",
    "schedule.daily_attacks_min": "Attacks in a day at most (0: no limit)",
    "schedule.daily_attacks_max": "Attacks in a day at most (0: no limit)",
    "bot.other_device": "What to do when you open the game on your phone or another device",
    "bot.other_device_wait": "Opened on another device: wait this many minutes",
    "bot.manual_pause": "Pause while you play in the emulator yourself",
    "bot.manual_wait": "...and carry on after this many minutes",
    "bot.stop_when_full": "Stop the bot once these storages are full",
    "bot.stop_at_gold": "Stop the bot once you have this much gold",
    "bot.stop_at_elixir": "Stop the bot once you have this much elixir",
    "bot.stop_at_dark": "Stop the bot once you have this much dark elixir",
    "human.enabled": "Play like a person (the switch for all of it)",
}
# Switches the window shows the other way round ("Attack bases" is search.maintain_only off).
BACKWARDS = {"search.maintain_only"}
SIDES_TOLD = {"nw": "top left", "ne": "top right", "sw": "bottom left", "se": "bottom right"}
SHORTLIST = 36  # settings shown to the model at most, when the sentence's words tell which
MOST_CHOICES = 10  # more than this: only their short names are listed
# Words players use for what a setting calls something else.
ALSO = {
    "loot": "gold elixir dark", "minimum": "least", "min": "least", "rest": "break", "pause": "break", "stop": "leave end",
    "clock": "hours", "pm": "hours", "am": "hours", "morning": "hours", "night": "hours", "noon": "hours",
    "evening": "hours", "between": "hours", "buy": "upgrade", "level": "upgrade", "hit": "attack", "fight": "attack",
    "drop": "deploy", "side": "sides", "top": "sides", "bottom": "sides", "left": "sides", "right": "sides",
    "empty": "collect", "pick": "collect", "gather": "collect", "mines": "collectors", "drills": "collectors",
    "ask": "request", "give": "donate", "phone": "device", "human": "person", "health": "ability", "hp": "health",
    "day": "daily", "daily": "day", "weekend": "raid", "capital": "raid", "zap": "lightning", "siege": "machines",
    "half": "keep", "hour": "minutes", "hours": "minutes", "village": "mode", "switch": "auto", "tanks": "roles",
    "boost": "super", "queen": "walk", "champion": "walk", "defences": "defenses", "copter": "hero", "machine": "hero",
    "attacking": "attack attacks", "pausing": "break", "obstacles": "remove", "points": "goal", "home": "village",
}
# (words that tell nothing)
IDLE = set("a an the of to in on at for and or my me i it is be with when if then than that this please only just "
           "want do does dont don't not no by from as up out so can you your per each every all any once after "
           "until least most bot use turn set make have has are".split())
QUESTION = re.compile(r"\s*(why|what|how|when|where|who|which)\b.*\?\s*$", re.I)


@dataclass
class Setting:
    path: str
    title: str
    kind: str
    current: Any = None
    low: float | None = None
    high: float | None = None
    choices: dict[str, str] | None = None  # (text: value -> what it's called)
    help: str = ""  # what it does, in a sentence
    needs: str = ""  # the switch it does nothing without (its path)
    backwards: bool = False  # a switch the window shows the other way round (``current`` is the setting's own)

    def told(self, value: Any) -> Any:
        """``value`` as the window shows it, or what it shows as the setting's own."""
        return not value if self.backwards and isinstance(value, bool) else value


@dataclass
class Proposal:
    changes: dict[str, Any] = field(default_factory=dict)  # path -> the value as the window shows it
    note: str = ""
    refused: list[str] = field(default_factory=list)  # what was asked but can't be set, and why
    said: set[str] = field(default_factory=set)  # the settings the model named, changed or not


HELP_LENGTH = 110


def first_sentence(text: str) -> str:
    """A setting's explanation cut to its first sentence (and HELP_LENGTH):
    enough to tell settings apart, short enough for a small model."""
    text = " ".join(text.split())
    for end in (". ", ": ", "; "):
        if end in text:
            text = text.split(end, 1)[0]
            break
    text = text.rstrip(".")
    return text if len(text) <= HELP_LENGTH else text[:HELP_LENGTH - 1].rsplit(" ", 1)[0] + "…"


def allowed(path: str) -> bool:
    """Whether the AI may change the setting at ``path``: a known one of a
    plain kind, outside the blocked sections."""
    return not path.startswith(BLOCKED) and path in BY_PATH and BY_PATH[path].kind in KINDS


def _titled(s: Setting) -> str:
    """Its title, and which of a lowest/highest pair it is."""
    return s.title + {"_min": " (lowest)", "_max": " (highest)"}.get(s.path[-4:], "")


def line(s: Setting) -> str:
    """A setting in a line for the model."""
    what = s.kind
    if s.choices:
        named = SIDES_TOLD if s.kind == "sides" else s.choices
        what += ", choices: " + ("; ".join(f"{k}={v}" for k, v in named.items()) if len(named) <= MOST_CHOICES
                                 else " ".join(named))
    elif s.low is not None:
        what += f", {s.low:g} to {s.high:g}"
    title = _titled(replace(s, title=ABOUT.get(s.path, s.title)))
    about = f" - {s.help}" if s.help and s.path not in ABOUT else ""
    return f"{s.path}: {title}{about} ({what}) now {json.dumps(s.told(s.current), default=str)}"


def _words(text: str) -> set[str]:
    """The words of ``text`` that tell something, each without its ending (attacks, attacking: attack)."""
    found = set()
    for w in re.findall(r"[^\W\d_]+(?:'t)?", text.lower()):
        if w not in IDLE and len(w) > 1:
            found.add(re.sub(r"(ing|ies|es|s|ed)$", "", w) if len(w) > 4 else w)
    return found


def shortlist(sentence: str, settings: list[Setting], most: int = SHORTLIST) -> list[Setting]:
    """The settings whose words fit ``sentence`` best, in their own order;
    all of them when its words say nothing (another language, say). A rare
    word counts for more than one half the settings share."""
    offered = [s for s in settings if allowed(s.path)]
    asked = _words(sentence)
    also = set().union(*(_words(ALSO[w]) for w in re.findall(r"[a-z']+", sentence.lower()) if w in ALSO), set()) - asked
    texts = [_words(" ".join([ABOUT.get(s.path, ""), s.title, s.help, re.sub(r"[._]", " ", s.path),
                              " ".join((s.choices or {}).values()) if len(s.choices or {}) <= MOST_CHOICES else ""]))
             for s in offered]
    rarity = {w: math.log(len(offered) / n) for w in asked | also if (n := sum(w in t for t in texts))}
    builder = "builder base" in sentence.lower() or "builders base" in sentence.lower()
    scores = [sum(rarity.get(w, 0) for w in t & asked) + 0.6 * sum(rarity.get(w, 0) for w in t & also)
              + (2.0 if builder else -1.0) * s.path.startswith(("builder.", "storage.builder"))
              for s, t in zip(offered, texts)]
    ranked = sorted((i for i, score in enumerate(scores) if score > 0), key=lambda i: -scores[i])[:most]
    if not ranked or not any(texts[i] & asked for i in ranked):
        return offered
    keep = {offered[i].path for i in ranked}
    pairs = {p[:-3] + end for p in keep if p[-4:] in ("_min", "_max") for end in ("min", "max")}
    needed = {s.needs for s in offered if s.path in keep}
    return [s for s in offered if s.path in keep | pairs | needed]


def schema(settings: list[Setting]) -> dict:
    """What the answer may be: only these settings, only those kinds of value."""
    value = {"anyOf": [{"type": "boolean"}, {"type": "number"}, {"type": "string"},
                       {"type": "array", "items": {"anyOf": [{"type": "integer"}, {"type": "string"}]}}]}
    change = {"type": "object", "required": ["setting", "value"], "properties": {
        "setting": {"type": "string", "enum": [s.path for s in settings]}, "value": value}}
    return {"type": "object", "required": ["changes", "note"], "properties": {
        "changes": {"type": "array", "maxItems": MAX_CHANGES, "items": change}, "note": {"type": "string"}}}


SPELLED = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
           "hundred": 100, "half": 50, "quarter": 25, "third": 33, "once": 1, "twice": 2, "both": 2}


def numbers(sentence: str) -> set[float] | None:
    """Every number ``sentence`` can mean: "1.2m", "two", "half an hour" (30).
    None: it isn't in English, so numbers may be spelled in ways not known."""
    text = sentence.lower()
    found = {0.0}
    for digits, unit in re.findall(r"(\d[\d.,]*)\s*(k|m|mil|million|thousand)?\b", text):
        plain = digits.rstrip(".,")
        for read in {plain.replace(",", ""), plain.replace(".", "").replace(",", ".")}:
            try:
                found.add(float(read) * {"k": 1e3, "thousand": 1e3, "": 1}.get(unit, 1e6))
            except ValueError:
                continue
    words = re.findall(r"[a-z]+", text)
    found |= {float(SPELLED[w]) for w in words if w in SPELLED}
    if not text.isascii():
        return None
    if re.search(r"\b(hour|hourly)", text):
        found |= {60.0} | {n * 60 for n in found} | ({30.0, 90.0} if "half" in words else set())
    if re.search(r"\bminute", text):
        found |= {n * 60 for n in found}  # (for a setting in seconds)
    return found


def complete(out: Proposal, settings: list[Setting]) -> None:
    """What goes with the changes without saying: the other end of a range,
    and the switch they do nothing without."""
    by_path = {s.path: s for s in settings if allowed(s.path)}
    for path, value in list(out.changes.items()):
        for end, other in (("_min", "_max"), ("_max", "_min")):
            twin = by_path.get(path[:-4] + other) if path.endswith(end) else None
            if twin is None or twin.path in out.changes:
                continue
            low, high = (value, twin.current) if end == "_min" else (twin.current, value)
            try:
                crossed = float(str(low).replace(",", "")) > float(str(high).replace(",", ""))
            except ValueError:
                continue
            if (crossed or twin.path not in out.said) and _same(twin) != value:
                out.changes[twin.path] = value  # (one number said: the range is that number)
    for path, value in list(out.changes.items()):
        needs, seen = by_path[path].needs if path in by_path else "", set()
        while needs and needs in by_path and needs not in seen and value is not False:
            seen.add(needs)
            if needs not in out.changes and not by_path[needs].current:
                out.changes[needs] = True
            needs = by_path[needs].needs


def prompt(settings: list[Setting]) -> str:
    """The settings for the model, one a line. A setting's explanation only
    where its title alone doesn't tell it apart (two "Every"s): the list is
    read whole each time it changes, a few seconds per thousand words."""
    offered = [s for s in settings if allowed(s.path)]
    seen: dict[str, int] = {}
    for s in offered:
        seen[s.title] = seen.get(s.title, 0) + 1
    return "Settings:\n" + "\n".join(line(s if seen[s.title] > 1 else replace(s, help=""))
                                     for s in offered)


def label(s: Setting, settings: list[Setting]) -> str:
    """A setting's name for the player: its title, which of a pair it is,
    and its explanation where the title is shared ("Every (lowest): Minutes
    of play")."""
    name = _titled(s)
    if s.help and sum(o.title == s.title for o in settings) > 1:
        name += f" - {s.help}"
    return name


def _value(s: Setting, value: Any) -> Any:
    """The model's value as the window shows it, checked; ValueError if
    it can't be one."""
    if s.kind == "text":
        if not s.choices or str(value) not in s.choices:
            raise ValueError(f"not one of its choices ({', '.join(s.choices or ())})")
        return str(value)
    if s.kind == "bool":
        if isinstance(value, str) and value.strip().lower() in ("true", "false", "on", "off"):
            value = value.strip().lower() in ("true", "on")
        if not isinstance(value, bool):
            raise ValueError("not on or off")
        return value
    if s.kind in ("hours", "sides", "resources"):
        if not isinstance(value, list):
            raise ValueError("not a list")
        if s.choices and any(str(v) not in s.choices for v in value):
            raise ValueError(f"only {', '.join(s.choices)}")
        _parse(BY_PATH[s.path], value)
        return [int(v) for v in value] if s.kind == "hours" else [str(v) for v in value]
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("not a number")
    parsed = _parse(BY_PATH[s.path], value if s.kind == "amount" else str(value))  # (its range)
    return f"{parsed:,}" if s.kind == "amount" else str(value)


def read_answer(text: str, settings: list[Setting], sentence: str = "") -> Proposal:
    """The model's answer, checked against the settings offered and the
    numbers of the ``sentence`` it answers ("": not checked)."""
    data = ai.json_object(text)
    if data is None:
        raise ai.AIError("The model's answer wasn't understood: try saying it another way")
    by_path = {s.path: s for s in settings if allowed(s.path)}
    out = Proposal(note=str(data.get("note") or "").strip())
    known = numbers(sentence) if sentence else None
    changes = data.get("changes") or []
    if isinstance(changes, dict):  # ({"search.min_gold": 600000}: taken too)
        changes = [{"setting": k, "value": v} for k, v in changes.items()]
    for change in changes[:MAX_CHANGES] if isinstance(changes, list) else []:
        if not isinstance(change, dict):
            continue
        path, value = str(change.get("setting", "")), change.get("value")
        s = by_path.get(path)
        if s is None:
            out.refused.append(f"{path}: not a setting that can be changed this way")
            continue
        try:
            shown = s.told(_value(s, value))
            if known is not None and s.kind in ("amount", "int", "float", "percent") and not s.choices:
                if float(str(shown).replace(",", "")) not in known:
                    raise ValueError("isn't a number you gave")
        except (ValueError, TypeError) as exc:
            out.refused.append(f"{s.title}: {value!r} {exc}")
            continue
        out.said.add(path)
        if shown != _same(s):
            out.changes[path] = shown
    complete(out, settings)
    return out


def _same(s: Setting) -> Any:
    """The current value as :func:`_value` gives a new one (an unchanged one isn't proposed)."""
    try:
        return _value(s, s.current)
    except (ValueError, TypeError):
        return object()


def ask(base: str, model: str, sentence: str, settings: list[Setting]) -> Proposal:
    """What the model would change for ``sentence`` (checked, not applied)."""
    if QUESTION.match(sentence):
        return Proposal(note="That's a question: this only changes settings. \"What went wrong?\" explains "
                             "the log.")
    model = ai.pick_model(base, model)
    log.info("Asking %s (Ollama) to change the settings: %s", model, sentence)
    shown = shortlist(sentence, settings)
    question = f"{prompt(shown)}\n\nThe player says: {sentence}"
    fits = question.isascii() and len(SYSTEM) + len(question) < 3 * (SHORT_CONTEXT - 700)  # (3 letters a token, at worst)
    answer = ai.chat(base, model, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
                     ANSWER_TIMEOUT, json_answer=schema(shown), context=SHORT_CONTEXT if fits else COMMAND_CONTEXT,
                     temperature=0.0)
    return read_answer(answer, settings, sentence)

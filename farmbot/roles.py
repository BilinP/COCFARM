"""Which troop or spell each card of the troop bar is, and what it's for.

The bar tells the bot a card's kind (troop, spell, hero...), not which
troop or spell it is. With ``attack.unit_roles`` on, every troop and spell
card on show is told apart by its picture (``templates/cards/units/<name>.png``,
the name as :func:`farmbot.units.slug` makes it; more looks of one unit in
``templates/cards/units/<name>/``), all from one screen before anything
is tapped, and the battle goes by what each one is for:

- troops go in tanks first, then the troops that hit hardest up close,
  then the Wall Breakers in small groups, then the ranged troops behind
  them all (each wave in that order);
- a Jump Spell goes on the walls in the army's way before the troops go
  (when the army goes in from one side);
- Rage and Haste go with the troops as they reach the buildings;
- a Freeze follows them a few seconds later, a Heal once a hero on the
  field is hurt (the troops' own health can't be read, so the heroes'
  is taken for the army's) or a little later still, and a Poison at the
  Clan Castle (or the middle) once its troops are out.

A card with no picture, or one no picture clearly matches, is played as
it was before: in its place in the bar, its spells with the others.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterable, Iterator

import cv2
import numpy as np

from farmbot import armybar
from farmbot.armybar import Card
from farmbot.geometry import Point

if TYPE_CHECKING:
    from farmbot.vision import TemplateLibrary

UNIT_DIR = "cards/units"  # T.UNIT_CARDS: templates/cards/units/<slug>.png (and <slug>/*.png: more looks)
# Pictures taught before this one folder: they count too.
OLDER = {"bat_spell": "cards/bat_spell", "earthquake_spell": "cards/earthquake_spell",
         "invisibility_spell": "cards/invisibility_spell", "totem_spell": "cards/totem_spell"}

FLOOR = 0.8  # a card is a unit when its best picture matches this well...
MARGIN = 0.05  # ...and better by this than any other unit's (Heal and Jump look alike: 0.78)

# Troops: the order they go in, lowest first.
TANK, MELEE, BREAKER, RANGED = 0, 1, 2, 3
TROOP_ROLES = {
    "giant": TANK, "golem": TANK, "ice_golem": TANK, "lava_hound": TANK, "yeti": TANK, "super_giant": TANK,
    "electro_titan": TANK, "giant_wizard_squad": TANK, "golem_witch_squad": TANK, "pekka_titan_squad": TANK,
    "barbarian": MELEE, "super_barbarian": MELEE, "barch_squad": MELEE, "valkyrie": MELEE, "pekka": MELEE,
    "hog_rider": MELEE, "miner": MELEE, "root_rider": MELEE, "goblin": MELEE, "bowler": MELEE,
    "wall_breaker": BREAKER, "super_wall_breaker": BREAKER, "wall_breaker_squad": BREAKER,
    "archer": RANGED, "super_archer": RANGED, "wizard": RANGED, "super_wizard": RANGED, "witch": RANGED,
    "baby_dragon": RANGED, "minion": RANGED, "healer": RANGED, "thrower": RANGED,
}
UNKNOWN_RANK = MELEE  # a troop not told apart keeps its place among the ones up close
BREAKER_GROUP = 3  # Wall Breakers on one spot at a time: a group breaks a wall, one alone dies on it

# Spells.
JUMP, PUSH, FREEZE, HEAL, POISON = "jump", "push", "freeze", "heal", "poison"
SPELL_ROLES = {"jump_spell": JUMP, "rage_spell": PUSH, "haste_spell": PUSH, "freeze_spell": FREEZE,
               "healing_spell": HEAL, "poison_spell": POISON}
# s after the push's spells (Rage, Haste) that the later ones go.
LATER = {FREEZE: 3.0, HEAL: 8.0, POISON: 10.0}
HEAL_HURT = 0.6  # a Heal goes as soon as a hero on the field is down to this share of her health
DEEPER = 0.15  # a later spell, in a battle fought from one side: this much further in than the push's
LATER_ROLES = tuple(LATER)


def names(library: TemplateLibrary) -> list[str]:
    """Every unit there's a picture of."""
    folder = library.root / UNIT_DIR
    found = {p.stem if p.suffix == ".png" else p.name for p in folder.iterdir()
             if p.suffix == ".png" or p.is_dir()} if folder.is_dir() else set()
    found |= {name for name, path in OLDER.items() if library.has(path)}
    return sorted(found)


def pictures(library: TemplateLibrary) -> dict[str, list[np.ndarray]]:
    """Each unit's pictures, by name."""
    out = {}
    for name in names(library):
        path = OLDER.get(name, f"{UNIT_DIR}/{name}")
        if not library.has(path):
            path = f"{UNIT_DIR}/{name}"
        out[name] = [picture for _, picture in library.get(path)]
    return out


def likeness(screen: np.ndarray, card: Card, picture: np.ndarray) -> float:
    """How much ``card``'s picture looks like ``picture`` (0 to 1)."""
    area = armybar.card_art(screen, card, armybar.ART_SLACK)
    if area.shape[0] < picture.shape[0] or area.shape[1] < picture.shape[1]:
        return 0.0
    return float(cv2.matchTemplate(area, picture, cv2.TM_CCOEFF_NORMED).max())


def identify(screen: np.ndarray, cards: list[Card], known: dict[str, list[np.ndarray]]) -> dict[Card, str]:
    """The troop and spell cards that a picture clearly matches, and which
    unit each is: the best-matching unit, if it matches well (``FLOOR``)
    and better than any other unit by ``MARGIN``. All from ``screen``."""
    found: dict[Card, str] = {}
    for card in cards:
        if card.kind not in ("troop", "spell") or not known:
            continue
        scores = sorted(((max(likeness(screen, card, p) for p in pics), name) for name, pics in known.items()
                         if pics), reverse=True)
        if not scores:
            continue
        best, name = scores[0]
        second = scores[1][0] if len(scores) > 1 else 0.0
        if best >= FLOOR and best - second >= MARGIN:
            found[card] = name
    return found


def troop_rank(name: str | None) -> int:
    """Where the troop goes in the drop order (tanks first, then the ones
    up close...); one not told apart goes with the ones up close."""
    return TROOP_ROLES.get(name, UNKNOWN_RANK) if name else UNKNOWN_RANK


def troop_order(troops: list[Card], found: dict[Card, str]) -> list[Card]:
    """``troops`` tanks first, then up close, Wall Breakers, ranged; cards
    of one role (and the ones not told apart) keep the bar's order."""
    return sorted(troops, key=lambda c: troop_rank(found.get(c)))


def is_breaker(card: Card, found: dict[Card, str]) -> bool:
    """Whether ``card`` is a wall breaker (``found``: the cards' units)."""
    return troop_rank(found.get(card)) == BREAKER and card in found


def spell_role(card: Card, found: dict[Card, str]) -> str | None:
    """The spell's role (jump, push, freeze, heal, poison), or None."""
    return SPELL_ROLES.get(found.get(card, ""))


def grouped(points: Iterable[Point], size: int = BREAKER_GROUP) -> Iterator[Point]:
    """Each of ``points`` ``size`` times over: a group to a spot."""
    for point in points:
        for _ in range(size):
            yield point


def label(card: Card, found: dict[Card, str]) -> str:
    """The card's kind, and its unit when told apart (for the log)."""
    name = found.get(card)
    return f"{card.kind} {name.replace('_', ' ')}" if name else card.kind

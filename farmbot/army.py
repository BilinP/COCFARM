"""An army as share codes carry it, checked against what an account can build.

An entry is {"id": <game id>, "count": n}. Pure logic: no device, no screen.
"""

from __future__ import annotations

from dataclasses import dataclass

from farmbot import gamedata, units

Entry = dict  # {"id": int, "count": int}
KINDS = ("troop", "spell", "siege", "hero")
# The army in share codes and on the Army tab (read, built, shared): off until the next
# release. The code stays; the window doesn't show it, codes don't carry it, the bot
# doesn't build it (an army already in the settings is left alone).
ENABLED = False

# Squads and super troops are not in the village export, so they can't be checked.
_SUPER_EXTRA = ("Sneaky Goblin", "Rocket Balloon", "Inferno Dragon", "Ice Hound")
UNCHECKABLE = frozenset(
    set(range(4000195, 4000207))
    | {i for i, n in gamedata.TROOPS.items() if n.startswith("Super ") or n in _SUPER_EXTRA}
)

_SIEGE_NAMES = {u.name for u in units.SIEGE_MACHINES}
_HOUSING = {u.name: u.housing for u in units.TROOPS + units.SIEGE_MACHINES + units.SPELLS + units.SQUADS}


@dataclass
class Have:
    units: set | None = None   # ids the export lists; None when there is no export
    space: dict | None = None  # "troop" / "spell" / "siege" -> space; None when not seen yet


def kind_of(unit_id: int):
    if unit_id in gamedata.HEROES:
        return "hero"
    if unit_id in gamedata.SPELLS:
        return "spell"
    if unit_id in gamedata.TROOPS:
        return "siege" if gamedata.TROOPS[unit_id] in _SIEGE_NAMES else "troop"
    return None


def name_of(unit_id: int) -> str:
    for table in (gamedata.HEROES, gamedata.SPELLS, gamedata.TROOPS):
        if unit_id in table:
            return table[unit_id]
    return f"Unit {unit_id}"


def housing(unit_id: int):
    if unit_id in gamedata.HEROES:
        return 0
    return _HOUSING.get(name_of(unit_id))


def describe(army: list) -> str:
    groups = []
    for kind in KINDS:
        parts = [name_of(e["id"]) if kind == "hero" else f"{e['count']} {name_of(e['id'])}"
                 for e in army if kind_of(e["id"]) == kind]
        if parts:
            groups.append(", ".join(parts))
    return "; ".join(groups)


_OVER = {
    "troop": "The army needs {n} troop space; this account's camps hold {m}",
    "spell": "The spells need {n} spell space; this account holds {m}",
    "siege": "The siege machines need {n} siege space; this account holds {m}",
}


def _total(items: list) -> int:
    return sum((housing(e["id"]) or 0) * e["count"] for e in items)


def _shrink(items: list, space: int, problems: list, kind: str) -> list:
    total = _total(items)
    if total <= space:
        return items
    problems.append(_OVER[kind].format(n=total, m=space))
    keep = []
    for e in items:
        if (housing(e["id"]) or 0) > space:
            problems.append(f"{name_of(e['id'])} doesn't fit in the space")
        else:
            keep.append(e)
    items = keep
    total = _total(items)
    if total > space:
        items = [{"id": e["id"], "count": max(1, e["count"] * space // total)} for e in items]
    while items and _total(items) > space:
        big = max(items, key=lambda e: e["count"])
        if big["count"] > 1:
            big["count"] -= 1
        else:
            worst = max(items, key=lambda e: housing(e["id"]) or 0)
            items.remove(worst)
            problems.append(f"{name_of(worst['id'])} doesn't fit in the space")
    return items


# ``fit``'s lines for what isn't known of the account yet (nothing wrong with the army).
NOT_READ = "The bot hasn't read this account's village yet, so it can't check the army"
SPACE_NOT_SEEN = "The bot hasn't seen this account's army space yet, so it can't check it"


def cant_pick(unit_id: int) -> str:
    """The warning's line for a unit the bot has no picture for."""
    return f"{name_of(unit_id)}: the bot can't pick it yet (add its picture under Settings → Pictures)"


def short_of(wanted: list, kept: list) -> set:
    """The ids of ``wanted`` that ``kept`` (``fit``'s army) has fewer of, or none."""
    have = {e["id"]: e.get("count", 1) for e in kept}
    return {e["id"] for e in wanted if have.get(e["id"], 0) < e.get("count", 1)}


def fit(army: list, have: Have, pictured=None):
    """The army that can be built, and one line per problem for the warning.
    ``pictured``: whether the bot has a picture of a unit (``tasks.army.has_picture``);
    one it hasn't is left out (it can't be picked in the game)."""
    problems: list = []
    kept = [dict(e) for e in army]
    if have.units is None:
        problems.append(NOT_READ)
    else:
        out = []
        for e in kept:
            uid = e["id"]
            if uid in UNCHECKABLE:
                if pictured is None or pictured(uid):  # (one with no picture is said below)
                    problems.append(f"{name_of(uid)}: can't be checked here: built if the game offers it")
                out.append(e)
            elif uid in have.units:
                out.append(e)
            else:
                problems.append(f"No {name_of(uid)} ({kind_of(uid) or 'unit'})")
        kept = out
    if pictured is not None:
        out = []
        for e in kept:
            if pictured(e["id"]):
                out.append(e)
            else:
                problems.append(cant_pick(e["id"]))
        kept = out
    if have.space is None:
        problems.append(SPACE_NOT_SEEN)
        return kept, problems
    result = []
    for kind in KINDS:
        items = [e for e in kept if kind_of(e["id"]) == kind]
        if kind in have.space:
            items = _shrink(items, have.space[kind], problems, kind)
        result.append(items)
    order = {e["id"]: i for i, e in enumerate(kept)}
    return sorted((e for items in result for e in items), key=lambda e: order[e["id"]]), problems


def catalog(kind: str | None = None) -> list[tuple[int, str, str, int]]:
    """Every buildable unit with known housing space: (id, name, kind, housing)."""
    rows: list[tuple[int, str, str, int]] = []
    for table in (gamedata.TROOPS, gamedata.SPELLS):
        for uid, name in table.items():
            k = kind_of(uid)
            h = housing(uid)
            if k not in ("troop", "spell", "siege") or not h or h <= 0:
                continue
            if kind is not None and k != kind:
                continue
            rows.append((uid, name, k, h))
    order = {k: i for i, k in enumerate(KINDS)}
    rows.sort(key=lambda r: (order.get(r[2], 9), r[3], r[1].lower()))
    return rows


def used_space(army: list) -> dict[str, int]:
    """Housing space used by ``army``, grouped by troop / spell / siege."""
    used = {"troop": 0, "spell": 0, "siege": 0}
    for e in army:
        k = kind_of(e["id"])
        if k in used:
            used[k] += (housing(e["id"]) or 0) * max(0, int(e.get("count", 1)))
    return used


def scale_to_space(army: list, space: dict[str, int]) -> list:
    """Proportionally scales troops, spells and siege machines to fill or fit
    ``space`` (heroes stay untouched)."""
    out: list[Entry] = []
    for kind in KINDS:
        items = [dict(e) for e in army if kind_of(e["id"]) == kind and int(e.get("count", 0)) > 0]
        if not items:
            continue
        if kind == "hero" or kind not in space:
            out.extend(items)
            continue
        target = max(0, int(space[kind]))
        if target == 0:
            continue
        items = [e for e in items if (housing(e["id"]) or 0) <= target]
        total = _total(items)
        if total <= 0:
            continue
        scaled = []
        for e in items:
            count = max(1, round(e["count"] * target / total))
            scaled.append({"id": e["id"], "count": count})
        while scaled and _total(scaled) > target:
            candidates = [e for e in scaled if e["count"] > 1]
            if candidates:
                pick = max(candidates, key=lambda e: (housing(e["id"]) or 0, e["count"]))
                pick["count"] -= 1
            else:
                worst = max(scaled, key=lambda e: housing(e["id"]) or 0)
                scaled.remove(worst)
        while scaled:
            room = target - _total(scaled)
            fits = [e for e in scaled if 0 < (housing(e["id"]) or 0) <= room]
            if not fits:
                break
            smallest = min(fits, key=lambda e: (housing(e["id"]) or 0, e["count"]))
            smallest["count"] += 1
        out.extend(scaled)
    return out


def fill_remaining(army: list, unit_id: int, space: dict[str, int]) -> list:
    """Adds as many of ``unit_id`` as fit in the remaining space of its kind."""
    k = kind_of(unit_id)
    h = housing(unit_id) or 0
    if k not in ("troop", "spell", "siege") or h <= 0 or k not in space:
        return [dict(e) for e in army]
    out = [dict(e) for e in army]
    room = max(0, int(space[k]) - used_space(out)[k])
    extra = room // h
    if extra <= 0:
        return out
    for e in out:
        if e["id"] == unit_id:
            e["count"] = int(e.get("count", 0)) + extra
            return out
    out.append({"id": unit_id, "count": extra})
    return out

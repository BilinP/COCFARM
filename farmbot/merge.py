"""Several profiles made for one account by mistake, made one again (Farms page).

Offered only for profiles whose player tags are known exactly and are the
same, and done only when the player says so. One profile is kept, with its
settings; the others' attacks count as its own, and what only they had (the
village data, the army, looks of the name) goes to it. Everything the merge
touches is kept first, in ``profiles/merged/<time>/`` with ``merge.json``,
so it can be undone: :func:`undo`. No farm may be running meanwhile (the
attack history and the profiles are written as they play)."""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path

from farmbot import history, identity
from farmbot.accounts import MERGED, Profiles

log = logging.getLogger(__name__)

MANIFEST = "merge.json"
OTHERS, KEPT = "others", "kept"  # the folders of what was: the profiles put away, and the one kept


def exact_tag(profiles: Profiles, name: str) -> str:
    """The profile's player tag, known letter for letter ("": not known so).
    The one read while it was played comes before its village data's (which
    may have been saved while another account was taken for this one)."""
    tags = profiles.player_tags
    kept, exported = tags.kept(name), tags.exported(name)
    if kept.startswith("#"):
        return kept
    return exported if not kept or identity.same_tag(kept, exported) else ""


def groups(profiles: Profiles) -> list[list[str]]:
    """The profiles that are one account, by its tag: each group the last used first."""
    found: dict[str, list[str]] = {}
    for name in sorted(profiles.names(), key=profiles.used_at, reverse=True):
        tag = exact_tag(profiles, name)
        # (Loaded by another Supercell ID than the first: two accounts, whatever the village data says.)
        if tag and not (tag in found and profiles.supercell_ids.apart(name, profiles.supercell_ids.key_of(found[tag][0]))):
            found.setdefault(tag, []).append(name)
    return [names for names in found.values() if len(names) > 1]


def merge(profiles: Profiles, keep: str, others: list[str], histories: list[Path]) -> Path:
    """Puts ``others`` together with ``keep``, whose settings stay. Returns
    the folder to undo it from. Raises ValueError if they aren't one account,
    OSError if a file couldn't be changed: then everything is as before."""
    tag = exact_tag(profiles, keep)
    if not others or keep in others or not tag or any(exact_tag(profiles, name) != tag for name in others):
        raise ValueError("these profiles aren't one account")
    folder = _new_folder(profiles)
    try:
        for name, into in ((keep, KEPT), *((other, OTHERS) for other in others)):
            (folder / into).mkdir(exist_ok=True)
            for path in profiles.files(name):
                if path.exists():
                    shutil.copy2(path, folder / into)
        ids = profiles.supercell_ids
        told = {"keep": keep, "was": keep, "others": others, "tag": tag, "had_tag": profiles.player_tags.kept(keep),
                "ids": {name: ids.key_of(name) for name in (keep, *others)},
                "histories": {str(path): history.times_of(path, others) for path in histories}}
        (folder / MANIFEST).write_text(json.dumps(told, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    try:
        for path in histories:
            history.rename_accounts(path, dict.fromkeys(others, keep))
        _hand_over(profiles, keep, others)
        key = next((k for k in (ids.key_of(name) for name in (keep, *others)) if k), "")
        for name in others:
            profiles.delete(name)
        ids.link(key, keep)
        profiles.player_tags.link(tag, keep)
        for path in sorted((folder / OTHERS).glob("*.png")):  # (its name as it was drawn for them: known by it too)
            looks = profiles.more_pictures(keep)
            picture = profiles.picture(path)
            if picture is not None and any(not p.exists() for p in looks):
                profiles.learn(keep, picture)
    except OSError:
        _restore(profiles, folder, whole=True)
        shutil.rmtree(folder, ignore_errors=True)
        raise
    log.info("Merged profiles %s into %s (one player tag); kept in %s", ", ".join(others), keep, folder)
    return folder


def last(profiles: Profiles, name: str) -> Path | None:
    """The folder of the last merge into profile ``name`` that can be undone."""
    folders = sorted((p for p in (profiles.folder / MERGED).glob("*") if p.is_dir()), reverse=True)
    return next((folder for folder in folders if _told(folder).get("keep") == name), None)


def undo(profiles: Profiles, folder: Path) -> list[str]:
    """The profiles merged away are there again, with their attacks; returns
    their names. They're taken for other accounts' from now on, so they aren't
    offered again. Raises ValueError if a name is taken by now, or OSError."""
    others = _told(folder).get("others") or []
    taken = {n.lower() for n in profiles.names()} & {n.lower() for n in others}
    if not others:
        raise ValueError("what was kept of the merge can't be read")
    if taken:
        raise ValueError(f"there's already a profile called {', '.join(n for n in others if n.lower() in taken)}")
    _restore(profiles, folder, whole=False)
    shutil.rmtree(folder, ignore_errors=True)
    log.info("Merge undone: %s are profiles again", ", ".join(others))
    return others


def _new_folder(profiles: Profiles) -> Path:
    stamp, n = f"{datetime.now():%Y-%m-%d %H%M%S}", 1
    while True:
        folder = profiles.folder / MERGED / (stamp if n == 1 else f"{stamp} {n}")
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            n += 1


def _told(folder: Path) -> dict:
    try:
        told = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return told if isinstance(told, dict) else {}


def _hand_over(profiles: Profiles, keep: str, others: list[str]) -> None:
    """What only ``others`` have goes to ``keep`` (the last used one's), and their searches before its own."""
    for name in sorted(others, key=profiles.used_at, reverse=True):
        for theirs, ours in zip(profiles.files(name), profiles.files(keep)):
            if theirs.exists() and not ours.exists() and ours.suffix != ".png":
                shutil.copy2(theirs, ours)
            elif theirs.exists() and ours == profiles.searches_path(keep):
                ours.write_bytes(theirs.read_bytes() + ours.read_bytes())


def _restore(profiles: Profiles, folder: Path, whole: bool) -> None:
    """Back from ``folder``. ``whole``: the merge failed, so the one kept is
    put back as it was too; else only what the merge gave it is taken away."""
    told = _told(folder)
    keep, was, others = told["keep"], told["was"], told["others"]
    for path, times in told["histories"].items():
        history.give_back(Path(path), was, times)
    for path in (folder / OTHERS).iterdir():
        if whole or not path.name.endswith(".village.json"):
            shutil.copy2(path, profiles.folder)
    for then, now in zip(profiles.files(was), profiles.files(keep)):
        before = folder / KEPT / then.name
        if whole or now.suffix == ".png":
            if before.exists():
                shutil.copy2(before, now)
            else:
                now.unlink(missing_ok=True)
        elif now == profiles.searches_path(keep) and now.exists():
            given = {line for name in others if (p := folder / OTHERS / profiles.searches_path(name).name).exists()
                     for line in p.read_bytes().splitlines(keepends=True)}
            left = b"".join(line for line in now.read_bytes().splitlines(keepends=True) if line not in given)
            if left:
                now.write_bytes(left)
            else:
                now.unlink()
        elif not before.exists() and now.exists() and any(
                (p := folder / OTHERS / theirs.name).exists() and p.read_bytes() == now.read_bytes()
                for name in others for theirs in profiles.files(name) if theirs.suffixes == now.suffixes):
            now.unlink()  # (theirs, not changed since)
    ids = profiles.supercell_ids
    if not told["ids"].get(was) and any(told["ids"].values()):
        ids.rename(keep, None)
    for name, key in told["ids"].items():
        if key and name != was:
            ids.link(key, name)
    if whole and told["had_tag"] != told["tag"]:
        profiles.player_tags.rename(keep, None)
        profiles.player_tags.link(told["had_tag"], keep)

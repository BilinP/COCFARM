"""The reward links: which are kept from the API's answer, when it's asked, and the page that shows them."""

import json
from datetime import date

import pytest

from farmbot import rewards
from farmbot.rewards import Reward, RewardsError, STORE, VOUCHER

CODE = "01234567-89ab-cdef-0123-456789abcdef"
LINK = f"https://link.clashofclans.com/en/?action=voucher&code={CODE}"
GIFT = "https://store.supercell.com/clashofclans/product/free-gift-/0a1b2c3d"
TODAY = date(2026, 12, 29)


def item(url=LINK, kind=VOUCHER, label="500,000 Gold", posted="2026-12-25", expires="", **more):
    return {"kind": kind, "url": url, "label": label, "posted": posted, "expires": expires, **more}


def body(*items):
    return json.dumps({"api_version": 1, "data": list(items)}).encode()


@pytest.fixture(autouse=True)
def _nothing_kept(monkeypatch):
    monkeypatch.setattr(rewards, "_last", None)
    monkeypatch.setattr(rewards, "_tried", 0.0)


def test_the_links_are_read_in_the_apis_order():
    found = rewards.parse(body(item(GIFT, STORE, "1x Cake", "", "2027-01-07"), item(added_later="ignored")), TODAY)
    assert found == [Reward(STORE, "1x Cake", GIFT, None, date(2027, 1, 7)),
                     Reward(VOUCHER, "500,000 Gold", LINK, date(2026, 12, 25), None)]


@pytest.mark.parametrize("kind, url", [
    (VOUCHER, LINK.replace("https", "http")),
    (VOUCHER, LINK.replace("clashofclans.com", "clashofclans.com.example.com")),
    (VOUCHER, LINK.replace("link.", "me@link.")),
    (VOUCHER, LINK + "&redirect=https://example.com"),
    (VOUCHER, LINK + "\n"),
    (VOUCHER, GIFT), (STORE, LINK), ("other", LINK),
    (STORE, "https://store.supercell.com/clashofclans/product/free-gift-/../../x"),
    (STORE, "file:///C:/Windows/notepad.exe"),
])
def test_only_supercells_own_links_are_kept(kind, url):
    assert not rewards.safe(kind, url) and rewards.parse(body(item(url, kind)), TODAY) == []


def test_ended_and_repeated_links_are_left_out_and_labels_are_plain():
    assert rewards.parse(body(item(expires="2026-12-28")), TODAY) == []
    assert len(rewards.parse(body(item(expires="2026-12-29"), item()), TODAY)) == 1  # (its last day still counts)
    assert rewards.parse(body(item(label="<img src=x>  5x\nGems")), TODAY)[0].label == "img src=x 5x Gems"


@pytest.mark.parametrize("answer", [b"", b"<html>", b"[]", b"{}", b'{"data": 3}', b"\xff"])
def test_an_answer_that_isnt_the_list_is_said_so(answer):
    with pytest.raises(RewardsError):
        rewards.parse(answer)


def test_the_second_address_is_tried_when_the_first_fails():
    asked = []

    def get(url):
        asked.append(url)
        if len(asked) == 1:
            raise OSError("down")
        return body(item())

    assert len(rewards.fetch(get)) == 1 and [u.split("/")[2] for u in asked] == ["cdn.jsdelivr.net",
                                                                                "raw.githubusercontent.com"]
    with pytest.raises(RewardsError, match="internet"):
        rewards.fetch(lambda url: b"nonsense")


def test_its_asked_again_after_a_while_and_keeps_what_it_had(monkeypatch):
    asked, clock = [], [1000.0]
    monkeypatch.setattr(rewards, "fetch", lambda: asked.append(1) or [Reward(VOUCHER, "Gold", LINK)])

    def look(after, force=False):
        clock[0] += after
        return rewards.latest(force, lambda: clock[0])

    first = look(0)
    assert look(rewards.KEEP - 1) is first and len(asked) == 1
    look(1)
    assert len(asked) == 2
    look(30, force=True)  # (Refresh pressed again and again)
    assert len(asked) == 2
    look(30, force=True)
    assert len(asked) == 3

    def down():
        raise RewardsError("down")

    monkeypatch.setattr(rewards, "fetch", down)
    failed = look(rewards.KEEP)
    assert failed.error == "down" and len(failed.rewards) == 1 and failed.at < clock[0]
    monkeypatch.setattr(rewards, "fetch", lambda: [])
    assert look(rewards.MIN_GAP).error == ""  # (after a failure: sooner)


# ---- the page
@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from farmbot import instances
    from farmbot.gui import create_app, FarmbotWindow

    create_app()
    monkeypatch.setattr(instances, "emulators", lambda: [])
    monkeypatch.setattr(instances, "choices", lambda cfg=None: [])
    window = FarmbotWindow(str(tmp_path / "farmbot.toml"))
    window._spawn = lambda target, *args: target(*args)
    window.show_page("Reward links")
    yield window
    window.close()
    window.deleteLater()


def cards(window):
    from farmbot.guiparts.cards import Card

    return [[c.titleLabel.text() for c in g.findChildren(Card)] for g in window._reward_groups]


def test_the_page_shows_the_links_and_follows_the_api(window, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from qfluentwidgets import PushButton

    now = [[Reward(VOUCHER, "Gold", LINK), Reward(STORE, "Cake", GIFT)]]
    monkeypatch.setattr(rewards, "latest", lambda force=False: rewards.Answer(tuple(now[0]), 1000.0))
    window._look_for_rewards()
    window._poll()
    assert cards(window) == [["Gold"], ["Cake"]] and "Checked at" in window.rewards_note.text()

    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    copy, opens = window._reward_groups[0].findChildren(PushButton)
    opens.click()
    copy.click()
    assert opened == [LINK] and QApplication.clipboard().text() == LINK

    kept = list(window._reward_groups)
    window.rewards_refresh.click()
    window._poll()
    assert window._reward_groups == kept  # (nothing new: not made again)
    now[0] = [Reward(STORE, "Cake", GIFT), Reward(STORE, "Potion", GIFT + "1")]
    window.rewards_refresh.click()
    window._poll()
    assert cards(window) == [["Cake", "Potion"]] and window.rewards_refresh.isEnabled()


def test_the_page_says_when_there_are_none_or_no_connection(window, monkeypatch):
    monkeypatch.setattr(rewards, "latest", lambda force=False: rewards.Answer((), 1000.0))
    window._look_for_rewards()
    window._poll()
    assert window.rewards_note.text() == "No reward links right now."
    monkeypatch.setattr(rewards, "latest", lambda force=False: rewards.Answer((), 0.0, "Check your internet."))
    window._look_for_rewards()
    window._poll()
    assert "internet" in window.rewards_note.text() and window.rewards_refresh.isEnabled()

    def broken(force=False):
        raise RuntimeError("no")

    monkeypatch.setattr(rewards, "latest", broken)
    window._look_for_rewards()
    window._poll()
    assert "Couldn't get" in window.rewards_note.text() and window.rewards_refresh.isEnabled()


def test_the_page_says_which_accounts_have_claimed_a_link(window, monkeypatch):
    from datetime import datetime

    from farmbot.guiparts.cards import Card

    folder = window.profiles.folder
    folder.mkdir(exist_ok=True)
    gold, soup = Reward(VOUCHER, "Gold", LINK), Reward(VOUCHER, "Soup", LINK[:-1] + "0")
    for name, claimed in (("Ava", rewards.CLAIMED), ("Max", rewards.REFUSED)):
        (folder / f"{name}.toml").write_text("")
        kept = {}
        rewards.note(kept, gold, claimed, datetime(2026, 12, 30))
        rewards.save_kept(window.profiles.rewards_path(name), kept)
    monkeypatch.setattr(rewards, "latest",
                        lambda force=False: rewards.Answer((gold, soup, Reward(STORE, "Cake", GIFT)), 1000.0))

    def shown():
        return [(c.controls[0].text(), "Claimed on Ava" in c.contentLabel.text())
                for g in window._reward_groups for c in g.findChildren(Card)]

    window.config.profiles.active = "Ava"
    window._look_for_rewards()
    window._poll()
    assert shown() == [("✓ Claimed", True), ("Not claimed yet", False), ("Copy link", False)]
    window.config.profiles.active = "Max"
    window._show_profiles()
    assert shown()[0] == ("Couldn't be claimed", True)
    kept = {}
    rewards.note(kept, soup, rewards.ALREADY, datetime(2026, 12, 30))
    rewards.save_kept(window.profiles.rewards_path("Max"), kept)
    window.events.put(("rewards_claimed", None))  # (the bot just claimed it)
    window._poll()
    assert [text for text, _ in shown()[:2]] == ["Not claimed yet", "✓ Claimed"]
    rewards.note(kept, gold, rewards.EXPIRED, datetime(2026, 12, 30))  # (found out by Max: so for everyone who hasn't it)
    rewards.save_kept(window.profiles.rewards_path("Max"), kept)
    window.events.put(("rewards_claimed", None))
    window._poll()
    assert cards(window) == [["Soup"], ["Cake"], ["Gold"]] and shown()[-1][0] == "Expired"
    window.config.profiles.active = "Ava"
    window._show_profiles()
    assert shown()[-1][0] == "✓ Claimed"


def test_every_reward_has_a_picture(window):
    from farmbot import icons

    names = {name for name, _ in rewards.ITEMS}
    assert names == {p.stem for p in icons.REWARDS.glob("*.png")}
    for keys in [[name] for name in names] + [["gold", "gem", "study_soup", "potion", "elixir"], ["gold", "gem"]]:
        picture = icons.rewards_icon(keys, 44).pixmap(44, 44).toImage()
        assert any(picture.pixelColor(x, y).alpha() for x in range(0, 44, 4) for y in range(0, 44, 4)), keys

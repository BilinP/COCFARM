"""The game's update window: Update pressed, installed from the Play Store."""

import pytest

from farmbot import gameupdate, screens, wordbuttons
from farmbot.geometry import Rect
from farmbot.screens import Screen, settle

from conftest import blank_screen, draw_button

WINDOW = [(Rect(380, 300, 420, 40), "New version available!"),
          (Rect(360, 380, 460, 30), "Please update to the latest version of the game."),
          (Rect(420, 600, 110, 50), "Later"), (Rect(640, 600, 120, 50), "Update")]

# The Play Store's page as uiautomator writes it (bounds in device pixels).
STORE_UPDATE = ('<hierarchy><node text="Clash of Clans" content-desc="" bounds="[36,237][383,304]" />'
                '<node text="" content-desc="Update" bounds="[100,430][300,470]" />'
                '<node text="Update" content-desc="" bounds="[100,430][300,470]" /></hierarchy>')
STORE_PLAY = ('<hierarchy><node text="Play" content-desc="" bounds="[100,430][300,470]" />'
              '<node text="Uninstall" content-desc="" bounds="[280,430][370,470]" /></hierarchy>')
STORE_SIGN_IN = '<hierarchy><node text="Sign in" content-desc="" bounds="[300,500][500,540]" /></hierarchy>'


def test_the_update_window_is_told_by_its_words():
    assert gameupdate.find_button(WINDOW) == Rect(640, 600, 120, 50)
    # "Update" alone, or "Upgrade" under a sentence about a version, isn't the window.
    assert gameupdate.find_button([(Rect(0, 0, 50, 20), "Update")]) is None
    assert gameupdate.find_button([(Rect(0, 0, 300, 20), "New version available!"),
                                   (Rect(0, 50, 50, 20), "Upgrade")]) is None
    assert gameupdate.find_button([(Rect(0, 0, 300, 20), "Update required"),
                                   (Rect(0, 50, 80, 20), "UPDATE NOW")]) == Rect(0, 50, 80, 20)


def test_store_buttons_are_read_off_the_dump():
    class Device:
        def shell(self, *args):
            if args[0] == "uiautomator":
                raise RuntimeError("adb failed (139)")  # MuMu's: crashes after writing the file
            return STORE_UPDATE if args[0] == "cat" else ""

    buttons = gameupdate.store_buttons(Device())
    assert buttons["update"] == (200, 450) and buttons["clash of clans"] == (209, 270)


class Store:
    """The emulator: the game, then the Play Store on its page, updating
    once its Update is tapped."""

    def __init__(self, signed_in=True, has_update=True):
        self.signed_in, self.has_update = signed_in, has_update
        self.front, self.version, self.taps, self.started = "com.supercell.clashofclans", "19.32.4", [], []
        self.looks = 0

    def shell(self, *args):
        if args[:2] == ("dumpsys", "package"):
            return f"  versionName={self.version}\n"
        if args[0] == "am":
            self.front = gameupdate.STORE
        if args[0] == "cat":
            self.looks += 1
            if not self.signed_in:
                return STORE_SIGN_IN
            if self.has_update and self.looks >= 3 and (200, 450) in self.taps:
                self.version, self.has_update = "19.40.1", False  # installed after a few looks
            return STORE_UPDATE if self.has_update else STORE_PLAY
        return ""

    def tap(self, x, y):
        self.taps.append((x, y))

    def foreground_package(self):
        return self.front

    def start_app(self, package):
        self.started.append(package)
        self.front = package


WAIT_LOADED = gameupdate._wait_loaded  # (the real one, before the stand-in below)


@pytest.fixture(autouse=True)
def _loaded_at_once(monkeypatch):
    """The game loads at once after its start (its own test below)."""
    monkeypatch.setattr(gameupdate, "_wait_loaded", lambda game: None)


class Game:
    def __init__(self, device):
        self.device, self.screen, self.now, self.taps = device, None, 0.0, []

    def tap(self, x, y):
        self.taps.append((x, y))
        self.device.front = gameupdate.STORE  # the game's Update opens the store

    def clock(self):
        return self.now

    def wait(self, seconds):
        self.now += seconds


def test_update_is_pressed_installed_and_the_game_started_again():
    device = Store()
    game = Game(device)
    assert gameupdate.update(game, Rect(640, 600, 120, 50))
    assert game.taps == [(700, 625)]  # the window's Update
    assert (200, 450) in device.taps  # the store's Update
    assert device.started == ["com.supercell.clashofclans"]


def test_a_store_not_signed_in_gives_up_and_starts_the_game():
    device = Store(signed_in=False)
    game = Game(device)
    assert not gameupdate.update(game, Rect(640, 600, 120, 50))
    assert device.taps == [] and device.started == ["com.supercell.clashofclans"]


def test_no_update_in_the_store_yet_starts_the_game_again():
    device = Store(has_update=False)
    game = Game(device)
    assert not gameupdate.update(game, Rect(640, 600, 120, 50))
    assert device.taps == [] and device.started == ["com.supercell.clashofclans"]
    assert game.now < 120  # not the whole install time


def test_settle_presses_update_not_later(make_game, monkeypatch):
    state = {"window": True}

    def screens(device):
        screen = blank_screen()
        if not state["window"]:
            draw_button(screen, "buttons/battle", 200, 400)
        return screen

    pressed = []

    def update(game, button, package=None):
        pressed.append(button)
        state["window"] = False
        return True

    monkeypatch.setattr(wordbuttons, "read", lambda image: WINDOW if state["window"] else [])
    monkeypatch.setattr(gameupdate, "update", update)
    game, device = make_game(screens)
    assert settle(game) is Screen.HOME
    assert pressed == [Rect(640, 600, 120, 50)]
    assert not any(abs(x - 475) <= 60 and abs(y - 625) <= 30 for x, y in device.taps)  # never Later


def test_the_first_load_after_an_update_is_waited_out(monkeypatch):
    game = Game(Store())
    looks = []

    def identify(g):
        looks.append(g.now)
        return screens.Screen.HOME if g.now >= 240 else screens.Screen.UNKNOWN  # 4 minutes of loading

    monkeypatch.setattr(screens, "identify", identify)
    WAIT_LOADED(game)
    assert 240 <= game.now < 250 and len(looks) > 10

"""The dashboard in a browser."""

import json
import urllib.error
import urllib.parse
import urllib.request

import pytest

from farmbot import web
from farmbot.config import Config


def snapshot():
    return {"version": "9.9", "updated": "12:00:00",
            "farms": [{"farm": 1, "account": "Ava", "state": "Running", "headline": "Attacking <b>", "detail": ""}],
            "tiles": [("Today", "3 attacks", "gold 1.2M")],
            "accounts": [{"account": a, "attacks": 1, "won": "100%", "stars": "2.0", "damage": "70%",
                          "searches": "4.0", "per_hour": "1M", "dark_per_hour": "5k"} for a in ("Ava", "Max")],
            "recent": [{"time": "Nov 20 10:00", "account": "Ava", "gold": "+1", "elixir": "+2", "dark": "+3",
                        "stars": "2★"}]}


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


@pytest.fixture
def dashboards():
    made = []
    yield lambda *a, **kw: made.append(web.Dashboard(*a, **kw)) or made[-1]
    for d in made:
        d.close()


def test_off_by_default_and_this_pc_only():
    assert Config().web.enabled is False and Config().web.lan is False
    assert web.address(8765, False, "tok") == "http://127.0.0.1:8765/?token=tok"


def test_the_page_shows_the_farms_escaped(dashboards):
    board = dashboards(snapshot, 0, token="t")
    code, page = get(f"http://127.0.0.1:{board.port}/?token=t")
    assert code == 200 and "Farm 1 · Ava" in page and "Attacking &lt;b&gt;" in page and "<b>" not in page
    assert "Accounts side by side" in page and "Max" in page
    code, data = get(f"http://127.0.0.1:{board.port}/api?token=t")
    assert code == 200 and json.loads(data)["farms"][0]["account"] == "Ava"
    assert get(f"http://127.0.0.1:{board.port}/settings?token=t")[0] == 404
    assert get(f"http://127.0.0.1:{board.port}/")[0] == 403  # (no token, even on this PC)


def test_from_the_network_the_token_is_needed(dashboards):
    with pytest.raises(ValueError):
        web.Dashboard(snapshot, 0, lan=True, token="")
    with pytest.raises(ValueError):
        web.Dashboard(snapshot, 0, token="")
    board = dashboards(snapshot, 0, lan=True, token="s3cret", host="127.0.0.1")
    assert get(f"http://127.0.0.1:{board.port}/")[0] == 403
    assert get(f"http://127.0.0.1:{board.port}/?token=wrong")[0] == 403
    assert get(f"http://127.0.0.1:{board.port}/api?token=wrong")[0] == 403
    assert get(f"http://127.0.0.1:{board.port}/?token=s3cret")[0] == 200
    assert web.address(8765, True, "s3cret").endswith(":8765/?token=s3cret")


def test_a_broken_snapshot_is_a_500_not_a_crash(dashboards):
    def broken():
        raise RuntimeError("no")

    board = dashboards(broken, 0, token="t")
    assert get(f"http://127.0.0.1:{board.port}/?token=t")[0] == 500


def test_the_token_stays_out_of_bug_reports():
    from farmbot.logshare import settings_section

    cfg = Config()
    cfg.web.token = "s3cret-token"
    cfg.web.lan = True
    text = "\n".join(settings_section(cfg))
    assert "s3cret-token" not in text and "web.token = (set)" in text


def test_web_and_ai_are_this_pcs_settings_not_an_accounts():
    from farmbot.accounts import SHARED_SECTIONS

    assert "web" in SHARED_SECTIONS and "ai" in SHARED_SECTIONS


def test_the_window_starts_and_stops_it(tmp_path):
    import os
    import socket

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("qfluentwidgets")
    from farmbot import instances
    from farmbot.gui import FarmbotWindow, create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app()
    saved = instances.emulators, instances.choices
    instances.emulators, instances.choices = (lambda: []), (lambda cfg=None: [])
    FarmbotWindow.LAZY_PAGES, lazy = False, FarmbotWindow.LAZY_PAGES
    try:
        window = FarmbotWindow(str(tmp_path / "farmbot.toml"))
        assert window.web_server is None if hasattr(window, "web_server") else True
        window.bindings["web.port"].set(str(port))
        window.bindings["web.enabled"].set(True)
        assert window._autosave() and window.web_server is not None
        assert window.web_address.text() == f"http://127.0.0.1:{port}/?token={window.web_server.token}"
        code, page = get(window.web_address.text())
        assert code == 200 and "Farm 1" in page
        assert "<form" not in page
        window.bindings["web.control"].set(True)
        assert window._autosave()
        page = get(window.web_address.text())[1]
        assert "value='start'>Start<" in page and "<option selected>" in page
        assert post(window.web_server, token=window.web_server.token, farm=1, do="mode", mode="War") == 303
        window._poll()
        assert "<option selected>War</option>" in get(window.web_address.text())[1]
        window.bindings["web.enabled"].set(False)
        assert window._autosave() and window.web_server is None and window.web_address.text() == "Off"
        window.close()
        window.deleteLater()
        app.processEvents()
    finally:
        instances.emulators, instances.choices = saved
        FarmbotWindow.LAZY_PAGES = lazy


def post(board, path="/do", **fields):
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a):
            return None

    data = urllib.parse.urlencode(fields).encode()
    try:
        with urllib.request.build_opener(Stay).open(f"http://127.0.0.1:{board.port}{path}", data, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_control_is_off_by_default(dashboards):
    assert Config().web.control is False
    board = dashboards(snapshot, 0, token="t")
    assert post(board, token="t", farm=1, do="stop") == 403
    assert "<form" not in get(f"http://127.0.0.1:{board.port}/?token=t")[1]


def test_the_buttons_do_what_they_say_and_need_the_token(dashboards):
    did = []
    board = dashboards(snapshot, 0, token="t", control=lambda *a: did.append(a))
    assert post(board, farm=1, do="stop") == 403 and post(board, token="no", farm=1, do="stop") == 403
    assert post(board, "/do?token=t", farm=1, do="stop") == 403  # (in what's sent, not the address)
    assert post(board, token="t", farm=1, do="delete") == 400 and post(board, token="t", farm="x", do="stop") == 400
    assert post(board, "/", token="t", farm=1, do="stop") == 400 and post(board, token="t", farm=1, do="mode") == 400
    assert post(board, token="t", farm=1, do="stop", mode="x" * web.MOST_SENT) == 400
    assert get(f"http://127.0.0.1:{board.port}/do?token=t&farm=1&do=stop")[0] == 404  # (a link can't)
    assert not did
    assert post(board, token="t", farm=2, do="stop") == 303
    assert post(board, token="t", farm=1, do="mode", mode="War & Farm") == 303
    assert did == [(2, "stop", ""), (1, "mode", "War & Farm")]


def test_each_farms_buttons_and_modes():
    snap = snapshot()
    snap["farms"][0].update(actions=["pause", "stop"], modes=["Farm", "<War>"], mode="<War>")
    page = web.render(snap, "t")
    assert "value='pause'>Pause<" in page and "value='stop'>Stop<" in page and "value='start'" not in page
    assert "<option selected>&lt;War&gt;</option>" in page and "<option>Farm</option>" in page
    assert "<form" not in web.render(snap)


class FakeFarm:
    """A farm's window, as the page's buttons see it."""

    def __init__(self, running=False, paused=False, starts=True):
        import threading

        self.running, self.starts, self.did = running, starts, []
        self.pause_event = threading.Event()
        if paused:
            self.pause_event.set()

    def _running(self):
        return self.running

    def switching_off(self):
        return False

    def start(self, show):
        self.did.append("start")
        self.running = self.starts

    def stop(self):
        self.did.append("stop")

    def stop_soon(self):
        self.did.append("stop_soon")

    def _use_mode(self, name):
        self.did.append(name)
        return "" if name == "War" else "no such mode"


@pytest.mark.parametrize("farm, do, did", [
    (dict(), "start", ["start"]),
    (dict(running=True), "start", []),                # an old page: running since
    (dict(running=True, paused=True), "start", []),
    (dict(running=True), "pause", ["stop"]),          # (the first press of the window's button)
    (dict(running=True, paused=True), "pause", []),   # a second press would stop it mid-battle
    (dict(running=True, paused=True), "resume", ["start"]),
    (dict(running=True), "resume", []),
    (dict(), "resume", []),
    (dict(running=True), "stop", ["stop_soon"]),
    (dict(), "stop", []),
    (dict(), "mode", ["War"]),
])
def test_what_each_button_does(monkeypatch, farm, do, did):
    gui = pytest.importorskip("farmbot.gui")
    from types import SimpleNamespace

    window, cfg = FakeFarm(**farm), Config()
    cfg.web.control = True
    monkeypatch.setattr(gui.instances, "numbers", lambda: [1])
    hub = SimpleNamespace(config=cfg, _web_said={1: "old"}, farm_window=lambda n, create=True: window)
    gui.FarmbotWindow._web_do(hub, 1, do, "War")
    assert window.did == did and not hub._web_said
    window.did.clear()
    gui.FarmbotWindow._web_do(hub, 7, do, "War")  # no such farm
    cfg.web.control = False  # turned off since
    gui.FarmbotWindow._web_do(hub, 1, do, "War")
    assert not window.did


def test_what_didnt_work_is_said_on_the_page(monkeypatch):
    gui = pytest.importorskip("farmbot.gui")
    from types import SimpleNamespace

    cfg = Config()
    cfg.web.control = True
    monkeypatch.setattr(gui.instances, "numbers", lambda: [1])
    hub = SimpleNamespace(config=cfg, _web_said={}, farm_window=lambda n, create=True: FakeFarm(starts=False))
    gui.FarmbotWindow._web_do(hub, 1, "start", "")
    assert "couldn't start" in hub._web_said[1]
    gui.FarmbotWindow._web_do(hub, 1, "mode", "Gone")
    assert "no such mode" in hub._web_said[1]


def test_the_builders_section():
    page = web.render({**snapshot(), "builders": [("Home village 1/6 busy", [("Archer Tower → 19", "2d 4h")]),
                                                 ("B.O.B: 1 of 4 done", [])]})
    assert "<h2>Builders</h2>" in page and "Home village 1/6 busy" in page and "Archer Tower → 19" in page
    assert "2d 4h" in page and "B.O.B: 1 of 4 done" in page
    assert "Builders" not in web.render(snapshot())  # (no village data: no section)


def test_grey_text_reads_at_wcag_aa_on_the_page_in_both_schemes():
    """The grey notes sit on the page itself, not only on a card: 4.5:1 on both."""
    import re

    def luminance(colour):
        if len(colour) == 4:  # #fff
            colour = "#" + "".join(c * 2 for c in colour[1:])
        r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    page = web.render({"farms": []})
    schemes = re.findall(r"\{[^{}]*?(--bg:[^}]*)\}", page)
    assert len(schemes) == 2  # light, then dark
    for scheme in schemes:
        colours = dict(re.findall(r"--(\w+):(#[0-9a-f]{6}|#[0-9a-f]{3})\b", scheme))
        for back in (colours["bg"], colours["card"]):
            hi, lo = sorted((luminance(colours["muted"]), luminance(back)), reverse=True)
            assert (hi + 0.05) / (lo + 0.05) >= 4.5, (colours["muted"], back)

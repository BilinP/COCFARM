"""Optional: a page in a browser with what the farms are doing.

Off until turned on (Settings → App → Dashboard in a browser). It shows
each farm's status, today's attacks and loot, the accounts side by side and
the latest attacks, never the alert addresses or the log. Nothing on it
starts, stops or changes anything unless "Allow control" (``web.control``,
off by default) is on too: then each farm has Start, Pause, Resume, Stop and
its mode, sent as a POST with the token in it.

It answers on this PC only (127.0.0.1), unless "Open from other devices" is
on: then other devices on the network reach it too. Either way each request
must carry the access token (``?token=...``) set in ``web.token`` (a web
page whose name is made to point here can't know it).
"""

from __future__ import annotations

import hmac
import html
import json
import logging
import secrets
import socket
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

log = logging.getLogger(__name__)

REFRESH = 30  # seconds between the page's own reloads
MOST_SENT = 4096  # bytes in what a button sends


def new_token() -> str:
    """A new random access token (for ``web.token``)."""
    return secrets.token_urlsafe(16)


def lan_address() -> str:
    """This PC's address on the network (127.0.0.1 if it has none). The UDP
    "connect" sends nothing: it only picks the network card a packet would use."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def address(port: int, lan: bool, token: str) -> str:
    """The page's address, as typed into a browser (always with its token)."""
    host = lan_address() if lan else "127.0.0.1"
    return f"http://{host}:{port}/?token={token}"


def _cell(value) -> str:
    return "—" if value is None or value == "" else html.escape(str(value))


def _table(headers: list[str], rows: list[list]) -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{_cell(v)}</td>" for v in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


ACTIONS = {"start": "Start", "pause": "Pause", "resume": "Resume", "stop": "Stop"}  # and "mode", with its name


def _controls(farm: dict, token: str) -> str:
    """Farm ``farm``'s buttons (its ``actions``) and mode picker (its ``modes``)."""
    def form(inside: str) -> str:
        return (f"<form method='post' action='/do'><input type='hidden' name='token' value='{html.escape(token)}'>"
                f"<input type='hidden' name='farm' value='{int(farm['farm'])}'>{inside}</form>")

    buttons = "".join(f"<button name='do' value='{do}'>{ACTIONS[do]}</button>" for do in farm.get("actions", []))
    parts = [form(buttons)] if buttons else []
    if farm.get("modes"):
        options = "".join(f"<option{' selected' if m == farm.get('mode') else ''}>{html.escape(m)}</option>"
                          for m in farm["modes"])
        parts.append(form("<input type='hidden' name='do' value='mode'>"
                          f"<select name='mode' aria-label='Mode'>{options}</select><button>Change mode</button>"))
    return "".join(parts)


def render(snap: dict, token: str | None = None) -> str:
    """The page for ``snap`` (see :meth:`Dashboard.snapshot`'s keys), with
    the farms' controls when given the ``token`` they send."""
    farms = "".join(
        f"<div class='card'><div class='label'>Farm {f['farm']}{' · ' + html.escape(f['account']) if f.get('account') else ''}"
        f"</div><div class='big'>{_cell(f.get('state'))}</div><div>{_cell(f.get('headline'))}</div>"
        f"<div class='muted'>{html.escape(f.get('detail') or '')}</div>"
        f"{_controls(f, token) if token else ''}</div>"
        for f in snap.get("farms", []))
    tiles = "".join(
        f"<div class='card'><div class='label'>{html.escape(label)}</div><div class='big'>{_cell(value)}</div>"
        f"<div class='muted'>{html.escape(note or '')}</div></div>"
        for label, value, note in snap.get("tiles", []))
    accounts = snap.get("accounts", [])
    recent = snap.get("recent", [])
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<meta http-equiv='refresh' content='{REFRESH}'><title>COCFARM</title><style>",
        ":root{color-scheme:light dark;--bg:#f4f4f5;--card:#fff;--line:#e4e4e7;--muted:#68686f}",
        "@media(prefers-color-scheme:dark){:root{--bg:#18181b;--card:#232327;--line:#34343a;--muted:#a1a1aa}}",
        "body{margin:0;padding:16px;font:15px/1.4 system-ui,'Segoe UI',sans-serif;background:var(--bg)}",
        "h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}",
        ".grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(200px,1fr))}",
        ".card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}",
        ".label,.muted{color:var(--muted);font-size:13px}.big{font-size:22px;font-weight:600;margin:2px 0}",
        "table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden}",
        "th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}",
        "th:first-child,td:first-child{text-align:left}.scroll{overflow-x:auto}",
        "form{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 0}",
        "button,select{font:inherit;padding:8px 12px;border:1px solid var(--line);border-radius:8px}",
        "</style></head><body>",
        f"<h1>COCFARM {html.escape(snap.get('version', ''))}</h1>",
        f"<div class='muted'>Updated {html.escape(snap.get('updated', ''))} · reloads every {REFRESH} s · "
        f"{'control on' if token else 'read only'}</div>",
        f"<h2>Farms</h2><div class='grid'>{farms or '<div class=muted>No farm open</div>'}</div>",
        f"<h2>Attacks</h2><div class='grid'>{tiles}</div>" if tiles else "",
    ]
    builders = snap.get("builders", [])
    if builders:  # (tracker.panel: what's under way, and when it's done)
        parts.append("<h2>Builders</h2><div class='grid'>" + "".join(
            f"<div class='card'><div class='label'>{html.escape(title)}</div>"
            + "".join(f"<div>{html.escape(name)} <span class='muted'>· {html.escape(left)}</span></div>"
                      for name, left in rows) + "</div>"
            for title, rows in builders) + "</div>")
    if len(accounts) >= 2:
        parts.append("<h2>Accounts side by side (last 7 days)</h2><div class='scroll'>" + _table(
            ["Account", "Attacks", "Won", "Stars", "Damage", "Searched", "Gold + elixir/h", "Dark/h"],
            [[a["account"], a["attacks"], a["won"], a["stars"], a["damage"], a["searches"], a["per_hour"],
              a["dark_per_hour"]] for a in accounts]) + "</div>")
    if recent:
        parts.append("<h2>Latest attacks</h2><div class='scroll'>" + _table(
            ["Time", "Account", "Gold", "Elixir", "Dark", "Stars"],
            [[r["time"], r["account"], r["gold"], r["elixir"], r["dark"], r["stars"]] for r in recent]) + "</div>")
    parts.append("</body></html>")
    return "".join(parts)


class Dashboard:
    """The page's server: ``snapshot`` (called on the server's thread: no
    Qt in it) gives what's shown. ``control`` (on that thread too) does what
    a button asks: the farm, what to do (``ACTIONS`` or "mode") and the
    mode's name. None: the page only shows."""

    def __init__(self, snapshot: Callable[[], dict], port: int, lan: bool = False, token: str = "",
                 host: str | None = None, control: Callable[[int, str, str], None] | None = None):
        if not token:
            raise ValueError("a token is needed for the dashboard page")
        self.snapshot, self.lan, self.token, self.wanted_port = snapshot, lan, token, port
        self.control = control
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, body: bytes, kind: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

            def _allowed(self, fields: dict) -> bool:
                given = (fields.get("token") or [""])[0]
                if hmac.compare_digest(given.encode(errors="replace"), dashboard.token.encode()):
                    return True
                self._send(403, b"COCFARM: this page needs its access token (see Settings > App)",
                           "text/plain; charset=utf-8")
                return False

            def do_POST(self):
                self.close_connection = True  # (what isn't read of a body too long isn't taken for a request)
                length = self.headers.get("Content-Length") or ""
                if not length.isdecimal() or int(length) > MOST_SENT:
                    self._send(400, b"Bad request", "text/plain; charset=utf-8")
                    return
                fields = parse_qs(self.rfile.read(int(length)).decode("utf-8", "replace"))
                if not self._allowed(fields):
                    return
                if dashboard.control is None:
                    self._send(403, b"COCFARM: this page only shows (Settings > App > Allow control)",
                               "text/plain; charset=utf-8")
                    return
                farm, do, mode = ((fields.get(name) or [""])[0] for name in ("farm", "do", "mode"))
                if urlparse(self.path).path != "/do" or not (farm.isascii() and farm.isdecimal()) \
                        or not (do in ACTIONS or do == "mode" and mode):
                    self._send(400, b"Bad request", "text/plain; charset=utf-8")
                    return
                try:
                    dashboard.control(int(farm), do, mode)
                except Exception:
                    log.exception("Dashboard: %s farm %s failed", do, farm)
                    self._send(500, b"COCFARM couldn't do that (see its log)", "text/plain; charset=utf-8")
                    return
                self.send_response(303)  # (back to the page, so reloading it doesn't send it again)
                self.send_header("Location", f"/?token={quote(dashboard.token)}")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                url = urlparse(self.path)
                if not self._allowed(parse_qs(url.query)):
                    return
                if url.path not in ("/", "/api"):
                    self._send(404, b"Not found", "text/plain; charset=utf-8")
                    return
                try:
                    snap = dashboard.snapshot()
                except Exception:
                    log.exception("Dashboard page not made")
                    self._send(500, b"COCFARM couldn't make the page (see its log)", "text/plain; charset=utf-8")
                    return
                if url.path == "/api":
                    self._send(200, json.dumps(snap).encode(), "application/json")
                else:
                    self._send(200, render(snap, dashboard.token if dashboard.control else None).encode(), "text/html; charset=utf-8")

        self.server = ThreadingHTTPServer((host or ("0.0.0.0" if lan else "127.0.0.1"), port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, name="dashboard", daemon=True)
        self.thread.start()
        log.info("Dashboard in a browser: %s", address(self.port, lan, "…"))  # (the token kept out of the log)

    def close(self) -> None:
        """Stops the dashboard's server."""
        self.server.shutdown()
        self.server.server_close()

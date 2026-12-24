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

LOOK = 5  # seconds between the page's own looks for what's new
PICKING = 20  # ...that a mode picker being used holds them back, at most
REFRESH = 30  # ...between its reloads in a browser without scripts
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


ACTIONS = {"start": "Start", "pause": "Pause", "resume": "Resume", "stop": "Stop"}  # and "mode", with its name
KINDS = (("gold", "Gold"), ("elixir", "Elixir"), ("dark", "Dark elixir"))

STYLE = """
:root{color-scheme:light dark;--ground:#e6ecea;--panel:#fbfdfc;--sunk:#dbe4e1;--ink:#1d2b2f;--soft:#52666b;--line:#c9d5d2;
--gold:#e9ab13;--elixir:#d23bc4;--dark:#5a4694;--go:#3f8f2f;--go-edge:#2b6a1f;--halt:#c23b30;--halt-edge:#8f2720;
--plain:#5b7076;--plain-edge:#42545a}
@media(prefers-color-scheme:dark){:root{--ground:#1c2a30;--panel:#26373e;--sunk:#18242a;--ink:#eef4f2;--soft:#a5b8bb;
--line:#38505a;--gold:#f4c13a;--elixir:#e667da;--dark:#9d88e0;--plain:#57707a;--plain-edge:#3c5059}}
*{box-sizing:border-box}
body{margin:0;background:var(--ground);color:var(--ink);font:16px/1.45 'Segoe UI Variable Text','Segoe UI',system-ui,
-apple-system,Roboto,sans-serif;font-variant-numeric:tabular-nums;-webkit-text-size-adjust:100%}
.page{max-width:1320px;margin:0 auto;padding:max(14px,env(safe-area-inset-top)) max(14px,env(safe-area-inset-right))
max(28px,env(safe-area-inset-bottom)) max(14px,env(safe-area-inset-left))}
header{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:2px 16px;margin:4px 0 14px}
h1{font-size:22px;font-weight:800;margin:0}h2{font-size:17px;font-weight:700;margin:0 0 12px}h3{font-size:15px;margin:0 0 4px}
.soft{color:var(--soft);font-size:14px}.lost{color:var(--halt);font-weight:600}
main{display:grid;gap:14px;grid-template-columns:minmax(0,1fr)}
.farms{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr))}
.panel,.farm{background:var(--panel);border-radius:14px;padding:16px;min-width:0}
.farm{--state:var(--plain);border-left:8px solid var(--state);display:flex;flex-direction:column;gap:14px}
.running{--state:var(--go)}.attacking{--state:var(--gold)}.paused,.waiting{--state:var(--dark)}.problem{--state:var(--halt)}
.who{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.name{font-size:17px;font-weight:700;overflow-wrap:anywhere}
.state{font-size:30px;font-weight:800;line-height:1.15;margin:2px 0 4px}
.farm .controls{display:flex;flex-wrap:wrap;gap:12px;margin-top:auto}
form{display:flex;gap:10px;margin:0;flex:1 1 200px}
button,select{font:inherit;font-weight:700;min-height:48px;border-radius:10px;touch-action:manipulation}
button{flex:1;padding:8px 18px;border:0;color:#fff;background:var(--plain);box-shadow:inset 0 -4px 0 var(--plain-edge);cursor:pointer}
button.start,button.resume{background:var(--go);box-shadow:inset 0 -4px 0 var(--go-edge)}
button.stop{background:var(--halt);box-shadow:inset 0 -4px 0 var(--halt-edge)}
button:active{box-shadow:none;transform:translateY(2px)}button:disabled{opacity:.55;cursor:default}
select{flex:1;min-width:0;padding:8px 12px;border:1px solid var(--line);background:var(--sunk);color:var(--ink)}
:focus-visible{outline:3px solid var(--elixir);outline-offset:2px}
.live .apply{display:none}
.loot{display:grid;gap:12px;margin:0}
.loot div{display:grid;grid-template-columns:1fr auto;gap:2px 12px;align-items:baseline}
.loot dt{color:var(--soft);font-size:14px}.loot dd{margin:0;font-size:24px;font-weight:800;line-height:1.1}
.tank{grid-column:1/-1;height:14px;border-radius:7px;background:var(--sunk);overflow:hidden}
.tank i{display:block;height:100%;border-radius:7px;min-width:3px}
.gold{background:var(--gold)}.elixir{background:var(--elixir)}.dark{background:var(--dark)}
.chart{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:clamp(6px,2vw,18px);height:210px}
.day{display:grid;grid-template-rows:auto 1fr auto;text-align:center;font-size:13px;min-width:0}
.bars{display:flex;align-items:flex-end;justify-content:center;gap:3px;border-bottom:2px solid var(--line);margin:4px 0}
.bars i{flex:0 1 22px;border-radius:5px 5px 0 0}
.key{display:flex;flex-wrap:wrap;gap:4px 16px;margin:10px 0 0}.key i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px}
.facts{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));margin-top:16px;border-top:1px solid var(--line);padding-top:14px}
.facts strong{display:block;font-size:20px;line-height:1.2}
.work{display:grid;gap:14px 24px;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr))}
.work p{display:flex;justify-content:space-between;gap:12px;margin:4px 0}
table{width:100%;border-collapse:collapse}th{color:var(--soft);font-size:14px;font-weight:600}
th,td{padding:10px 8px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--line)}
tr:last-child td{border-bottom:0}th:first-child,td:first-child,td:nth-child(2):not(.n),th:nth-child(2):not(.n){text-align:left}
@media(max-width:699px){
thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
table,tbody{display:block}tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px 10px;padding:12px 0;border-bottom:1px solid var(--line)}
tr:first-child{padding-top:0}tr:last-child{border-bottom:0;padding-bottom:0}
td,td:first-child,td:nth-child(2):not(.n){display:block;padding:0;border:0;text-align:left;white-space:normal;overflow-wrap:anywhere;font-weight:600}
td::before{content:attr(data-of);display:block;color:var(--soft);font-size:13px;font-weight:400}}
@media(min-width:700px){.page{padding-left:22px;padding-right:22px}.loot{grid-template-columns:repeat(3,minmax(0,1fr));gap:24px}}
@media(min-width:1080px){main{grid-template-columns:repeat(12,minmax(0,1fr))}.today{grid-column:span 4}.week{grid-column:span 8}
.wide{grid-column:1/-1}
.today{display:flex;flex-direction:column}.loot{grid-template-columns:1fr;gap:16px;flex:1;align-content:space-evenly}
.loot dd{font-size:28px}.tank{height:26px;border-radius:9px}.tank i{border-radius:9px}}
"""

# Without it the page still works: it reloads itself, and "Change mode" sends the mode.
SCRIPT = """
const page=document.querySelector('.page');page.classList.add('live');
let opened=0;document.addEventListener('focusin',()=>{opened=Date.now()});
const busy=()=>document.activeElement&&document.activeElement.tagName==='SELECT'&&Date.now()-opened<PICKING*1000;
const show=async(answer)=>{if(!answer.ok)throw 0;
const fresh=new DOMParser().parseFromString(await answer.text(),'text/html');
document.querySelector('main').replaceWith(fresh.querySelector('main'));
document.querySelector('#when').replaceWith(fresh.querySelector('#when'))};
let sending=false;
const look=async()=>{if(sending||busy()||document.hidden)return;
try{const answer=await fetch(location.href,{cache:'no-store'});if(!sending&&!busy())await show(answer)}
catch{const w=document.querySelector('#when');w.textContent="Can't reach COCFARM. Trying again.";w.className='lost'}};
const send=async(form,button)=>{const data=new URLSearchParams(new FormData(form));
if(button&&button.name)data.set(button.name,button.value);
sending=true;for(const b of form.closest('.farm').querySelectorAll('button,select'))b.disabled=true;
try{await fetch(form.action,{method:'POST',body:data})}catch{}
await new Promise(r=>setTimeout(r,500));sending=false;document.activeElement.blur();look()};
document.addEventListener('submit',e=>{e.preventDefault();send(e.target,e.submitter)});
document.addEventListener('change',e=>{if(e.target.name==='mode')send(e.target.form)});
setInterval(look,LOOK*1000);document.addEventListener('visibilitychange',look);
"""


def _controls(farm: dict, token: str) -> str:
    """Farm ``farm``'s buttons (its ``actions``) and mode picker (its ``modes``)."""
    def form(inside: str) -> str:
        return (f"<form method='post' action='/do'><input type='hidden' name='token' value='{html.escape(token)}'>"
                f"<input type='hidden' name='farm' value='{int(farm['farm'])}'>{inside}</form>")

    buttons = "".join(f"<button class='{do}' name='do' value='{do}'>{ACTIONS[do]}</button>"
                      for do in farm.get("actions", []))
    parts = [form(buttons)] if buttons else []
    if farm.get("modes"):
        options = "".join(f"<option{' selected' if m == farm.get('mode') else ''}>{html.escape(m)}</option>"
                          for m in farm["modes"])
        parts.append(form("<input type='hidden' name='do' value='mode'>"
                          f"<select name='mode' aria-label='Mode'>{options}</select>"
                          "<button class='apply'>Change mode</button>"))
    return f"<div class='controls'>{''.join(parts)}</div>" if parts else ""


def _farm(farm: dict, token: str | None) -> str:
    state = str(farm.get("state") or "")
    name = farm.get("account") or f"Farm {farm['farm']}"
    lines = "".join(f"<div{kind}>{html.escape(text)}</div>" for kind, text in
                    (("", farm.get("headline")), (" class='soft'", farm.get("detail"))) if text)
    return (f"<article class='farm {html.escape(state.lower())}'><div><div class='who'><span class='name'>{html.escape(name)}"
            f"</span><span class='soft'>Farm {int(farm['farm'])}</span></div><div class='state'>{_cell(state)}</div>"
            f"{lines}</div>{_controls(farm, token) if token else ''}</article>")


def _attacks(n: int) -> str:
    return f"{n:,} attack" + ("" if n == 1 else "s")


def _today(loot: dict) -> str:
    """Today's loot, each kind's bar against the best day of the week."""
    rows = "".join(
        f"<div><dt>{name}</dt><dd>{loot[kind]:,}</dd><span class='tank'><i class='{kind}' "
        f"style='width:{100 * loot[kind] / loot['best'][kind] if loot['best'][kind] else 0:.0f}%'></i></span></div>"
        for kind, name in KINDS)
    return (f"<section class='panel today'><h2>Today, {_attacks(loot['attacks'])}</h2><dl class='loot'>{rows}</dl>"
            "<p class='soft'>A full bar is your best day this week.</p></section>")


def _week(days: list[dict], tiles: list) -> str:
    """Gold and elixir of the last days, side by side (dark elixir is too little to show at their scale)."""
    top = max((d[k] for d in days for k in ("gold", "elixir")), default=0) or 1
    bars = "".join(
        f"<div class='day' title='{html.escape(d['day'])}: gold {d['gold']:,}, elixir {d['elixir']:,}'>"
        f"<span class='soft'>{html.escape(d['short'])}</span><div class='bars'>"
        + "".join(f"<i class='{k}' style='height:{100 * d[k] / top:.0f}%'></i>" for k in ("gold", "elixir"))
        + f"</div><span>{html.escape(d['day'])}</span></div>" for d in days)
    facts = "".join(f"<div><span class='soft'>{html.escape(label)}</span><strong>{_cell(value)}</strong>"
                    f"<span class='soft'>{html.escape(note or '')}</span></div>" for label, value, note in tiles)
    return (f"<section class='panel week'><h2>Gold and elixir, last 7 days</h2><div class='chart'>{bars}</div>"
            "<p class='key soft'><span><i class='gold'></i>Gold</span><span><i class='elixir'></i>Elixir</span></p>"
            + (f"<div class='facts'>{facts}</div>" if facts else "") + "</section>")


def _table(headers: list[str], rows: list[list], words: int = 1) -> str:
    """A table (on a phone, a block a row with each value's name over it). The first ``words`` columns are text."""
    def of(i: int) -> str:
        return "" if i < words else " class='n'"

    head = "".join(f"<th{of(i)}>{html.escape(h)}</th>" for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f"<td{of(i)} data-of='{html.escape(headers[i])}'>{_cell(v)}</td>"
                                    for i, v in enumerate(row)) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render(snap: dict, token: str | None = None) -> str:
    """The page for ``snap`` (see :meth:`Dashboard.snapshot`'s keys), with
    the farms' controls when given the ``token`` they send. One column on a
    phone, two on a tablet, wider on a computer."""
    farms = "".join(_farm(f, token) for f in snap.get("farms", []))
    accounts, recent, builders = snap.get("accounts", []), snap.get("recent", []), snap.get("builders", [])
    tiles = snap.get("tiles", [])
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>",
        f"<noscript><meta http-equiv='refresh' content='{REFRESH}'></noscript><title>COCFARM</title>",
        f"<style>{STYLE}</style></head><body><div class='page'><header><h1>COCFARM</h1>",
        f"<span id='when' class='soft'>Version {html.escape(snap.get('version', ''))}, updated "
        f"{html.escape(snap.get('updated', ''))}</span></header><main>",
        f"<section class='farms wide' aria-label='Farms'>{farms or '<p>No farm is open.</p>'}</section>",
    ]
    if snap.get("loot"):
        parts += [_today(snap["loot"]), _week(snap.get("days", []), tiles)]
    if builders:  # (tracker.panel: what's under way, and when it's done)
        parts.append("<section class='panel wide'><h2>Builders</h2><div class='work'>" + "".join(
            f"<div><h3>{html.escape(title)}</h3>"
            + "".join(f"<p><span>{html.escape(name)}</span><span class='soft'>{html.escape(left)}</span></p>"
                      for name, left in rows) + "</div>"
            for title, rows in builders) + "</div></section>")
    if len(accounts) >= 2:
        parts.append("<section class='panel wide'><h2>Accounts side by side, last 7 days</h2>" + _table(
            ["Account", "Attacks", "Won", "Stars", "Damage", "Searched", "Gold + elixir/h", "Dark/h"],
            [[a["account"], a["attacks"], a["won"], a["stars"], a["damage"], a["searches"], a["per_hour"],
              a["dark_per_hour"]] for a in accounts]) + "</section>")
    if recent:
        parts.append("<section class='panel wide'><h2>Latest attacks</h2>" + _table(
            ["Time", "Account", "Stars", "Gold", "Elixir", "Dark elixir"],
            [[r["time"], r["account"], r["stars"], r["gold"], r["elixir"], r["dark"]] for r in recent], 2)
            + "</section>")
    parts.append(f"</main></div><script>{SCRIPT.replace('LOOK', str(LOOK)).replace('PICKING', str(PICKING))}</script></body></html>")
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

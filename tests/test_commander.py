"""The attack commander (farmbot/commander.py): simulated battles, plan to
finish, with the scorer and with a stand-in Ollama server whose answers are
good, bad, late or missing. Whatever it answers, everything is deployed."""

import csv
import json
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
import pytest

from farmbot import ai, commander, redline, roles, starlog, strategies
from farmbot.config import Config
from farmbot.result import Result
from farmbot.tasks import attack

from conftest import draw_button
from test_plan import CountingBattle, one_side
from test_roles import screen_with

BAR = [("troop", 8), ("troop", 6), ("troop", 10), ("single", 1), ("single", 1), ("spell", 2), ("spell", 1)]
NAMES = ["giant", "wall_breaker", "archer", None, None, "rage_spell", "healing_spell"]


@pytest.fixture(autouse=True)
def _results_elsewhere(monkeypatch, tmp_path):
    monkeypatch.setattr(attack, "RESULT_SCREENS", tmp_path / "results")


@pytest.fixture
def ollama():
    """A server that answers like Ollama. ``state["say"]``: called with the
    question, its words are the answer (None: an error instead)."""
    state = {"asked": [], "say": lambda text: "{}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self._send(200, {"models": [{"name": "small:1b"}]})

        def _send(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/show":
                return self._send(200, {"capabilities": ["completion"]})
            state["asked"].append(body)
            said = state["say"](body["messages"][1]["content"])
            self._send(500, {"error": "out of memory"}) if said is None else self._send(
                200, {"message": {"content": said}})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()
    server.server_close()


def settings(how="full", by="ollama", url="http://127.0.0.1:9"):
    cfg = Config()
    cfg.human.enabled = False
    cfg.ai.commander, cfg.ai.commander_by, cfg.ai.enabled, cfg.ai.ollama_url = how, by, True, url
    return cfg


class Fought:
    """A simulated battle, and what went down when."""

    def __init__(self, make_game, monkeypatch, cfg, bar=BAR, names=NAMES, for_stars=True, start=None, ends_at=None,
                 unread=(), push=True):
        self.sim = sim = CountingBattle(bar)
        self.line = redline.detect(screen_with(CountingBattle(bar)), Config().redline)
        self.drops = []  # (card, point, time)
        self.taps = []

        def tap(x, y):
            before = len(sim.deployed)
            sim.tap(x, y)
            self.taps.append((x, y, self.game.clock()))
            if len(sim.deployed) > before:
                self.drops.append((sim.selected, sim.deployed[-1][1], self.game.clock()))

        def screen(device):
            shown = screen_with(sim)
            if self.over():
                draw_button(shown, "buttons/return_home", 1400, 300)
            return shown

        def identify(shot, cards, known):
            at = {400 + i * 104: n for i, n in enumerate(names)}
            return {c: at[x] for c in cards for x in at if abs(c.left - x) < 20 and at[x]}

        def count(game, card, cfg):
            return next((c["count"] for i, c in enumerate(sim.cards)
                         if abs(c["left"] - card.left) < 20 and c["count"] and i not in unread), None)

        monkeypatch.setattr(roles, "pictures", lambda library: {"giant": [np.zeros((4, 4, 3), np.uint8)]})
        monkeypatch.setattr(roles, "identify", identify)
        monkeypatch.setattr(commander, "tell", identify)
        monkeypatch.setattr(attack, "read_count", count)
        monkeypatch.setattr(commander, "start_thread", start or (lambda work: work()))
        self.game, _ = make_game(screen, on_tap=tap)
        self.game.town_hall = 5
        self.ends_at = ends_at
        self.cfg = cfg
        attack.attack(self.game, cfg, for_stars=for_stars, war_map=for_stars and push, push=push)

    def over(self):
        first = self.drops[0][2] if self.drops else None
        if self.ends_at is not None and first is not None and self.game.clock() - first >= self.ends_at:
            return True
        return first is not None and self.game.clock() - self.drops[-1][2] > 40 and self.all_out()

    def all_out(self):
        return all(c["count"] == 0 for c in self.sim.cards)

    def times(self, card):
        return [t for c, _, t in self.drops if c == card]


def log_lines(tmp_path, what):
    file = tmp_path / commander.NAME
    lines = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []
    return [line for line in lines if line["what"] == what]


def follow(text):
    """A good model: a full plan, then the plan's next step when it's due."""
    if "strategy:" in text:
        return json.dumps({"strategy": 1, "side": 1, "waves": 2, "hero_walk": 1, "funnel": 1, "spells": 1, "why": "ok"})
    step = next(x for x in text.splitlines() if x.startswith("The plan's next step: "))
    if "due now" in step:
        wanted = step.removeprefix("The plan's next step: ").split(", due now")[0]
        for line in text.split("Orders possible now:\n")[1].splitlines():
            number, _, said = line.partition(". ")
            if said == wanted:
                return json.dumps({"order": int(number), "why": "due"})
    return '{"order": 1, "why": "nothing due"}'


# -- plan to finish ------------------------------------------------------------
def test_good_answers_plan_and_direct_the_battle(make_game, monkeypatch, ollama, tmp_path):
    ollama["say"] = follow
    b = Fought(make_game, monkeypatch, settings(url=ollama["url"]))
    assert b.all_out()
    [plan] = log_lines(tmp_path, "plan")
    assert plan["used"]["by"] == "ollama" and plan["used"]["waves"] == "tanks_first" and not plan["wrong"]
    assert max(b.times(0)) < min(b.times(1) + b.times(2))  # the Giants, then the rest behind them
    side = one_side([p for c, p, _ in b.drops if c in (0, 1, 2)], b.line)
    assert side == plan["used"]["side"]
    orders = log_lines(tmp_path, "order")
    assert orders and all(o["by"] == "ollama" and not o["wrong"] for o in orders)
    assert {o["used"].split()[0] for o in orders} >= {"wave", "heroes", "spell", "wait"}
    [result] = log_lines(tmp_path, "result")
    assert result["failures"] == 0 and result["mode"] == "war" and result["army"]["units"]["giant"] == 8


BAD = ["not json at all", "{}", '{"order": 99}', '{"order": "nw side"}', '{"order": true}', '{"order": [2]}', "[1, 2]",
       '{"strategy": 9, "side": 1, "waves": 1, "hero_walk": 1, "funnel": 1, "spells": 1}']


@pytest.mark.parametrize("said", BAD)
def test_bad_answers_still_deploy_everything(make_game, monkeypatch, ollama, tmp_path, said):
    ollama["say"] = lambda text: said
    b = Fought(make_game, monkeypatch, settings(url=ollama["url"]))
    assert b.all_out()
    [plan] = log_lines(tmp_path, "plan")
    assert plan["wrong"] and plan["used"]["by"] == "scorer"  # (the scorer's plan in its place)
    assert len(ollama["asked"]) == commander.MOST_FAILURES  # not asked again after the third
    assert log_lines(tmp_path, "result")[0]["failures"] == commander.MOST_FAILURES


@pytest.mark.parametrize("why", ["not running", "an error"])
def test_missing_answers_still_deploy_everything(make_game, monkeypatch, ollama, tmp_path, why):
    ollama["say"] = lambda text: None
    cfg = settings(url=ollama["url"] if why == "an error" else "http://127.0.0.1:9")
    b = Fought(make_game, monkeypatch, cfg)
    assert b.all_out()
    assert "missing" in log_lines(tmp_path, "plan")[0]["wrong"]
    assert max(t for _, _, t in b.drops) - b.drops[0][2] < 60  # no waiting about for it


def test_late_answers_are_dropped_and_never_carried_out(make_game, monkeypatch, ollama, tmp_path):
    ollama["say"] = follow
    waiting = []

    b = Fought(make_game, monkeypatch, settings(url=ollama["url"]), start=waiting.append)
    assert b.all_out() and len(waiting) == commander.MOST_FAILURES
    down = len(b.drops)
    for work in waiting:  # the answers come in now: nobody listens any more
        work()
    assert len(ollama["asked"]) == commander.MOST_FAILURES and len(b.drops) == down
    assert "late" in log_lines(tmp_path, "plan")[0]["wrong"]
    assert log_lines(tmp_path, "result")[0]["failures"] == commander.MOST_FAILURES


def test_an_answer_to_an_earlier_question_isnt_taken_for_this_one(make_game):
    game, _ = make_game(lambda d: np.zeros((920, 2000, 3), np.uint8))
    waiting = []
    asker = commander.Asker(game)
    real, commander.start_thread = commander.start_thread, waiting.append
    try:
        assert asker.ask(lambda: {"order": 1}, 3)[0] is None
        commander.start_thread = lambda work: (waiting[0](), work())
        assert asker.ask(lambda: {"order": 2}, 3)[0] == {"order": 2}
    finally:
        commander.start_thread = real


def test_a_model_that_only_waits_cant_hold_the_troops_back(make_game, monkeypatch, ollama):
    ollama["say"] = lambda text: follow(text) if "strategy:" in text else '{"order": 1}'
    b = Fought(make_game, monkeypatch, settings(url=ollama["url"]))
    assert b.all_out()
    first = b.drops[0][2]
    assert max(b.times(0) + b.times(1) + b.times(2) + b.times(3) + b.times(4)) - first < commander.TROOPS_BY + 15


def test_answers_that_go_bad_halfway(make_game, monkeypatch, ollama, tmp_path):
    asked = []

    def say(text):
        asked.append(text)
        return follow(text) if len(asked) < 5 else "nonsense"

    ollama["say"] = say
    b = Fought(make_game, monkeypatch, settings(url=ollama["url"]))
    assert b.all_out() and log_lines(tmp_path, "result")[0]["failures"] == commander.MOST_FAILURES
    assert len(b.times(0)) == 8 and len(b.times(1)) == 6 and len(b.times(2)) == 10  # none twice, none left


@pytest.mark.parametrize("how", ["plan", "full"])
@pytest.mark.parametrize("unread", [(), (0, 1, 2, 5, 6)], ids=["counts read", "counts unread"])
def test_the_scorer_needs_no_ollama(make_game, monkeypatch, tmp_path, how, unread):
    monkeypatch.setattr(ai, "_call", lambda *a: pytest.fail("Ollama was asked"))
    cfg = settings(how, by="scorer")
    cfg.ai.enabled = False
    b = Fought(make_game, monkeypatch, cfg, unread=unread)
    assert b.all_out() and log_lines(tmp_path, "result")[0]["failures"] == 0
    assert bool(log_lines(tmp_path, "order")) is (how == "full")
    rages = b.times(5)
    assert min(rages) > max(b.times(0))
    if not unread:
        assert rages[1] - rages[0] > 4  # one at a time, not both at once


@pytest.mark.parametrize("ends_at", [4, 9, 20])
def test_a_battle_that_ends_early_is_left_alone(make_game, monkeypatch, tmp_path, ends_at):
    b = Fought(make_game, monkeypatch, settings(by="scorer"), ends_at=ends_at)
    end = b.drops[0][2] + ends_at
    assert not [t for _, _, t in b.drops if t > end + 14]  # (a card being tapped out then is finished)
    assert log_lines(tmp_path, "result")


def test_4x_waits_until_nothing_is_left_to_order(make_game, monkeypatch):
    sped = []
    monkeypatch.setattr(attack, "speed_up", lambda game, cfg: sped.append(game.clock()) or False)
    b = Fought(make_game, monkeypatch, settings(by="scorer"))
    assert sped and min(sped) >= max(t for _, _, t in b.drops)


# -- the settings --------------------------------------------------------------
def test_off_asks_nobody_and_plays_the_same(make_game, monkeypatch, tmp_path):
    monkeypatch.setattr(commander, "_begin", lambda *a: pytest.fail("the commander looked"))
    cfg = settings("off")
    off = Fought(make_game, monkeypatch, cfg)
    assert off.all_out() and not log_lines(tmp_path, "plan") and not log_lines(tmp_path, "order")
    [line] = log_lines(tmp_path, "result")  # (how it was fought and went, for training later)
    assert line["commander"] is None and line["army"]["units"] == {"giant": 8, "wall_breaker": 6, "archer": 10}
    monkeypatch.setattr(commander, "begin", lambda *a: None)
    monkeypatch.setattr(commander, "note_bar", lambda *a: None)
    monkeypatch.setattr(commander, "finish", lambda *a: None)
    without = Fought(make_game, monkeypatch, settings("off"))
    assert off.taps == without.taps  # every tap, at the same moment, as with no commander at all


def test_suggest_only_writes_it_down(make_game, monkeypatch, ollama, tmp_path):
    ollama["say"] = follow
    off = Fought(make_game, monkeypatch, settings("off"))
    b = Fought(make_game, monkeypatch, settings("suggest", url=ollama["url"]))
    assert log_lines(tmp_path, "suggestion")[0]["answer"]["waves"] == 2 and not log_lines(tmp_path, "order")
    assert [(c, p) for c, p, _ in b.drops] == [(c, p) for c, p, _ in off.drops]


def test_each_kind_of_battle_has_its_switch():
    cfg = Config()
    assert cfg.ai.commander == "off" and cfg.ai.commander_by == "scorer"
    assert (cfg.ai.commander_war, cfg.ai.commander_ranked, cfg.ai.commander_farming) == (True, True, False)
    cfg.ai.commander = "full"
    assert [commander.wanted(cfg, m) for m in ("war", "ranked", "farming")] == ["full", "full", "off"]
    cfg.ai.commander_farming, cfg.ai.commander_war = True, False
    assert [commander.wanted(cfg, m) for m in ("war", "ranked", "farming")] == ["off", "full", "plan"]
    cfg.attack.league_bonus = True
    assert commander.wanted(cfg, "farming") == "off"
    cfg.ai.commander = "always"
    with pytest.raises(ValueError, match="ai.commander"):
        cfg.validate()


def test_one_farming_plan_serves_several_battles(make_game, monkeypatch, tmp_path):
    cfg = settings(by="scorer")
    cfg.ai.commander_farming = True
    names = ["barbarian", "wall_breaker", "archer", None, None, "rage_spell", "healing_spell"]
    b = Fought(make_game, monkeypatch, cfg, names=names, for_stars=False)
    assert b.all_out() and len(log_lines(tmp_path, "plan")) == 1 and not log_lines(tmp_path, "order")
    assert b.game.farm_plan["left"] == commander.FARM_REUSE - 1
    assert b.game.farm_plan["plan"].strategy == "TH3-6 Farming: Barch"
    b.game.farm_plan["left"] = 1
    for left in (0, commander.FARM_REUSE - 1):  # the last battle it serves, then a new plan
        b.sim.cards = CountingBattle(BAR).cards
        b.drops.clear()
        attack.attack(b.game, cfg)
        assert b.game.farm_plan["left"] == left
    assert len(log_lines(tmp_path, "plan")) == 2


def test_the_settings_are_never_changed(make_game, monkeypatch):
    cfg = settings(by="scorer")
    before = json.dumps(asdict(cfg), default=str)
    Fought(make_game, monkeypatch, cfg)
    assert json.dumps(asdict(cfg), default=str) == before


# -- what is offered -----------------------------------------------------------
def menus(units, heroes=(), spells=None, town_hall=9, mode="war", unknown=0, **base):
    army = commander.Army(units=units, spells=spells or {}, heroes=list(heroes), unknown=unknown)
    facts = {"sides": {"nw": {"points": 20, "air_defenses": None}}, "footprint": "unknown", "air_defenses": None,
             "ad_layout": "unknown", "castle_side": "unknown", **base}
    state = commander.plan_state(mode, town_hall, army, facts, [])
    return state, commander.plan_menus(state, Config().attack, commander.knowledge())


def test_only_strategies_the_army_can_play_are_offered():
    keys = lambda m: [c.key for c in m["strategy"]]  # noqa: E731
    assert keys(menus({"dragon": 10})[1]) == ["as set", "TH7-9 War: Mass Dragons"]
    assert keys(menus({"dragon": 10}, town_hall=15)[1]) == ["as set"]  # (not at that Town Hall)
    assert keys(menus({}, unknown=3)[1]) == ["as set"]  # cards not told apart are never guessed at
    assert keys(menus({"yeti": 9}, town_hall=16)[1]) == ["as set"]  # no Champion brought
    assert "TH16-19 War: Champion charge Yetis" in keys(menus({"yeti": 9}, ["royal_champion"], town_hall=16)[1])


def test_walks_funnels_and_split_waves_only_when_they_can_be_done():
    _, m = menus({"yeti": None})
    assert [len(m[k]) for k in ("hero_walk", "funnel", "waves", "spells")] == [1, 1, 1, 1]
    _, m = menus({"yeti": 8, "healer": 4, "archer": 6}, ["archer_queen"], {"earthquake_spell": 4})
    assert [c.key for c in m["hero_walk"]] == ["off", "queen"]
    assert [c.key for c in m["funnel"]] == ["off", "troops", "heroes"]
    assert [c.key for c in m["waves"]] == ["all", "tanks_first", "roles", "halves", "reserve"]


def test_what_isnt_known_is_said_to_be_unknown():
    state, m = menus({"giant": None}, unknown=2, town_hall=None)
    text = commander.plan_text(state, m, commander.knowledge())
    assert "Town Hall: unknown" in text and "giant x unknown" in text and "2 card(s) unknown" in text
    assert "Air Defenses found: unknown" in text


def test_every_strategy_the_knowledge_names_exists_and_every_source_too():
    data = json.loads(commander.KNOWLEDGE.read_text(encoding="utf-8"))
    for entry in data["armies"]:
        assert entry["strategy"] in ("", "TH* Farming: Barch") or strategies.named(entry["strategy"]), entry["name"]
        assert entry["sources"] and set(entry["sources"]) <= set(data["sources"])
        assert entry["mode"] == "farming" or entry["prefer"]["waves"] in commander.WAVE_TEXT
        assert entry["mode"] == "farming" or entry["prefer"]["spells"] in commander.SPELL_SHIFT
    assert all(s["date"] for s in data["sources"].values())
    assert commander.knowledge(commander.KNOWLEDGE.with_name("not there.json")) == []


def test_a_freeze_never_goes_where_the_army_stands():
    assert commander.ENTRY not in commander.SPELLS[roles.FREEZE][0] + commander.SPELLS[roles.ICE][0]


# -- the hand-made cases (tests/compare_commanders.py runs Ollama models over them too) --
def test_the_cases_are_sound():
    import commander_cases as cases

    assert len(cases.PLANS) + len(cases.ORDERS) >= 40
    assert len({c["name"] for c in cases.PLANS + cases.ORDERS}) == len(cases.PLANS) + len(cases.ORDERS)
    for c in cases.PLANS:
        for part, keys in [*c["good"].items(), *c["bad"].items()]:
            offered = {o.key for o in c["menus"][part]}
            assert set(c["good"].get(part, [])) & offered or part not in c["good"], c["name"]
            assert not set(keys) & set(c["bad"].get(part, [])) or keys is c["bad"][part], c["name"]
        assert "case" not in commander.plan_text(c["state"], c["menus"], commander.knowledge())
    for c in cases.ORDERS:
        offered = {o["key"] for o in c["options"]}
        assert c["good"] and set(c["good"]) <= offered and set(c["bad"]) <= offered, c["name"]
        assert not set(c["good"]) & set(c["bad"])
        assert "Orders possible now:" in commander.order_text(c["state"], c["options"])


def test_the_rules_do_well_on_the_cases_and_make_no_mistakes():
    import compare_commanders as compare

    plans, orders, _, wrong, notes = compare.run(commander.Scorer(commander.knowledge()))
    assert all(r[0] for r in plans + orders), notes
    assert not any(r[1] for r in plans + orders) and not any(wrong.values())
    assert max(r[2] for r in plans + orders) < 0.5  # at once


# -- battles before ------------------------------------------------------------
OLD = ["time", "mode", "stars", "damage", "push", "army", "note"]


def test_an_old_star_log_is_brought_up_to_date_with_its_lines_kept(tmp_path):
    from test_starlog import _game

    target = tmp_path / starlog.NAME
    with target.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([OLD, ["2026-11-20T10:00:00", "war", "2", "71", "nw", "air", "base 3, by hand"]])
    game = _game(push=["ne"], units=["dragon"], town_hall=9,
                 commander={"strategy": "as set", "waves": "all", "by": "scorer", "spells": "late"})
    starlog.record(game, Config(), "war", note="base 4")
    starlog.record(game, Config(), "ranked")
    with target.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [r["note"] for r in rows] == ["base 3, by hand", "base 4", ""] and rows[0]["damage"] == "71"
    assert rows[0]["units"] == "" and rows[1]["units"] == "dragon" and rows[1]["commander"] == "scorer"
    assert not any(None in r for r in rows) and set(starlog.FIELDS) <= set(rows[0])
    assert [p.name for p in tmp_path.glob("*.new")] == []


def test_similar_battles_are_found_and_count(tmp_path):
    with (tmp_path / starlog.NAME).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, starlog.FIELDS)
        w.writeheader()
        for units, level, stars, waves in (("dragon", 9, 3, "halves"),) * 6 + (("dragon", 9, 1, "all"),) * 6 + (
                ("giant+archer", 9, 0, "halves"), ("dragon", 14, 0, "halves")):
            w.writerow({"units": units, "town_hall": level, "stars": stars, "damage": 60, "waves": waves})
    army = commander.Army(units={"dragon": 10})
    past = commander.similar(Config(), army, 9)
    assert len(past) == 12
    state, m = menus({"dragon": 10})
    pick = lambda p: m["waves"][commander.score_plan({**state, "past": p}, m, commander.knowledge(),  # noqa: E731
                                                     Config().attack)["waves"] - 1].key
    assert pick([]) == "all" and pick(past) == "halves"


def test_an_old_result_isnt_taken_for_this_battles(make_game, monkeypatch, tmp_path):
    game, _ = make_game(lambda d: np.zeros((920, 2000, 3), np.uint8))
    game.last_result = before = Result(3, 100)
    commander.finish(game, Config(), "war", None, before, None)
    game.last_result = Result(1, 55)
    commander.finish(game, Config(), "war", None, before, None)
    assert [r["stars"] for r in log_lines(tmp_path, "result")] == [None, 1]

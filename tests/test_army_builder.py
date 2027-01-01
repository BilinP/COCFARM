"""Tests for the pure helpers backing ArmyBuilderDialog."""

import pytest

from farmbot import army


BARBARIAN = 4000000  # 1 space
ARCHER = 4000001     # 1 space
GIANT = 4000003      # 5 space
LIGHTNING = 26000000 # 1 space

@pytest.fixture(scope="module")
def app():
    from farmbot.gui import create_app

    return create_app()


def test_catalog_contains_troops_spells_and_siege():
    rows = army.catalog()
    kinds = {k for _, _, k, _ in rows}
    assert {"troop", "spell", "siege"} <= kinds
    assert all(h > 0 for _, _, _, h in rows)


def test_used_space_groups_by_kind():
    entries = [
        {"id": GIANT, "count": 4},
        {"id": ARCHER, "count": 10},
        {"id": LIGHTNING, "count": 3},
    ]
    assert army.used_space(entries) == {"troop": 30, "spell": 3, "siege": 0}


def test_scale_to_space_scales_up_and_down():
    base = [{"id": GIANT, "count": 4}, {"id": ARCHER, "count": 20}]  # 40 troop space
    up = army.scale_to_space(base, {"troop": 80})
    assert army.used_space(up)["troop"] == 80
    down = army.scale_to_space(base, {"troop": 20})
    assert army.used_space(down)["troop"] == 20


def test_fill_remaining_adds_fitting_units():
    base = [{"id": GIANT, "count": 2}]  # 10 troop space
    filled = army.fill_remaining(base, ARCHER, {"troop": 25})
    assert army.used_space(filled)["troop"] == 25
    by_id = {e["id"]: e["count"] for e in filled}
    assert by_id[GIANT] == 2
    assert by_id[ARCHER] == 15


def test_scaling_keeps_to_the_space_and_drops_what_cant_fit():
    mixed = [{"id": GIANT, "count": 3}, {"id": ARCHER, "count": 7}, {"id": LIGHTNING, "count": 2}]
    for troop in (0, 1, 4, 5, 9, 37, 300):
        out = army.scale_to_space(mixed, {"troop": troop, "spell": 11})
        used = army.used_space(out)
        assert used["troop"] == troop and used["spell"] == 11
    assert army.scale_to_space([], {"troop": 300}) == []


def test_the_builder_window_counts_clicks_and_the_army_is_kept_in_the_list(app, tmp_path, monkeypatch):
    from farmbot import gui
    from farmbot.config import load_config

    window = gui.FarmbotWindow(str(tmp_path / "farmbot.toml"))
    try:
        window.show_page("Home village", "attacking")
        window.build_all_pages()
        window.config.attack.recipe = "Old one"

        def build(dialog):
            dialog._space_boxes["troop"].setText("20")
            dialog._step(GIANT, 1), dialog._step(GIANT, 5), dialog._step(GIANT, -3)
            dialog.fill_choice.setCurrentIndex(dialog._fill_ids.index(ARCHER))
            dialog._fill()
            dialog._space_boxes["troop"].setText("")  # (being typed: no crash)
            dialog.search_box.setText("giant")
            dialog.result_army = dialog._current_list()
            return True

        monkeypatch.setattr(gui.ArmyBuilderDialog, "exec", build)
        window._edit_army()
        window._flush_save()
        attack = load_config(tmp_path / "farmbot.toml").attack
        assert {e["id"]: e["count"] for e in attack.army} == {GIANT: 3, ARCHER: 5}
        assert attack.recipe == ""  # (one or the other)
        assert window._armies()["armies"][attack.army_name] == attack.army
    finally:
        window.close()


def test_the_picked_tiles_style_sheet_is_understood(app, capfd):
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtGui import QPixmap

    from farmbot.guiparts.dialogs import _UnitTile

    said = []
    was = qInstallMessageHandler(lambda kind, where, text: said.append(text))
    try:
        tile = _UnitTile(GIANT, "Giant", 5, QPixmap(10, 10), lambda unit, by: None)
        tile.set_count(3)
        tile.show()
        app.processEvents()
        tile.close()
    finally:
        qInstallMessageHandler(was)
    assert not [line for line in said if "parse" in line]

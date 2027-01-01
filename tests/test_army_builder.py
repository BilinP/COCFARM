"""Tests for the pure helpers backing ArmyBuilderDialog."""

from farmbot import army


BARBARIAN = 4000000  # 1 space
ARCHER = 4000001     # 1 space
GIANT = 4000003      # 5 space
LIGHTNING = 26000000 # 1 space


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

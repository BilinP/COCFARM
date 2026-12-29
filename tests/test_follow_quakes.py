"""The army goes in behind the heroes and Earthquakes: a side that seems to refuse it is
tried again, then the spots the heroes went down on, before any other side (MuMu, 27 Dec
2026, 37 Valkyries: 2 of 3 battles sent them to the other sides)."""

from __future__ import annotations

from farmbot.attackparts.points import DeployPoints

EDGES = {"ne": [(700, 200), (710, 210)], "nw": [(200, 200)], "sw": [(200, 700)], "se": [(700, 700)]}


def _points():
    return DeployPoints(EDGES, ["ne"], spare=["nw", "sw", "se"])


def test_one_miss_after_landing_keeps_the_side():
    points = _points()
    points.landed("ne")
    assert points.again("ne") and points.live == ["ne"]
    points.landed("ne")
    assert points.again("ne")  # (a later miss is forgiven too)
    assert not points.again("ne")  # two in a row isn't


def test_nothing_landed_yet_is_no_slip():
    assert not _points().again("ne")


def test_the_army_goes_where_the_heroes_landed():
    points = _points()
    assert not points.rally("ne")  # (no hero out)
    points.proven = [(760, 150), (720, 190)]
    assert points.rally("ne")
    assert {next(points) for _ in range(6)} == {(720, 190)}  # the nearest to the way in
    assert points.rally("ne") and next(points) == (760, 150)  # refused there too: the other one
    assert not points.rally("ne") and points.live == ["ne"]


def test_round_the_base_nothing_changes():
    points = DeployPoints(EDGES, list(EDGES))
    points.landed("ne")
    points.proven = [(1, 1)]
    assert not points.again("ne") and not points.rally("ne")


def test_the_other_sides_come_last():
    points = _points()
    points.landed("ne")
    assert points.again("ne") and not points.again("ne") and not points.rally("ne")
    assert points.refused("ne") and set(points.live) == set(EDGES)


def test_a_miss_after_a_batch_that_mostly_went_nowhere_is_a_refusal():
    points = _points()
    points.landed("ne")
    points.went("ne", [(700, 200)] * 6, 1)  # (the spot is on the red line's edge)
    assert not points.again("ne")
    points.landed("ne")
    points.went("ne", [(700, 200)] * 6, 5)
    assert points.again("ne")

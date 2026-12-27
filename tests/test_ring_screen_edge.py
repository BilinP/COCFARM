"""The building ring is cut off where a base runs up to the top of the
screen: the cut is the screen's edge, not a place to send troops (or the
Grand Warden) to."""
import numpy as np

from farmbot import deployzone
from farmbot.config import ZoneConfig


def test_no_ring_points_on_the_screen_s_edge():
    screen = np.zeros((720, 1280, 3), np.uint8)
    hull = np.array([[[640, 10]], [[1000, 360]], [[640, 600]], [[280, 360]]], np.int32)  # near the top
    cfg = ZoneConfig(exclude=[], step_px=4)
    ring = deployzone._ring(screen, hull, 40, cfg, None, 0.0)
    points = [p for pts in ring.sides.values() for p in pts]
    assert points
    assert all(y >= deployzone.EDGE and x >= deployzone.EDGE for x, y in points)
    assert all(y < 720 - deployzone.EDGE and x < 1280 - deployzone.EDGE for x, y in points)


def test_growing_an_outline_gives_what_opencvs_dilate_does():
    import cv2

    rng = np.random.default_rng(3)
    for w, h in ((1177, 920), (860, 672), (2000, 920)) * 8:
        # (some run off the screen, some are a sliver or a point)
        points = rng.random((int(rng.integers(1, 30)), 1, 2)) * (w, h) * rng.uniform(0, 1.2) + rng.uniform(-60, 300, 2)
        filled = np.zeros((h, w), np.uint8)
        cv2.fillPoly(filled, [cv2.convexHull(points.astype(np.int32))], 255)
        k = 2 * int(rng.integers(0, 60)) + 1
        slow = cv2.dilate(filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        assert np.array_equal(deployzone._grown(filled, k), slow)
    dented = np.zeros((300, 300), np.uint8)
    dented[50:200, 50:80] = dented[50:200, 150:180] = dented[180:200, 50:180] = 255
    slow = cv2.dilate(dented, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
    assert np.array_equal(deployzone._grown(dented, 31), slow)

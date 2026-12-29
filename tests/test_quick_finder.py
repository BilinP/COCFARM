"""The picture finder's shortcuts find what a full look finds."""

import cv2
import numpy as np
import pytest

from conftest import REPO_TEMPLATES

from farmbot import vision
from farmbot.vision import TemplateLibrary, Vision, _resized, match_template


def _picture(seed: int, h: int, w: int) -> np.ndarray:
    """A button-like picture: soft shapes, not noise."""
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 256, (max(h // 6, 2), max(w // 6, 2), 3), np.uint8)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def _screen(seed: int = 1) -> np.ndarray:
    return _picture(seed, 460, 820)


def _put(screen: np.ndarray, picture: np.ndarray, x: int, y: int) -> None:
    h, w = picture.shape[:2]
    screen[y:y + h, x:x + w] = picture


@pytest.mark.parametrize("x, y", [(101, 77), (102, 78), (103, 79), (100, 76), (0, 0), (820 - 90, 460 - 36)])
def test_a_picture_is_found_wherever_it_sits(x, y):
    picture, screen = _picture(5, 36, 90), _screen()
    _put(screen, picture, x, y)
    found = match_template(screen, picture, 0.85)
    assert [(m.x, m.y) for m in found] == [(x + 45, y + 18)]
    assert found[0].score == pytest.approx(1.0, abs=1e-3)


def test_a_picture_that_is_not_there_costs_no_look_at_half_size(monkeypatch):
    looked = []
    real = cv2.matchTemplate

    def match(area, template, *rest):
        looked.append(area.shape[0] * area.shape[1])
        return real(area, template, *rest)

    monkeypatch.setattr(vision.cv2, "matchTemplate", match)
    assert match_template(_screen(), _picture(5, 36, 90), 0.85) == []
    assert max(looked) <= (460 // 4) * (820 // 4)


@pytest.mark.parametrize("scale", [0.91, 0.93, 0.95])
def test_a_size_never_seen_is_found_without_trying_sizes_over_the_whole_screen(monkeypatch, tmp_path, scale):
    picture, screen = _picture(5, 40, 120), _screen()
    (tmp_path / "buttons").mkdir()
    cv2.imwrite(str(tmp_path / "buttons" / "go.png"), picture)
    _put(screen, _resized(picture, scale), 300, 200)
    areas = []
    real = vision.best_scale
    monkeypatch.setattr(vision, "best_scale",
                        lambda s, t, sizes, region=None: areas.append(region) or real(s, t, sizes, region))
    looker = Vision(TemplateLibrary(tmp_path))
    looker.window_scale = 0.93
    found = looker.find_all(screen, "buttons/go")
    assert len(found) == 1 and abs(found[0].x - 356) <= 2 and abs(found[0].y - 219) <= 2
    assert None not in areas


def test_a_picture_taken_again_is_noticed(monkeypatch, tmp_path):
    now = [100.0]
    monkeypatch.setattr(vision.time, "monotonic", lambda: now[0])
    library = Vision(TemplateLibrary(tmp_path)).library
    assert not library.has("go")
    cv2.imwrite(str(tmp_path / "go.png"), _picture(1, 20, 20))
    now[0] += TemplateLibrary.RECHECK
    assert library.has("go") and library.get("go")[0][1].shape == (20, 20, 3)
    cv2.imwrite(str(tmp_path / "go.png"), _picture(2, 30, 44))
    now[0] += TemplateLibrary.RECHECK
    assert library.get("go")[0][1].shape == (30, 44, 3)


def test_the_list_handed_out_is_the_callers_own(tmp_path):
    cv2.imwrite(str(tmp_path / "go.png"), _picture(1, 20, 20))
    library = TemplateLibrary(tmp_path)
    library.get("go").clear()
    assert len(library.get("go")) == 1


@pytest.mark.parametrize("x", [100, 101, 102, 103])
@pytest.mark.parametrize("y", [60, 61, 62, 63])
def test_a_picture_of_fine_detail_is_found_wherever_it_sits(x, y):
    # (at quarter size it blurs away: it's looked for at half size instead)
    dots = np.random.default_rng(3).integers(0, 256, (14, 20, 3), np.uint8)
    picture, screen = cv2.resize(dots, (60, 42), interpolation=cv2.INTER_NEAREST), _screen()
    _put(screen, picture, x, y)
    assert [(m.x, m.y) for m in match_template(screen, picture, 0.8)] == [(x + 30, y + 21)]


@pytest.mark.parametrize("dx", range(4))
@pytest.mark.parametrize("dy", range(4))
def test_a_finely_drawn_picture_partly_covered_is_still_found(dx, dy):
    """The Super Wizard Tower keeps two thirds of itself at quarter size: with the same bar there as for a
    button, those with something in front of them were missed."""
    library = TemplateLibrary(REPO_TEMPLATES)
    picture = library.get("buildings/super_wizard_tower")[0][1]
    h, w = picture.shape[:2]
    screen = _screen(3)
    spots = [(60 + 90 * i + dx, 40 + 110 * j + dy) for i in range(8) for j in range(3)]
    for n, (x, y) in enumerate(spots):
        there = picture.copy()
        cover = _picture(100 + n, h // 5, w // 3)
        cy, cx = (n * 7) % (h - h // 5), (n * 5) % (w - w // 3)
        there[cy:cy + h // 5, cx:cx + w // 3] = cover
        _put(screen, there, x, y)
    whole = cv2.matchTemplate(screen, picture, cv2.TM_CCOEFF_NORMED)
    should = {(x + w // 2, y + h // 2) for x, y in spots if whole[y, x] >= 0.8}
    assert len(should) >= 5
    assert {(m.x, m.y) for m in match_template(screen, picture, 0.8)} == should


@pytest.mark.parametrize("size", [0.85, 1.12, 1.3, 1.41])
def test_the_size_that_passes_is_the_one_a_full_look_at_every_size_gives(size):
    picture, screen = _picture(5, 40, 120), _screen()
    _put(screen, _resized(picture, size), 301, 203)
    sizes = [1.3, 1.2, 1.1, 1.4, 0.85]
    full = vision.best_scale(screen, picture, sizes)
    quick = vision.passing_scale(screen, picture, sizes, None, 0.85)
    assert quick[0] == full[0] and quick[1] == pytest.approx(full[1], abs=1e-3)
    assert vision.passing_scale(_screen(2), picture, sizes, None, 0.85) == (1.0, 0.0)


def test_a_loose_match_bar_gets_the_best_size_of_the_whole_screen():
    # (at a loose bar more than one size passes: the first to do so near the best places isn't always the best)
    rng = np.random.default_rng(5)
    for _ in range(6):
        screen = cv2.GaussianBlur(rng.integers(0, 256, (300, 400, 3), np.uint8), (0, 0), 3)
        picture = cv2.GaussianBlur(rng.integers(0, 256, (18, 20, 3), np.uint8), (0, 0), 3)
        finder = Vision(TemplateLibrary("nowhere"))
        finder.window_scale = 0.95
        near = match_template(screen, picture, 0.2)
        assert finder._fine_size(screen, picture, 0.3, None, near) == vision.best_scale(screen, picture, [1.0, 0.95])

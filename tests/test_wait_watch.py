"""A battle's wait lasts as long as asked, its looks for popups included (seen live 27 Dec at a phone's
size: 3.0 s asked, 6.8 s waited, each look 0.6 s)."""
import threading

import pytest

from farmbot.game import WATCH_EVERY, Game


def waiting(look_takes, seconds, ticking=True):
    now, looks = [0.0], []
    game = Game.__new__(Game)
    game.stop_event, game.hands_off = threading.Event(), None
    game.clock = lambda: now[0]
    slept = []

    def sleep(s):
        slept.append(s)
        if ticking:
            now[0] += s

    def look():
        looks.append(now[0])
        if ticking:
            now[0] += look_takes
    game._sleep, game.during_wait = sleep, look
    game.wait(seconds, exact=True)
    return now[0], looks, sum(slept)


def test_slow_looks_are_part_of_the_wait():
    took, looks, _ = waiting(0.6, 3.0)
    assert 3.0 <= took <= 3.0 + 0.6
    assert len(looks) >= 2  # still watching all through


@pytest.mark.parametrize("seconds", [0.3, 0.7, 1.04, 3.0, 8.0])
@pytest.mark.parametrize("look", [0.0, 0.05, 0.4, 2.0])
def test_never_shorter_than_asked(seconds, look):
    took, _, _ = waiting(look, seconds)
    assert took >= seconds - 1e-9
    assert took <= seconds + look + 1e-9


def test_quick_looks_as_often_as_before():
    _, looks, slept = waiting(0.0, 3.2)
    assert len(looks) == int(3.2 // WATCH_EVERY)
    assert slept == pytest.approx(3.2)


def test_a_clock_that_stands_still_still_ends():
    _, looks, slept = waiting(0.6, 3.2, ticking=False)
    assert len(looks) == int(3.2 // WATCH_EVERY) and slept == pytest.approx(3.2)

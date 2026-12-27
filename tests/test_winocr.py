"""Windows' OCR asked straight from here reads what the PowerShell scripts read."""

import sys

import cv2
import numpy as np
import pytest

from farmbot import accounts, redact, winocr

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own OCR")


def _page() -> np.ndarray:
    page = np.full((260, 620, 3), 245, np.uint8)
    for y, words in ((60, "Return Home 1250"), (130, "Clan War League"), (210, "Request troops 45")):
        cv2.putText(page, words, (30, y), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (20, 20, 20), 3, cv2.LINE_AA)
    return page


def _with_scripts(monkeypatch, read):
    with monkeypatch.context() as patch:
        patch.setattr(winocr, "look", lambda *_: None)
        return read()


@windows
def test_it_reads_what_the_scripts_read(monkeypatch):
    page = _page()
    assert "Return Home" in accounts.read_text(page)
    assert len(accounts.read_lines(page, 1.5)) == 3
    for read in (lambda: accounts.read_text(page), lambda: accounts.read_lines(page, 1.5),
                 lambda: redact.read_text(page, 1.5)):
        assert read() == _with_scripts(monkeypatch, read)


@windows
def test_an_empty_picture_has_no_text():
    empty = np.full((80, 200, 3), 90, np.uint8)
    assert winocr.look(empty) == ("", [])
    assert accounts.read_lines(empty) == [] and redact.read_text(empty, 1.0) == []


def test_a_failure_leaves_it_to_the_scripts_and_three_for_good(monkeypatch):
    tries = []

    def fail(*_):
        tries.append(1)
        raise OSError("no OCR here")

    monkeypatch.setattr(winocr.sys, "platform", "win32")
    monkeypatch.setattr(winocr, "_look", fail)
    monkeypatch.setattr(winocr, "_failures", 0)
    assert [winocr.look(_page()) for _ in range(5)] == [None] * 5
    assert len(tries) == 3


def test_windows_runtime_is_turned_on_once_and_never_off(monkeypatch):
    """Turned off after a reading, it was gone some 25 s later, with what Qt keeps of it: COCFARM crashed when
    Qt next asked for the PC's language. (Too slow to wait for here, so the calls themselves are checked.)"""
    import threading

    class Runtime:
        calls: list[str] = []

        def __getattr__(self, name):
            def call(*_args):
                self.calls.append(name)
                return 0
            call.argtypes = call.restype = None
            setattr(self, name, call)
            return call

    runtime = Runtime()
    monkeypatch.setattr(winocr, "_started", (threading.Lock(), []))
    monkeypatch.setattr(winocr.ctypes, "WinDLL", lambda _name: runtime, raising=False)
    for _ in range(3):
        with winocr._Read():
            pass
    assert runtime.calls == ["CoIncrementMTAUsage"]

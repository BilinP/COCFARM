"""Windows' own OCR (Windows 10 and later), asked from here.

``ocr.ps1`` and ``ocr_lines.ps1`` ask it from PowerShell, which takes about a
second to start for each picture and as much memory as the bot; this makes
the same calls on the same engine through ctypes, in a few hundredths. The
scripts are still what is used when this can't (:func:`look` gives None).

A Windows Runtime object is a pointer to a table of functions: ``_call``
calls the one at a place in it. The places are fixed by Windows (they are the
interface's number, its ``_GUID``), in the order Microsoft's headers list
them (windows.media.ocr.idl, windows.graphics.imaging.idl).
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
import uuid

import cv2
import numpy as np

log = logging.getLogger(__name__)

Line = tuple[int, int, int, int, str]  # x, y, w, h, text

_QUERY, _RELEASE = 0, 2  # every object's own
_BGRA8, _PREMULTIPLIED = 87, 0  # BitmapPixelFormat, BitmapAlphaMode: what the scripts' decoder gives
_DONE, _RUNNING = 1, 0  # AsyncStatus
_ASYNC_INFO = "00000036-0000-0000-C000-000000000046"
_FACTORIES = {
    "Windows.Media.Ocr.OcrEngine": "5BFFA85A-3384-3540-9940-699120D428A8",
    "Windows.Graphics.Imaging.SoftwareBitmap": "DF0385DB-672F-4A9D-806E-C2442F343E86",
    "Windows.Security.Cryptography.CryptographicBuffer": "320B7E22-3CB0-4CDF-8663-1D28910065EB",
}

_GIVE_UP = 3  # failures in a row: the scripts from then on
_failures = 0


class _Box(ctypes.Structure):
    _fields_ = [(name, ctypes.c_float) for name in ("x", "y", "w", "h")]


def _guid(text: str):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _call(thing: ctypes.c_void_p, place: int, *args) -> None:
    """The function at ``place`` in ``thing``'s table. Raises OSError if it fails."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
    function = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[place])
    result = function(thing, *args)
    if result < 0:
        raise OSError(f"Windows' OCR: call {place} failed ({result & 0xFFFFFFFF:#010x})")


_started = threading.Lock(), []


def _start(runtime) -> None:
    """Windows' runtime on for every thread, once and until COCFARM closes. Shut down after a reading, it
    took with it what Qt keeps of it (to ask for Windows' languages), and the next time Qt asked, COCFARM crashed."""
    lock, on = _started
    with lock:
        if not on:
            cookie = ctypes.c_void_p()
            if runtime.CoIncrementMTAUsage(ctypes.byref(cookie)) < 0:
                raise OSError("Windows' OCR: its runtime didn't start")
            on.append(cookie)


class _Read:
    """One reading: everything Windows hands over during it is let go of at its end."""

    def __init__(self) -> None:
        self.runtime = ctypes.WinDLL("combase")
        self.runtime.WindowsGetStringRawBuffer.restype = ctypes.c_void_p
        self.runtime.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.runtime.WindowsDeleteString.argtypes = [ctypes.c_void_p]
        self.held: list[ctypes.c_void_p] = []

    def __enter__(self) -> _Read:
        _start(self.runtime)
        return self

    def __exit__(self, *_exc) -> None:
        for thing in reversed(self.held):
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[_RELEASE])(thing)

    def get(self, thing: ctypes.c_void_p, place: int, *args) -> ctypes.c_void_p:
        """The object the function at ``place`` gives."""
        out = ctypes.c_void_p()
        _call(thing, place, *args, ctypes.byref(out))
        if not out:
            raise OSError("Windows' OCR: nothing given (no language it reads?)")
        self.held.append(out)
        return out

    def number(self, thing: ctypes.c_void_p, place: int) -> int:
        out = ctypes.c_uint32()
        _call(thing, place, ctypes.byref(out))
        return out.value

    def text(self, thing: ctypes.c_void_p, place: int) -> str:
        string, length = ctypes.c_void_p(), ctypes.c_uint32()
        _call(thing, place, ctypes.byref(string))
        try:
            at = self.runtime.WindowsGetStringRawBuffer(string, ctypes.byref(length))
            # (as UTF-16: a letter beyond the first 65,536 is two of its units)
            return ctypes.string_at(at, length.value * 2).decode("utf-16-le", "replace") if length.value else ""
        finally:
            self.runtime.WindowsDeleteString(string)

    def factory(self, name: str) -> ctypes.c_void_p:
        string, out = ctypes.c_void_p(), ctypes.c_void_p()
        if self.runtime.WindowsCreateString(ctypes.c_wchar_p(name), len(name), ctypes.byref(string)) < 0:
            raise OSError("Windows' OCR: no string")
        try:
            result = self.runtime.RoGetActivationFactory(string, _guid(_FACTORIES[name]), ctypes.byref(out))
        finally:
            self.runtime.WindowsDeleteString(string)
        if result < 0:
            raise OSError(f"Windows' OCR: no {name} ({result & 0xFFFFFFFF:#010x})")
        self.held.append(out)
        return out

    def finished(self, operation: ctypes.c_void_p, deadline: float) -> ctypes.c_void_p:
        """What ``operation`` gives once it's done."""
        info = self.get(operation, _QUERY, _guid(_ASYNC_INFO))
        while (status := self.number(info, 7)) == _RUNNING:
            if time.monotonic() > deadline:
                raise OSError("Windows' OCR: took too long")
            time.sleep(0.002)
        if status != _DONE:
            raise OSError(f"Windows' OCR: failed (status {status})")
        return self.get(operation, 8)

    def result(self, picture: np.ndarray, deadline: float) -> ctypes.c_void_p:
        pixels = cv2.cvtColor(picture, cv2.COLOR_GRAY2BGRA if picture.ndim == 2 else cv2.COLOR_BGR2BGRA)
        h, w = pixels.shape[:2]
        buffer = self.get(self.factory("Windows.Security.Cryptography.CryptographicBuffer"), 9,
                          ctypes.c_uint32(pixels.nbytes), ctypes.c_void_p(pixels.ctypes.data))
        bitmap = self.get(self.factory("Windows.Graphics.Imaging.SoftwareBitmap"), 10, buffer, ctypes.c_int(_BGRA8),
                          ctypes.c_int(w), ctypes.c_int(h), ctypes.c_int(_PREMULTIPLIED))
        engine = self.get(self.factory("Windows.Media.Ocr.OcrEngine"), 10)
        return self.finished(self.get(engine, 6, bitmap), deadline)


def _items(read: _Read, things: ctypes.c_void_p) -> list[ctypes.c_void_p]:
    return [read.get(things, 6, ctypes.c_uint32(i)) for i in range(read.number(things, 7))]


def _look(picture: np.ndarray, timeout: float) -> tuple[str, list[Line]]:
    with _Read() as read:
        result = read.result(picture, time.monotonic() + timeout)
        found = []
        for line in _items(read, read.get(result, 6)):
            boxes = []
            for word in _items(read, read.get(line, 6)):
                box = _Box()
                _call(word, 6, ctypes.byref(box))
                boxes.append(box)
            if boxes:
                left, top = min(b.x for b in boxes), min(b.y for b in boxes)
                right, bottom = max(b.x + b.w for b in boxes), max(b.y + b.h for b in boxes)
                found.append((round(left), round(top), round(right - left), round(bottom - top), read.text(line, 7)))
        return read.text(result, 8), found


def look(picture: np.ndarray, timeout: float = 30.0) -> tuple[str, list[Line]] | None:
    """All the text in ``picture``, and its lines, each with where it is
    (px); or None if it couldn't be asked from here."""
    global _failures
    if _failures >= _GIVE_UP or sys.platform != "win32":
        return None
    out: list = []

    def run() -> None:
        try:
            out.append(_look(np.ascontiguousarray(picture), timeout))
        except Exception as exc:  # (whatever it is, the scripts can still read it)
            out.append(exc)

    # On a thread of its own: the window's is set up for its drawing, in a way that can't wait for an answer.
    worker = threading.Thread(target=run, name="farmbot-ocr", daemon=True)
    worker.start()
    worker.join(timeout + 5)
    if out and not isinstance(out[0], Exception):
        _failures = 0
        return out[0]
    _failures += 1
    log.info("Reading text through PowerShell: %s", out[0] if out else "no answer")
    return None

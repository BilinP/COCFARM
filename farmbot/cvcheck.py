"""The OpenCV COCFARM needs, and a check that it's there.

The Windows release ships a trimmed OpenCV (packaging/opencv_build.py): only
the modules and image formats COCFARM uses. :data:`NAMES` is every ``cv2.``
name COCFARM's code uses (tests/test_opencv_build.py keeps it in step with
the code), and :func:`missing` checks they're there and the parts that a
name alone can't show (image formats, ORB, the affine fit) work. The exe's
self-test runs it, so a release whose OpenCV lacks something fails to build.
"""

from __future__ import annotations

NAMES = (
    "BFMatcher", "BORDER_CONSTANT", "BORDER_REPLICATE", "CC_STAT_AREA", "CC_STAT_HEIGHT", "CC_STAT_LEFT",
    "CC_STAT_TOP", "CC_STAT_WIDTH", "CHAIN_APPROX_NONE", "CHAIN_APPROX_SIMPLE", "COLOR_BGR2BGRA", "COLOR_BGR2GRAY",
    "COLOR_BGR2HSV", "COLOR_GRAY2BGR", "COLOR_GRAY2BGRA", "COLOR_RGBA2BGR", "CV_32F", "FONT_HERSHEY_SIMPLEX", "GaussianBlur", "IMREAD_COLOR",
    "IMREAD_GRAYSCALE", "IMREAD_UNCHANGED", "IMWRITE_WEBP_QUALITY", "INTER_AREA", "INTER_CUBIC", "INTER_LINEAR",
    "INTER_NEAREST", "MARKER_CROSS", "MARKER_TILTED_CROSS", "MORPH_CLOSE", "MORPH_ELLIPSE", "MORPH_OPEN",
    "MORPH_RECT", "NORM_HAMMING", "NORM_MINMAX", "ORB_create", "RANSAC", "RETR_CCOMP", "RETR_EXTERNAL", "Sobel",
    "TM_CCOEFF_NORMED", "TM_CCORR", "absdiff", "blur", "boundingRect", "circle", "connectedComponentsWithStats",
    "contourArea", "convertScaleAbs", "convexHull", "copyMakeBorder", "countNonZero", "createCLAHE",
    "createHanningWindow", "cvtColor", "dilate", "drawMarker", "erode", "error", "estimateAffinePartial2D",
    "fillConvexPoly", "fillPoly", "filter2D", "findContours", "findNonZero", "getStructuringElement", "imdecode",
    "imencode", "imwrite", "inRange", "line", "matchTemplate", "max", "medianBlur", "merge", "minMaxLoc",
    "moments", "morphologyEx", "normalize", "phaseCorrelate", "pointPolygonTest", "putText", "rectangle", "resize",
    "setNumThreads", "split", "subtract",
)
FORMATS = (".png", ".jpg", ".webp")  # read and written: screenshots, pictures, error shots


def missing() -> list[str]:
    """What COCFARM needs that this OpenCV lacks (empty: all there)."""
    import random

    import cv2
    import numpy as np

    gone = [name for name in NAMES if not hasattr(cv2, name)]
    if gone:
        return gone
    rng = random.Random(1)  # (numpy's own isn't in the app)
    image = np.frombuffer(rng.randbytes(96 * 96 * 3), np.uint8).reshape(96, 96, 3)
    for suffix in FORMATS:
        try:
            ok, data = cv2.imencode(suffix, image)
            back = cv2.imdecode(data, cv2.IMREAD_COLOR) if ok else None
        except cv2.error:
            back = None
        if back is None or back.shape != image.shape:
            gone.append(f"{suffix} images")
    try:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        found = cv2.matchTemplate(gray, gray[20:40, 20:40], cv2.TM_CCOEFF_NORMED)
        if cv2.minMaxLoc(found)[3] != (20, 20):
            gone.append("matchTemplate")
        cv2.ORB_create(100).detectAndCompute(gray, None)
        points = np.float32([[rng.uniform(0, 90), rng.uniform(0, 90)] for _ in range(10)])
        fit, _ = cv2.estimateAffinePartial2D(points, points + 3, method=cv2.RANSAC)
        if fit is None or not np.allclose(fit[:, 2], 3, atol=.1):
            gone.append("estimateAffinePartial2D")
    except cv2.error as exc:
        gone.append(f"OpenCV failed: {exc}")
    return gone


def failing() -> list[str]:
    """What goes wrong as the detectors look at a drawn base (empty: nothing). A part of numpy or Python left out of the
    exe may be missed only here: loading COCFARM doesn't need it, looking at a base does."""
    import math
    import random

    import cv2
    import numpy as np

    from farmbot import armybar, bubbles, deployzone, lootspots, redline
    from farmbot.config import BarConfig, RedLineConfig, ZoneConfig
    from farmbot.gameparts import views
    from farmbot.tasks import capital

    screen = np.full((920, 1177, 3), (60, 150, 60), np.uint8)
    corners = [(588, 90), (1080, 400), (588, 710), (96, 400)]
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        dots = int(math.hypot(x2 - x1, y2 - y1) // 14)
        for k in range(dots + 1):
            cv2.circle(screen, (round(x1 + (x2 - x1) * k / dots), round(y1 + (y2 - y1) * k / dots)), 3, (40, 40, 230), -1)
    rng = random.Random(1)
    for i in range(60):  # (buildings, each different)
        x, y = 330 + 53 * (i % 10), 260 + 50 * (i // 10)
        look = np.frombuffer(rng.randbytes(8 * 8 * 3), np.uint8).reshape(8, 8, 3)
        screen[y:y + 32, x:x + 32] = cv2.resize(look, (32, 32), interpolation=cv2.INTER_NEAREST)
    looks = {
        "red line": lambda: redline.detect(screen, RedLineConfig()) is not None,
        "deploy zone": lambda: deployzone.detect(screen, ZoneConfig()) or True,
        "army bar": lambda: armybar.find_cards(screen, BarConfig()) is not None,
        "bubbles": lambda: bubbles.find(screen) is not None,
        "raid health bars": lambda: capital.health_bars(screen) is not None,
        "raid drop points": lambda: capital.drop_points(screen) is not None,
        "view": lambda: views.view_shift(screen, np.roll(screen, 12, axis=1)) == (12, 0),
    }
    wrong = []
    for name, look in looks.items():
        try:
            if not look():
                wrong.append(f"{name}: not found")
        except Exception as exc:  # noqa: BLE001 (whatever it is, it's told)
            wrong.append(f"{name}: {type(exc).__name__}: {exc}")
    return wrong

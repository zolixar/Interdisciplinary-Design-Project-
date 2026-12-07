"""WareSync - reads the floor marker under the real robot (module B, R2, R3).

Takes a JPEG from the robot's /frame.jpg, converts it to grayscale, finds the
ArUco marker (dictionary 4x4_50) nearest the picture centre and returns:
    id        marker ID 0-24 (row by row: id = row * 5 + column)
    cell      (x, y) on the 5 x 5 grid
    dx, dy    offset of the robot from the cell centre in cm (right, forward)
    angle     how far the robot is turned from the grid lines, in degrees
              (positive = turned left, seen from above)
    centred   True when within +-2.5 cm and +-5 degrees (R2)

The robot's cell on the page changes only on a confirmed read (the same ID
in 3 frames in a row) or when someone presses "Arrived" on the page.

Needs OpenCV in .venv (see server/requirements.txt); start the server with .venv/bin/python.
Without OpenCV the server still runs; the page then says "markers off" and
the cell is set by hand with "Arrived".
"""
import math
import time

import config

try:
    import cv2
    import numpy as np
    AVAILABLE = hasattr(cv2, "aruco")
except ImportError:            # OpenCV not installed
    cv2 = np = None
    AVAILABLE = False

_detector = None


def _get_detector():
    global _detector
    if _detector is None:
        d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, config.MARKER_DICT))
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX   # sharper corners = truer offset and angle
        _detector = cv2.aruco.ArucoDetector(d, params)
    return _detector


def decode_gray(gray):
    """Find the marker nearest the picture centre in a grayscale image. None if none."""
    corners, ids, _ = _get_detector().detectMarkers(gray)
    if ids is None:
        return None
    h, w = gray.shape[:2]
    best = None
    for quad, mid in zip(corners, ids.flatten()):
        if mid >= config.GRID * config.GRID:
            continue                                   # not one of our 25 floor markers
        q = quad.reshape(4, 2).astype(float)                         # corners: top-left, top-right, bottom-right, bottom-left
        centre = q.mean(axis=0)
        d = math.hypot(centre[0] - w / 2, centre[1] - h / 2)
        if best is None or d < best[0]:
            best = (d, int(mid), q, centre)
    if best is None:
        return None
    _, mid, q, centre = best
    side_px = (math.dist(q[0], q[1]) + math.dist(q[1], q[2]) + math.dist(q[2], q[3]) + math.dist(q[3], q[0])) / 4
    cm_per_px = config.MARKER_CM / side_px
    # picture centre relative to the marker centre, in picture pixels (x right, y down)
    px, py = w / 2 - centre[0], h / 2 - centre[1]
    # turn into the marker's own frame, so the offset is along the grid lines
    top = q[1] - q[0]
    a = math.atan2(top[1], top[0])                     # marker rotation in the picture
    mx = (px * math.cos(a) + py * math.sin(a)) * cm_per_px
    my = (-px * math.sin(a) + py * math.cos(a)) * cm_per_px
    if config.CAMERA_ROTATE_180:
        mx, my = -mx, -my
    dx = mx - config.CAMERA_OFFSET_CM[0]
    dy = -my - config.CAMERA_OFFSET_CM[1]              # picture y points down, forward is up
    angle = math.degrees(a)
    angle = (angle + 45) % 90 - 45                     # the grid repeats every 90 degrees
    centred = math.hypot(dx, dy) <= config.CENTRE_TOL_CM and abs(angle) <= config.CENTRE_TOL_DEG
    return {"id": mid, "cell": [mid % config.GRID, mid // config.GRID], "dx": round(float(dx), 1),
            "dy": round(float(dy), 1), "angle": round(float(angle), 1), "centred": bool(centred),
            "side_px": int(round(side_px))}


def decode_jpeg(jpeg):
    """Decode one JPEG (bytes). Returns the marker dict or None."""
    if not AVAILABLE or not jpeg:
        return None
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    return decode_gray(img)


class MarkerTracker:
    """Keeps the real robot's cell. Changes it only on a confirmed read or "Arrived"."""

    def __init__(self):
        self.cell = None          # confirmed cell [x, y]
        self.last = None          # newest single read (may be unconfirmed)
        self.last_time = 0.0
        self.streak = 0
        self.source = ""          # "marker" or "arrived"

    def feed(self, read):
        """Give it the result of decode_jpeg(). Returns True when the confirmed cell changed."""
        if read is None:
            self.streak = 0
            return False
        same = self.last is not None and self.last["id"] == read["id"]
        self.streak = self.streak + 1 if same else 1
        self.last, self.last_time = read, time.time()
        if self.streak >= config.MARKER_CONFIRM and self.cell != read["cell"]:
            self.cell, self.source = read["cell"], "marker"
            return True
        return False

    def arrived(self, cell=None):
        """The "Arrived" button: take the given cell, else the newest read from the last second."""
        if cell is None:
            if self.last is None or time.time() - self.last_time > 1.0:
                return False
            cell = self.last["cell"]
        self.cell, self.source = list(cell), "arrived"
        return True

    def snapshot(self):
        fresh = self.last if self.last and time.time() - self.last_time < 1.5 else None
        return {"cell": self.cell, "source": self.source, "read": fresh, "available": AVAILABLE}

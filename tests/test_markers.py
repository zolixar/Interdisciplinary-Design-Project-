"""WareSync - R2 and R3 evidence: does markers.py read every floor marker?

1. Save photos from the robot's camera under lab light, one or more per marker,
   in tests/marker_photos/. Put the expected ID at the start of each name:
       07_lamp_on.jpg   07_lamp_off.jpg   12.jpg ...
   One way to save a photo while the server runs:
       curl -o tests/marker_photos/07_a.jpg http://localhost:8000/camera.jpg
2. Run:   .venv/bin/python tests/test_markers.py
   It reports each photo and the miss rate. Pass: all 25 IDs seen, misses <= 5%.

No photos yet? Check the decoder itself on clean computer-made pictures:
          .venv/bin/python tests/test_markers.py --synthetic
Needs OpenCV: run it with .venv/bin/python (set-up in server/requirements.txt).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import logs  # noqa: E402
from robot import markers  # noqa: E402

PHOTOS = Path(__file__).resolve().parent / "marker_photos"


def synthetic():
    """Draw each marker turned and shifted, decode it and check the ID, offset and angle."""
    import cv2
    import numpy as np
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    bad = 0
    for i in range(25):
        img = np.full((240, 320), 235, np.uint8)
        m = cv2.aruco.generateImageMarker(d, i, 85)            # 4 cm = 85 px, as on the robot
        m = cv2.copyMakeBorder(m, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
        angle = (i % 5 - 2) * 3                                # -6 .. +6 degrees
        rot = cv2.getRotationMatrix2D((m.shape[1] / 2, m.shape[0] / 2), angle, 1)
        m = cv2.warpAffine(m, rot, m.shape[::-1], borderValue=255)
        shift = (i % 3 - 1) * 10                               # -10, 0 or +10 px to the right
        x0, y0 = 160 - m.shape[1] // 2 + shift, 120 - m.shape[0] // 2
        img[y0:y0 + m.shape[0], x0:x0 + m.shape[1]] = m
        r = markers.decode_gray(img)
        # what the robot should be told: the camera is upside down, so a marker seen to the
        # right means the robot is to the right of the cell centre; a marker turned clockwise
        # in the picture (negative OpenCV angle) means the robot is turned left (positive)
        want_dx, want_angle = shift * 4.0 / 85, -angle
        ok = (r is not None and r["id"] == i and abs(r["dx"] - want_dx) <= 0.3 and abs(r["dy"]) <= 0.3
              and abs(r["angle"] - want_angle) <= 1.0)
        json.dumps(r)                                          # the server sends it as JSON
        bad += not ok
        print(f"  marker {i:02}: {'ok  ' if ok else 'FAIL'} expected dx {want_dx:+.1f} cm, angle {want_angle:+d}°"
              + (f"  read ID {r['id']}, dx {r['dx']:+.1f}, dy {r['dy']:+.1f}, angle {r['angle']:+.1f}°" if r else "  not read"))
    print(f"Synthetic check: {25 - bad}/25 read with the right ID, offset (±0.3 cm) and angle (±1°)")
    return bad == 0


def photos():
    files = sorted(p for p in PHOTOS.glob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if not files:
        print(f"No photos in {PHOTOS}. See the top of this file, or run with --synthetic.")
        return False
    seen, misses, wrong, total = set(), 0, 0, 0
    header = ["time", "photo", "expected", "read", "dx_cm", "dy_cm", "angle", "result"]
    for f in files:
        try:
            want = int(f.name.split("_")[0].split(".")[0])
        except ValueError:
            print(f"  skip {f.name}: the name must start with the marker ID")
            continue
        total += 1
        r = markers.decode_jpeg(f.read_bytes())
        if r is None:
            misses += 1
            result = "miss"
        elif r["id"] != want:
            wrong += 1
            result = "wrong id"
        else:
            seen.add(want)
            result = "ok"
        print(f"  {f.name:28s} expected {want:02}: {result}" + (f"  ({r['dx']}, {r['dy']} cm, {r['angle']}°)" if r else ""))
        vals = [r["id"], r["dx"], r["dy"], r["angle"]] if r else ["", "", "", ""]
        logs.write("test_markers", f.name, want, *vals, result, header=header)
    rate = (misses + wrong) / max(1, total)
    passed = len(seen) == 25 and rate <= 0.05 and wrong == 0
    print(f"\n{total} photos, {misses} not read, {wrong} wrong ID, {len(seen)}/25 IDs seen, miss rate {rate:.1%}")
    print(f"Markers: {'PASS' if passed else 'FAIL'} (needs all 25 IDs, no wrong ID, misses <= 5%)")
    return passed


def main():
    if not markers.AVAILABLE:
        print("OpenCV is missing. Run with .venv/bin/python (set it up: see server/requirements.txt).")
        return False
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true", help="check the decoder on computer-made markers")
    a = ap.parse_args()
    ok = synthetic() if a.synthetic else photos()
    logs.close()
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

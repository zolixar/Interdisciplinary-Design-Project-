"""WareSync - makes the 25 printable floor markers (build guide step 9).

ArUco dictionary 4x4_50, IDs 0-24, 4 cm wide at 300 dpi (472 pixels).
Writes into markers/:
    marker_00.png ... marker_24.png   one marker each, with a white border and its ID
    sheet_1.png, sheet_2.png          A4 pages at 300 dpi with 16 and 9 markers

Print at 100% ("actual size", no "fit to page") on matte paper, then check
one marker with a ruler: the black square must be 4.0 cm wide.
Tape marker N in cell N: IDs go row by row, id = row * 5 + column.

    python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt   (once)
    .venv/bin/python tools/make_markers.py
"""
import struct
import zlib
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:
    raise SystemExit("OpenCV is missing. Run with .venv/bin/python (set it up: see server/requirements.txt).")

DPI = 300
MARKER_PX = 472            # 4 cm at 300 dpi
BORDER_PX = 59             # 0.5 cm white border (the detector needs it)
LABEL_PX = 70
A4 = (2480, 3508)          # 21.0 x 29.7 cm at 300 dpi
OUT = Path(__file__).resolve().parent.parent / "markers"


def save(path, img):
    """Write a PNG that says 300 dpi inside, so printing at 100% gives true size."""
    ok, png = cv2.imencode(".png", img)
    data = png.tobytes()
    ppm = round(DPI / 0.0254)                                # pixels per metre
    body = b"pHYs" + struct.pack(">IIB", ppm, ppm, 1)
    chunk = struct.pack(">I", 9) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    end_ihdr = 8 + 8 + 13 + 4                                 # signature + IHDR chunk
    path.write_bytes(data[:end_ihdr] + chunk + data[end_ihdr:])


def tile(i, d):
    m = cv2.aruco.generateImageMarker(d, i, MARKER_PX)
    side = MARKER_PX + 2 * BORDER_PX
    t = np.full((side + LABEL_PX, side), 255, np.uint8)
    t[BORDER_PX:BORDER_PX + MARKER_PX, BORDER_PX:BORDER_PX + MARKER_PX] = m
    text = f"ID {i:02}  row {i // 5 + 1}, col {i % 5 + 1}"
    (w, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 1.1, 2)
    cv2.putText(t, text, ((side - w) // 2, side + 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 2, cv2.LINE_AA)
    return t


def main():
    OUT.mkdir(exist_ok=True)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    tiles = [tile(i, d) for i in range(25)]
    for i, t in enumerate(tiles):
        save(OUT / f"marker_{i:02}.png", t)
    th, tw = tiles[0].shape
    cols, rows = 4, 4
    gap_x = (A4[0] - cols * tw) // (cols + 1)
    gap_y = (A4[1] - rows * th) // (rows + 1)
    for s, start in enumerate((0, 16)):
        page = np.full((A4[1], A4[0]), 255, np.uint8)
        for k, i in enumerate(range(start, min(start + 16, 25))):
            r, c = divmod(k, cols)
            x, y = gap_x + c * (tw + gap_x), gap_y + r * (th + gap_y)
            page[y:y + th, x:x + tw] = tiles[i]
        cv2.putText(page, f"WareSync floor markers, sheet {s + 1} of 2. Print at 100%. Each black square = 4.0 cm.",
                    (gap_x, A4[1] - 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2, cv2.LINE_AA)
        save(OUT / f"sheet_{s + 1}.png", page)
    print(f"Wrote 25 markers and 2 A4 sheets to {OUT}")


if __name__ == "__main__":
    main()

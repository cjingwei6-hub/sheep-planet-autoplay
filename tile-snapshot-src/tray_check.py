"""Read the seven tray icons from an existing RGB frame without scanning the board."""
from __future__ import annotations

import cv2
import numpy as np


# Inner tray strip in physical client pixels, excluding shadows.
_STRIPS = {
    (916, 1653): (64, 1292, 852, 1404),
    (900, 1681): (49, 1315, 851, 1429),
    (928, 1665): (66, 1302, 862, 1416),
    (932, 1669): (68, 1305, 864, 1419),
}
SUPPORTED_CLIENT_SIZES = frozenset(_STRIPS)


def green_tray_box(image):
    """Measure the green upper lip, which stays visible even with seven tiles."""
    left, top, right, bottom = _STRIPS[image.size]
    # The green tray can sit several pixels above the standard tray. Search
    # near the expected top edge and avoid the rounded corners at both ends.
    start = top - 44
    band = np.asarray(image.crop((left + 80, start, right - 80, top + 24)))
    rim = cv2.inRange(band, (105, 185, 18), (143, 225, 56))
    rows = np.flatnonzero(np.count_nonzero(rim, axis=1) >= .85 * rim.shape[1])
    if not 6 <= len(rows) <= 16 or rows[-1] - rows[0] + 1 != len(rows):
        return None
    offset = start + int(rows[-1]) + 1 - top
    return left, top + offset, right, bottom + offset


def wood_tiles(image):
    """Locate the filled tile boxes of the wooden tray, left to right.

    The green theme uses a fixed seven-cell grid; the wooden tray's tiles sit
    at a different pitch (~111.5px vs 114.6px) and are offset, so a fixed
    grid accumulates drift and mislabels the later slots. Detect real boxes.
    Returns None when the tray area is unusable, else a list of (x0,y0,x1,y1).
    """
    if image.size not in _STRIPS:
        return None
    arr = np.asarray(image)
    height, width = arr.shape[:2]
    left, top, right, bottom = _STRIPS[image.size]
    x0, y0 = max(0, left - 24), max(0, top)
    x1, y1 = min(width, right + 24), min(height, bottom + 12)
    reg = arr[y0:y1, x0:x1]
    if reg.size == 0:
        return None
    # Tray wood is brown; filled slots hold bright cream tiles.
    light = ((reg[:, :, 0] > 170) & (reg[:, :, 1] > 170)).astype(np.uint8)
    count, _lab, stats, _cent = cv2.connectedComponentsWithStats(light, 8)
    tiles = []
    for i in range(1, count):
        tx, ty, tw, th, area = (int(v) for v in stats[i])
        if tw >= 70 and th >= 70 and area > 3500 and 0.72 < tw / th < 1.4:
            tiles.append((x0 + tx, y0 + ty, x0 + tx + tw, y0 + ty + th))
    # A bright icon inside a tile can form its own light component; drop any
    # box nested inside a larger tile box.
    tiles.sort(key=lambda b: -((b[2]-b[0]) * (b[3]-b[1])))
    kept = []
    for b in tiles:
        if any(b[0] >= k[0] and b[2] <= k[2] and b[1] >= k[1] and b[3] <= k[3] for k in kept):
            continue
        kept.append(b)
    kept.sort()
    return kept


class TrayReader:
    """Match against the same 60%-brightness RGB face library as the board."""

    def __init__(self, face_ids, dark_faces):
        self.ids = tuple(map(int, face_ids))
        self.problem_slot = None
        self.unknown = None
        icons = [cv2.resize(face, (24, 24), interpolation=cv2.INTER_AREA)
                 for face in dark_faces]
        self.refs = np.ascontiguousarray(
            np.asarray(icons, dtype=np.float32)[:, 3:-3, 3:-3].reshape(len(icons), -1)
        )

    def read(self, image) -> tuple[int, ...] | None:
        """Return left-to-right faces. A moving, obscured or unknown slot is not empty."""
        self.problem_slot = None
        box = _STRIPS.get(image.size)
        if box is None or image.mode != "RGB":
            return None
        green_box = green_tray_box(image)
        if green_box is None:
            # Wooden tray theme: its tile pitch/size differs from the green
            # theme's fixed seven-cell grid, so the old fixed-grid crop drifts
            # and mislabels icons. Locate the real tile boxes instead.
            faces = self._read_wood(image)
        else:
            faces = self._read_strip(image, green_box)
        if faces is None and green_box is None and image.size == (916, 1653):
            # The wider tray sits a few pixels lower at the same client size.
            # Keep the same requirements for all seven slots and never
            # override a successful read of the primary strip.
            faces = self._read_strip(image, (60, 1295, 856, 1408))
        if faces is not None:
            self.problem_slot = None
        return faces

    def _read_wood(self, image):
        """Read the wooden tray by finding the real light tile boxes."""
        arr = np.asarray(image)
        tiles = wood_tiles(image)
        if tiles is None:
            return None
        if not tiles:
            return ()
        # The gold tray paints its empty slots as a flat pale pane, which the
        # bright-box finder also picks up. Slots fill left to right, so an
        # empty (flat) box ends the occupied run.
        filled = []
        for (ta, tb, tc, td) in tiles:
            inner = arr[tb + 12:td - 12, ta + 12:tc - 12]
            if inner.size and float(inner.reshape(-1, 3).std(axis=0).max()) < 6:
                break
            filled.append((ta, tb, tc, td))
        tiles = filled
        if not tiles:
            return ()
        cells = []
        for (ta, tb, tc, td) in tiles:
            crop = arr[tb:td, ta:tc]
            cell = cv2.resize(crop, (24, 24), interpolation=cv2.INTER_AREA)[3:-3, 3:-3]
            cells.append(cell.reshape(-1).astype(np.float32) * np.float32(0.6))
        samples = np.ascontiguousarray(np.stack(cells))
        distance, index = cv2.batchDistance(samples, self.refs, cv2.CV_32F,
                                            normType=cv2.NORM_L2, K=2)
        distance /= self.refs.shape[1] ** 0.5
        uncertain = (distance[:, 0] > 35) | (distance[:, 1] - distance[:, 0] < 6)
        result = [self.ids[i] for i in index[:, 0]]
        if uncertain.any():
            self.problem_slot = int(np.flatnonzero(uncertain)[0]) + 1
            return None
        return tuple(result)

    def _read_strip(self, image, box):
        strip = cv2.resize(np.asarray(image.crop(box)), (7 * 24, 24), interpolation=cv2.INTER_AREA)
        cells = strip.reshape(24, 7, 24, 3).transpose(1, 0, 2, 3)[:, 3:-3, 3:-3]
        cells = np.ascontiguousarray(cells, dtype=np.float32)
        # Empty cells have a nearly uniform interior in each tray theme.
        # Cotton is bright too, but has a shaded outline and a nonuniform centre.
        low = cells.min(axis=(1, 2))
        high = cells.max(axis=(1, 2))
        flat = (high - low).max(axis=1) < 26
        dark = np.abs(low - (85, 81, 77)).max(axis=1) < 12
        biscuit = (low[:, 0] > 238) & (low[:, 1] > 210) & (low[:, 2] > 135) & (low[:, 2] < 210)
        # Require a flat, saturated green interior to exclude shaded icons.
        green = ((low[:, 0] >= 25) & (high[:, 0] <= 150) &
                 (low[:, 1] >= 115) & (high[:, 1] <= 225) &
                 (high[:, 2] <= 65) & (low[:, 1] - high[:, 0] >= 46) &
                 (low[:, 1] - high[:, 2] >= 90))
        # Wooden tray theme: unoccupied cells are a plain warm brown with a
        # gentle edge shading (R>G>B, low blue). Use the cell centre so icon
        # outlines on real tiles still count as non-uniform.
        centre = cells[:, 6:-6, 6:-6]
        cm = centre.mean(axis=(1, 2))
        wood = ((cm[:, 0] > cm[:, 1] + 30) & (cm[:, 1] > cm[:, 2] + 25) &
                (cm[:, 2] < 90) & (cm[:, 0] > 110) & (cm[:, 0] < 210))
        empty = flat & (dark | biscuit | green) | wood
        n = 7 - int(empty.sum())
        if flat[:n].any():  # A gap or a solid overlay cannot be a recognized icon.
            return None
        if not n:
            return ()
        samples = cells[:n].reshape(n, -1) * np.float32(0.6)
        distance, index = cv2.batchDistance(samples, self.refs, cv2.CV_32F, normType=cv2.NORM_L2, K=2)
        distance /= self.refs.shape[1] ** 0.5
        uncertain = (distance[:, 0] > 56)
        result = [self.ids[i] for i in index[:, 0]]
        if self.unknown is not None:
            for i in np.flatnonzero(uncertain):
                extra = self.unknown(image, box, int(i))
                if extra is not None:
                    result[i] = extra
                    uncertain[i] = False
        if uncertain.any():
            if self.problem_slot is None:
                self.problem_slot = int(np.flatnonzero(uncertain)[0]) + 1
            return None
        return tuple(result)

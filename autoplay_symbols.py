"""Learn stable templates without changing face IDs halfway through a board."""

import cv2
import numpy as np

from experiments.public_rollout.screen_lightning import is_lightning
from experiments.public_rollout.snapshot_symbols import (
    LIMIT, _intact, _same_face, samples,
)
from tray_check import green_tray_box, wood_tiles
import cookie_board


def same_icon(first, second):
    if _same_face(first, second):
        return True
    # The wood slot and the board frame crop icons at different scales.
    # Compare both the whole icon and its centre. A wide tray crop can enlarge
    # the same icon past the scale range of the original comparison.
    for image, other in ((first, second), (second, first)):
        for trim in (5, 7):
            core = other[trim:-trim, trim:-trim]
            for size in (16, 17, 19, 21, 23, 25, 27):
                patch = cv2.resize(core, (size, size), interpolation=cv2.INTER_LINEAR)
                if cv2.matchTemplate(image, patch, cv2.TM_CCOEFF_NORMED).max() >= .89:
                    return True
    return False


def verify_seventh(frame, view, preferred):
    """Confirm a six-slot clear using the board and both actual tray crops."""
    rgb = np.asarray(frame)
    green = green_tray_box(frame)
    if cookie_board.cookie_rim(rgb):
        boxes = cookie_board.cells(frame)
    elif green:
        left, top, right, bottom = green
        edges = [round(left + i * (right - left) / 7) for i in range(7)]
        boxes = list(zip(edges, [top]*6, edges[1:], [bottom]*6))
    else:
        boxes = wood_tiles(frame) or []
    if len(boxes) < len(view.tray):
        return None

    def thumbnail(box):
        x0, y0, x1, y1 = box
        sample = cv2.resize(rgb[y0:y1, x0:x1], (32, 32), interpolation=cv2.INTER_AREA)
        return np.rint(sample * .6).astype(np.uint8)

    tray = tuple(thumbnail(box) for box in boxes[:len(view.tray)])
    half = round((view.pitch or 81) * .48)
    for card in (preferred, *(c for c in view.cards if c != preferred and not c.parents)):
        matching = [tray[i] for i, face in enumerate(view.tray) if face == card.face]
        if len(matching) != 2:
            continue
        board = thumbnail((card.x-half, card.y-half, card.x+half, card.y+half))
        if all(same_icon(board, sample) for sample in matching):
            return card
    return None


class StableLearner:
    def __init__(self):
        self.previous = []
        self.rejected = set()

    def extend(self, frame, refs, sampler=samples):
        learned = list(refs)
        if len(learned) >= LIMIT:
            return learned
        pending = []
        for patch in sampler(frame):
            if not patch.size or is_lightning(patch, patch.shape[1]):
                continue
            thumb = cv2.resize(patch, (32, 32), interpolation=cv2.INTER_AREA)
            ref = np.rint(thumb * .6).astype(np.uint8)
            key = ref.tobytes()
            if key in self.rejected:
                continue
            # On gold, moving sheep can cover the top of an otherwise
            # recognizable face for multiple frames. Reject shaded edges.
            if (np.mean((ref[:,:,0]>130) & (ref[:,:,1]>105) & (ref[:,:,2]<85)) > .21
                    and min(ref[1:5,:,0].mean(),ref[-5:-1,:,0].mean()) < 100):
                self.rejected.add(key)
                continue
            if not _intact(ref) or any(same_icon(ref, old) for old in refs):
                # Memoize only exact pixel crops already represented in the
                # append-only library, or unusable crops. Pending crops still
                # need to appear again before they can teach a new face.
                if len(self.rejected) >= 1024:
                    self.rejected.clear()
                self.rejected.add(key)
                continue
            if any(same_icon(ref, old) for old in (*learned[len(refs):], *pending)):
                continue
            if any(same_icon(ref, old) for old in self.previous):
                learned.append(ref)
                if len(learned) == LIMIT:
                    break
            else:
                pending.append(ref)
        self.previous = pending
        return learned

"""Recognize navigation controls from prior captures of this game window."""

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image


REFERENCE_SIZE = (504, 963)
# Each patch covers a stable button or title. Coordinates refer to the client.
CONTROLS = (
    ('reward-ad', 'earned-short', (127, 101, 237, 128), (449, 115)),
    ('free-move', 'free-move-offer', (151, 533, 351, 627), (251, 598)),
    ('revive', 'cookie-revive', (193, 217, 314, 258), (251, 598)),
    ('reward-ad', 'cookie-ad-won', (161, 101, 273, 130), (449, 115)),
    ('revive', 'final_screen', (203, 218, 301, 260), (253, 597)),
    ('item-offer', 'item_video_offer', (147, 683, 354, 751), (251, 712)),
    ('continue-ad', 'now_1020', (327, 592, 408, 647), (365, 614)),
    ('continue-ad', 'gold_revive_now', (327, 592, 408, 647), (365, 614)),
    ('reward-ad', 'ad_state', (164, 103, 287, 135), (445, 119)),
    ('reward-ad', 'ad_reward_confirmed', (128, 102, 240, 132), (448, 116)),
    ('reward-ad', 'ad_video_reward', (161, 105, 271, 130), (448, 116)),
    ('reward', 'gold_after_ok_final', (178, 177, 330, 226), (251, 863)),
    ('reward', 'gold_state2', (158, 155, 350, 210), (251, 837)),
    ('retry', 'after_retry3', (152, 770, 353, 823), (251, 797)),
    ('start', 'gold_retry_click', (150, 664, 352, 749), (251, 703)),
    ('home', 'gold_step', (143, 834, 362, 887), (251, 861)),
    ('rank', 'dialog2', (129, 162, 377, 211), (251, 803)),
)


@lru_cache(maxsize=32)
def _reference(folder, name):
    with Image.open(folder / f'{name}.png') as img:
        if img.width > 600:
            return None
        return np.asarray(img.convert('RGB').resize(REFERENCE_SIZE))


def _patch_matches(screen, reference, box, *, threshold=.94):
    x, y, right, bottom = box
    template = reference[y:bottom, x:right]
    if template.std() < 19:
        return False
    area = screen[y-12:bottom+12, x-12:right+12]
    match = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
    return float(match.max()) >= threshold


def navigation(img, folder, popup, board):
    screen = np.asarray(img.resize(REFERENCE_SIZE))
    if not board and popup is None and (folder/'cookie-ad-won.png').is_file():
        # Video content changes under the transparent banner. Match just
        # the two white text labels. A countdown alone cannot match both.
        def letters(rgb):
            return cv2.inRange(rgb,(204,204,204),(255,255,255))
        banner = letters(screen[:155])
        sample = letters(_reference(folder,'cookie-ad-won')[:155])
        earned = sample[101:127,162:269]
        match = cv2.matchTemplate(banner[93:136,115:281],earned,cv2.TM_CCOEFF_NORMED)
        if (float(match.max()) >= .81
                and _patch_matches(banner,sample,(427,101,473,127),threshold=.80)):
            return 'reward-ad',(449,115)
    for name, file, box, point in CONTROLS:
        if name == 'item-offer' and popup != 'item_dialog':
            continue
        if name == 'free-move' and popup != 'item_dialog':
            continue
        if board and name not in ('revive', 'retry', 'item-offer','free-move'):
            continue
        if board and popup is None and name == 'revive':
            continue
        try:
            ref = _reference(folder, file)
        except FileNotFoundError:
            continue
        if ref is not None and _patch_matches(screen, ref, box):
            if name == 'free-move' and not (
                    _patch_matches(screen,ref,(188,219,316,252))
                    and _patch_matches(screen,ref,(171,632,333,663),threshold=.97)):
                continue
            if file == 'cookie-revive' and not _patch_matches(screen, ref, (170,632,333,663)):
                continue
            if file in ('cookie-ad-won','earned-short') and not _patch_matches(screen, ref, (427,100,473,128)):
                continue
            return name, point
    if popup is None and not board:
        # The ranking title changes from 当前赛况 to 上次赛况. Both use a
        # large orange table and a bordered white confirmation button below.
        table = screen[242:685, 60:440].astype(int)
        orange = ((table[..., 0] > 196) & (table[..., 1] > 97) &
                  (table[..., 1] < 198) & (table[..., 2] < 155)).mean()
        button = screen[779:824, 180:324]
        if (orange > .55 and (button.min(axis=2) > 220).mean() > .58
                and (folder/'dialog2.png').is_file()
                and (rank_ref := _reference(folder,'dialog2')) is not None
                and _patch_matches(screen, rank_ref, (181,779,318,824),threshold=.88)):
            return 'rank', (251, 802)
    return None, None

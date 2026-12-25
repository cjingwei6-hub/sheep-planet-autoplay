"""Play the visible daily board using background window messages."""

import argparse
import ctypes
from collections import Counter
from datetime import datetime
from pathlib import Path
import sys
import time

import cv2
import numpy as np
from PIL import Image

from autoplay_ui import REFERENCE_SIZE, navigation
from board_search import choose, revival_pick

HERE = Path(__file__).resolve().parent
ROOT = HERE / 'tile-snapshot-src'
DATA = HERE / 'autoplay_data'
sys.path.insert(0, str(ROOT))

from autoplay_symbols import StableLearner, verify_seventh
import cookie_board
import ice_board
from experiments.public_rollout.screen_items import ItemTracker
from experiments.public_rollout.screen_lightning import has_lightning_counter
from experiments.public_rollout.screen_planner import PlannerPause
from experiments.public_rollout.snapshot import SnapshotSession
from experiments.public_rollout.snapshot_layout import _tray, fit_frame
from experiments.public_rollout.snapshot_symbols import SymbolLibrary, observe
from kezhi.platform.window_capture import WgcWindowCapture
from kezhi.platform.window_reader import Win32WindowReader
from tray_check import _STRIPS

TITLE = '羊了个羊：星球'
user32 = ctypes.WinDLL('user32', use_last_error=True)
VK_F12 = 0x7B
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001


def capture(desk=None):
    """Grab the game window only.

    Do NOT use Win32WindowReader.list_windows(): it validates every visible
    window's client->screen rect and can hard-fail on an unrelated window
    (e.g. a window whose client width rounds 876->875 under DPI). Filter by
    title through the low-level reader first, then read only our window.
    """
    cap = WgcWindowCapture() if desk is None else None
    if desk is None:
        desk = Win32WindowReader(capture=cap)
    try:
        nat = desk._native
        hwnds = []
        for h in nat.enum_windows():
            if not nat.is_window_visible(h):
                continue
            try:
                if nat.get_window_title(h) != TITLE:
                    continue
            except Exception:
                continue
            hwnds.append(h)
        if not hwnds:
            raise RuntimeError('game window not found')
        wins = []
        for h in hwnds:
            try:
                wins.append(desk._read_window(h, known_title=TITLE, require_visible=True))
            except Exception:
                continue
        if not wins:
            raise RuntimeError('game window not readable')
        if len(wins) != 1:
            raise RuntimeError('multiple game windows, cannot choose safely')
        win = wins[0]
        img = desk.capture_client(win)
        return win, img
    finally:
        if cap is not None:
            cap.close()


def blue_gold_frame(image):
    """Use both fixed tray rails when moving sheep interrupt its outline."""
    rgb = np.asarray(image)
    h,w = rgb.shape[:2]
    sky = rgb[h//5:h//2:4,::4]
    if cv2.inRange(sky,(60,149,207),(153,243,255)).mean() < 77:
        return None
    start = round(.72*h)
    band = rgb[start:round(.90*h)]
    rim = cv2.inRange(band,(148,66,0),(252,163,94))
    rows = np.flatnonzero(rim.mean(axis=1) > 135)
    if len(rows) < 12 or not .19*w < rows[-1]-rows[0] < .225*w:
        return None
    split = np.diff(rows).argmax()+1
    if min(split,len(rows)-split)<5 or rows[split]-rows[split-1] < .11*w:
        return None
    center = start + (rows[0]+rows[-1])/2 - w*.01
    scale = 802/(w*452/506)
    matrix = np.array([[scale,0,450-w*.5*scale],[0,scale,1372-center*scale]])
    canvas = cv2.warpAffine(rgb,matrix,(900,1681),flags=cv2.INTER_CUBIC,
                            borderMode=cv2.BORDER_REPLICATE)
    frame = Image.fromarray(canvas)
    frame.info['small_snapshot'] = scale > 1.25
    # Read occupancy separately. An animation or a merged light component
    # must not shorten the measured tray, especially just before slot seven.
    occupied = 0
    for i in range(7):
        x = round(49+(i+.5)*802/7)
        sample = canvas[1342:1402,x-32:x+32]
        if sample.std(axis=(0,1)).max() >= 8:
            if i != occupied:
                raise ValueError('金色底槽有间隙，等待动画结束')
            occupied += 1
    frame.info['occupied'] = occupied
    return frame,matrix


def fit_matrix(image, preferred=None):
    """Return (frame, M) where canvas = M * [client_x, client_y, 1]. Mirrors fit_frame."""
    if image.size in _STRIPS and (preferred is None or image.size == preferred):
        return image, np.array([[1.0, 0, 0], [0, 1.0, 0]])
    w, h = image.size
    x, y, span = _tray(image)
    target = preferred or min(_STRIPS, key=lambda s: abs(s[0]/s[1]-w/h))
    left, top, right, bottom = _STRIPS[target]
    tw, th = target
    u, v = (left+right)/2, (top+bottom)/2
    if (abs(tw/w*span-(right-left)) < 14 and abs(th/h*y-v) < 7
            and abs(tw/w*x-u) < 5 and abs(tw*h/(th*w)-1) < .012):
        M = np.array([[tw/w, 0, 0], [0, th/h, 0]])
    else:
        scale = (right-left)/span
        M = np.array([[scale, 0, u-x*scale], [0, scale, v-y*scale]])
    frame = fit_frame(image, preferred)
    return frame, M


def canvas_to_client(M, cx, cy):
    A = M[:, :2]
    t = M[:, 2]
    return np.linalg.solve(A, np.array([cx, cy], dtype=float) - t)


def click(hwnd, client_x, client_y):
    """Background click: post a left-button message straight to the game window.

    Does NOT move the real cursor, does NOT steal focus, does NOT bring the
    window forward. The user can keep using the mouse/other windows normally.
    Coordinates are client-relative (what the recognizer produces).
    """
    cx, cy = int(round(client_x)), int(round(client_y))
    lparam = (cy << 16) | (cx & 0xFFFF)
    if not user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam):
        raise ctypes.WinError(ctypes.get_last_error())
    time.sleep(0.08)
    if not user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lparam):
        raise ctypes.WinError(ctypes.get_last_error())


def stop_requested():
    if (HERE / 'STOP').exists():
        return True
    return (user32.GetAsyncKeyState(VK_F12) & 0x8000) != 0


def popup_state(img):
    """Detect revival/win dialogs so autoplay pauses instead of mis-clicking.
    Returns 'dialog' if a large white modal with a dark dim overlay is shown.
    """
    a = np.asarray(img)
    h, w = a.shape[:2]
    # centre band: a modal covers most of the middle
    band = a[int(h * 0.30):int(h * 0.75), int(w * 0.20):int(w * 0.80)]
    white = ((band[:, :, 0] > 235) & (band[:, :, 1] > 235) & (band[:, :, 2] > 235)).mean()
    if white <= 0.40:
        return None
    # dim overlay: corners much darker than the normal bright board
    corner = a[int(h*0.12):int(h*0.25), int(w*0.05):int(w*0.30)]
    dark = (corner.mean(axis=2) < 90).mean()
    if dark > 0.5:
        return 'dialog'          # revival / settlement dialog (screen dimmed)
    return 'item_dialog'         # item "获得(1/1)" dialog (screen still bright)


def looks_like_board(img):
    """Recognize the tray or the three bottom controls on a nearly empty board."""
    a = np.asarray(img).astype(int)
    h, w = a.shape[:2]
    band = a[int(h * .78):int(h * .90), int(w * .05):int(w * .95)]
    brown = ((band[..., 0] > 120) & (band[..., 0] < 210) &
             (band[..., 1] > 70) & (band[..., 1] < 150) & (band[..., 2] < 75)).mean()
    gold = ((band[..., 0] > 200) & (band[..., 1] > 185) & (band[..., 2] < 140)).mean()
    if brown > .25 or gold > .1:
        return True
    if bubble_palette(a):
        lavender = ((band[..., 0] >= 162) & (band[..., 0] <= 206) &
                    (band[..., 1] >= 159) & (band[..., 1] <= 218) & (band[..., 2] >= 232)).mean()
        if lavender > .10:
            return True
    # Empty gold cells are beige. When a triple clears, the old yellow-area
    # test can fall below threshold even though the board is still playable.
    for fraction in (.20, .50, .80):
        x = round(w * fraction)
        patch = a[round(h * .918):round(h * .968), x-round(w * .055):x+round(w * .055)]
        blue = ((patch[..., 0] < 75) & (patch[..., 1] > 115) &
                (patch[..., 1] < 205) & (patch[..., 2] > 195)).mean()
        dim = ((patch[..., 0] < 45) & (patch[..., 1] > 60) &
               (patch[..., 1] < 105) & (patch[..., 2] > 100) & (patch[..., 2] < 156)).mean()
        if max(blue, dim) < .34:
            return False
    return True


def bubble_palette(rgb):
    height = rgb.shape[0]
    board = rgb[round(height * .20):round(height * .72):4, ::4]
    return (np.abs(board - (203, 232, 253)).max(axis=2) <= 6).mean() > .30


def normalize_bubble(frame):
    """Normalize the coloured fill while retaining icons and the actual tray."""
    rgb = np.array(frame)
    roi = rgb[280:-396, 64:-64]
    r, g, b = roi.astype(np.int16).transpose(2, 0, 1)
    sky = (np.abs(r-203) <= 9) & (np.abs(g-232) <= 9) & (np.abs(b-253) <= 7)
    bright = (b >= 232) & (b-r >= 2) & (r >= 115) & (g >= 175) & ~sky
    dark = (b >= 137) & (b <= 166) & (b-r >= 2) & (r >= 68) & (g >= 100) & (g <= 154)
    roi[bright] = (245, 253, 205)
    roi[dark] = (147, 153, 123)
    output = Image.fromarray(rgb)
    output.info.update(frame.info)
    return output


def log(msg):
    line = f'[{datetime.now():%H:%M:%S}] {msg}'
    print(line, flush=True)
    try:
        with (DATA / 'autoplay.log').open('a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


ITEM_POINTS = {'move_out': (101, 902), 'shuffle': (404, 902), 'undo': (252, 902)}


def _tops(view):
    return tuple(c for c in view.cards if not c.parents)


def _signature(view):
    return tuple(view.tray), tuple(sorted((c.x // 12, c.y // 12, c.face) for c in _tops(view)))


class AutoPlayer:
    def __init__(self, live=False, single_attempt=False):
        self.live = live
        self.single_attempt = single_attempt
        self.libraries = {}
        self.learners = {}
        self.session = None
        self.theme = None
        self.step = 0
        self.reset_board()

    def close_session(self):
        if self.session is not None:
            self.session.close()
            self.session = None

    def reset_board(self):
        self.close_session()
        self.inventory = ItemTracker()
        self.pending = None
        self.pending_item = None
        self.stable = None
        self.reveals = {}
        self.in_ad = False
        self.ad_started = 0
        self.move_video_seen = False
        self.move_video_tray = None
        self.item_before = None
        self.move_consumed = False
        self.recovery_frame = None
        self.tight_frame = None
        self.item_started = 0
        self.revive_clicked = False
        self.revive_requested = False
        self.final_pick = False
        self.finish_after = 0
        self.settle_delay = .72
        self.last_page = None
        self.page_time = 0

    def analyze(self, img):
        ice = ice_board.measure(img)
        gold = blue_gold_frame(img) if ice is None else None
        if gold is not None:
            frame, matrix = gold
        elif ice is None:
            frame, matrix = fit_matrix(img, (900, 1681))
        else:
            frame, matrix = ice_board.register(img,ice), ice
        rgb = np.asarray(frame)
        cookie = gold is None and cookie_board.cookie_rim(rgb)
        if ice is not None:
            theme = 'ice'
        elif gold is not None:
            theme = 'gold'
        elif cookie:
            theme = 'cookie'
        elif bubble_palette(rgb):
            theme = 'bubble'
        else:
            blue = rgb[::3,::3,2].astype(np.int16) - rgb[::3,::3,1]
            theme = 'gold' if (blue > 15).mean() > .25 else 'cream'
        if theme != self.theme:
            # Theme can change during the same attempt. Face IDs are local to
            # the new library, but spent items still belong to the same game.
            self.close_session()
            self.pending = None
            self.stable = None
            self.reveals.clear()
            self.theme = theme
            log(f'theme={theme}')
        if theme not in self.libraries:
            library_theme = 'cream' if theme in ('bubble','ice') else theme
            self.libraries[theme] = SymbolLibrary(DATA / 'libs' / library_theme)
            self.learners[theme] = StableLearner()
        library = self.libraries[theme]
        if cookie:
            refs = self.learners[theme].extend(frame, library.refs, cookie_board.samples)
            view = cookie_board.observe(frame, refs)
            if self.learners[theme].previous:
                raise ValueError('等待下一帧复核饼干图案')
        elif theme == 'ice':
            refs = library.refs
            vision_frame = frame
        elif theme == 'bubble':
            refs = library.refs
            vision_frame = normalize_bubble(frame)
        else:
            refs = self.learners[theme].extend(frame, library.refs)
            vision_frame = frame
        if not cookie:
            view, _ = observe(vision_frame, refs, learn=False)
        if view is None or not _tops(view):
            raise ValueError('没有识别到稳定的可选明牌')
        if gold is not None and len(view.tray) != frame.info['occupied']:
            raise ValueError('金色底槽格数与图案读取不一致')
        if self.live:
            library.accept(refs)
        elif len(refs) > len(library.refs):
            library.refs = refs
        return view, matrix, frame, library

    def recommend(self, view, frame, library):
        lightning = has_lightning_counter(frame) or any(c.face == 17 for c in view.cards) or 17 in view.tray
        special = lightning or any(c.marked for c in view.cards)
        rules = 'gold' if lightning else 'color' if special else 'ordinary'
        if self.session is None:
            folder = DATA / 'autoplay-maps' / self.theme if self.live else None
            if folder is not None:
                folder.mkdir(parents=True, exist_ok=True)
            self.session = SnapshotSession(folder, library)
            self.session.batch = False
        self.session.rules = rules
        self.session.inventory = self.inventory
        hint = None
        try:
            hint = self.session.recommend(view=view, counter=lightning)
            if self.session.choose.history.get('outOfSync'):
                self.close_session()
                hint = None
        except (PlannerPause, ValueError, RuntimeError) as error:
            log(f'upstream unavailable: {error}')
            self.close_session()
        upstream = view.cards.index(hint.target) if hint and hint.target is not None else None
        history = [(x, y, count) for (x, y), count in self.reveals.items()]
        decision = choose(view, hint.scores if hint else (), upstream, special, reveals=history)
        return decision, rules

    def page_click(self, win, img, point):
        if not stop_requested():
            click(win.hwnd, point[0] * img.width / REFERENCE_SIZE[0],
                  point[1] * img.height / REFERENCE_SIZE[1])

    def handle_page(self, win, img, popup, board):
        if self.single_attempt:
            return False
        page, point = navigation(img, DATA, popup, board)
        if page == 'free-move':
            if self.in_ad:
                return True
            if self.pending_item == 'move_out' and not self.move_video_seen and self.item_before:
                self.pending_item = None
                self.move_video_seen = self.in_ad = True
                self.move_video_tray = self.item_before
                self.ad_started = time.monotonic()
                log('verified free move-out video, diamond box unchecked')
                self.page_click(win,img,point)
                return True
            page,point = 'item-offer',(251,712)
        if popup == 'item_dialog' and page == 'item-offer':
            if self.pending_item:
                log(f'item={self.pending_item} exhausted (获得 dialog)')
                self.inventory.available[self.pending_item] = False
            self.pending_item = None
            self.page_click(win, img, point)
            return True
        if page is None:
            return False
        now = time.monotonic()
        if page == self.last_page and now - self.page_time < 2.5:
            return True
        if page == 'revive':
            if self.revive_clicked:
                if self.in_ad and now - self.page_time < 12:
                    return True
                point = (251, 706)
            else:
                self.revive_clicked = self.in_ad = True
                self.ad_started = now
                self.inventory.available['revive'] = False
        if page in ('start', 'retry', 'home'):
            self.reset_board()
            self.settle_delay = 2.65
        self.last_page, self.page_time = page, now
        log(f'page={page} client={point}')
        self.page_click(win, img, point)
        return True

    def _item(self, win, img, tray, mode):
        if self.single_attempt:
            return False
        if mode not in ('no-safe-pick', 'speculative'):
            return False
        for name in ITEM_POINTS:
            if self.inventory.available[name]:
                self.pending_item = name
                self.item_before = tuple(tray)
                self.item_started = time.monotonic()
                log(f'guard: tray={tray}, use {name}')
                self.page_click(win, img, ITEM_POINTS[name])
                return True
        return False

    def _check_transition(self, view):
        if not self.pending:
            return True
        expected, before, card, clicked_at = self.pending
        actual = Counter(view.tray)
        if actual == expected:
            self.pending = None
            if not card.reserve and not card.marked:
                self._remember_reveal(card, view)
            return True
        if _signature(view) == before:
            return False
        if self.in_ad or (self.revive_requested and len(view.tray) <= 4):
            self.pending = None
            self.pending_item = None
            self.in_ad = self.revive_requested = False
            self.inventory.available['move_out'] = not self.move_consumed
            self.close_session()
            log(f'board restored after revive, tray={view.tray}')
            return True
        # Reward animations and recognition transitions need one repeated
        # observation before an unexpected tray can drive another click.
        if self.stable != tuple(view.tray) or time.monotonic() - clicked_at < 1.15:
            self.stable = tuple(view.tray)
            return False
        log(f'tray verification: pick face={card.face}, expected={dict(expected)}, observed={view.tray}')
        self.pending = None
        self.close_session()
        return True

    def _remember_reveal(self, card, view):
        # Verified tray change establishes that the old top was taken, even
        # when the next layer has the same icon and occupies the same spot.
        margin = (view.pitch or 81) * .23
        nearby = lambda x, y: abs(card.x-x) < margin and abs(card.y-y) < margin
        old = [point for point in self.reveals if nearby(*point)]
        depth = max((self.reveals.pop(point) for point in old), default=0)
        replacement = next((c for c in _tops(view) if not c.reserve and nearby(c.x, c.y)), None)
        if replacement is not None:
            self.reveals[replacement.x, replacement.y] = depth + 1

    def play(self, win, img):
        view, matrix, frame, library = self.analyze(img)
        if len(view.tray) >= 7:
            return False
        # The next stage briefly paints the whole board before its banner
        # passes over it. A click during that interval does not reach a tile.
        if (self.live and self.final_pick and not view.tray and len(view.cards) > 15
                and time.monotonic() < self.finish_after):
            return False
        if self.in_ad or self.revive_requested:
            # The first frame can lack a reserve or still contain a moving
            # tile. Require two matching boards after the animation.
            current = _signature(view)
            if self.recovery_frame is None or current != self.recovery_frame[0]:
                self.recovery_frame = current, time.monotonic()
                return False
            if time.monotonic() - self.recovery_frame[1] < .62:
                return False
            self.recovery_frame = None
        if self.move_video_tray is not None:
            before = self.move_video_tray
            if tuple(view.tray) not in (before, before[3:]):
                return False
            self.inventory.available['move_out'] = tuple(view.tray) == before
            self.move_consumed = tuple(view.tray) == before[3:]
            self.in_ad = False
            self.move_video_tray = None
            log(f'board after move-out video, tray={view.tray}')
            self.close_session()
        if self.live and not self._check_transition(view):
            return False
        if self.pending_item:
            effect = 'used'
            if self.pending_item == 'move_out':
                if tuple(view.tray) == self.item_before[3:]:
                    self.move_consumed = True
                elif time.monotonic() - self.item_started < 2.4:
                    return False
                else:
                    effect = 'no confirmed transfer'
            self.inventory.available[self.pending_item] = False
            log(f'item={self.pending_item} {effect}, tray={view.tray}')
            self.pending_item = None
            self.close_session()
        decision, rules = self.recommend(view, frame, library)
        count = len(_tops(view))
        log(f'step={self.step} theme={self.theme}/{rules} refs={len(library.refs)} '
            f'observed={len(view.cards)} tops={count} tray={view.tray} '
            f'search={decision.mode} route={len(decision.route)} clear_in={decision.clear_in}')
        if self.live and decision.mode in ('speculative','no-safe-pick'):
            if self.single_attempt:
                log('single attempt: waiting for a verified route, no item or overflow')
                return False
            # A late animation can temporarily hide an escape. Require a
            # second reading before taking an item or giving up a position.
            current = _signature(view)
            if self.tight_frame != current:
                self.tight_frame = current
                return False
        else:
            self.tight_frame = None
        if self.live and self._item(win, img, view.tray, decision.mode):
            self.settle_delay = 1.05
            return True
        index = decision.index
        if index is None and decision.mode == 'no-safe-pick':
            if self.live and not self.single_attempt and len(view.tray) == 6:
                index = revival_pick(view)
                self.revive_requested = True
                next_screen = 'free revive' if self.inventory.available['revive'] else 'settlement'
                log(f'guard: verified no safe seventh pick or item; trigger {next_screen}')
        if index is None:
            return False
        card = view.cards[index]
        if len(view.tray) == 6 and decision.index is not None:
            checked = verify_seventh(frame, view, card)
            if checked is None:
                log('guard: six-slot visual check could not confirm both matches')
                if self.live and self._item(win, img, view.tray, 'no-safe-pick'):
                    self.settle_delay = 1.05
                    return True
                return False
            card = checked
        expected = Counter(view.tray)
        expected[card.face] += 1
        if expected[card.face] == 3:
            del expected[card.face]
        if sum(expected.values()) >= 7 and not self.revive_requested:
            return False
        point = canvas_to_client(matrix, card.x, card.y)
        if not (0 <= point[0] < img.width and 0 <= point[1] < img.height):
            raise ValueError(f'点击坐标超出客户区: {point}')
        log(f'  -> face={card.face} client=({point[0]:.0f},{point[1]:.0f}) background')
        if self.live and not stop_requested():
            self.pending = expected, _signature(view), card, time.monotonic()
            self.stable = None
            self.final_pick = len(view.cards) == 1 and not expected
            if self.final_pick:
                self.finish_after = time.monotonic() + 5.0
            # Never skip tray verification. Start checking a little earlier
            # on quiet moves, leaving extra time for crowded tray animations.
            if sum(expected.values()) < len(view.tray):
                self.settle_delay = .90
            else:
                self.settle_delay = .46 if len(view.tray) >= 4 else .37
            click(win.hwnd, *point)
            self.step += 1
        return True

    def run(self):
        DATA.mkdir(parents=True, exist_ok=True)
        log(f'=== autoplay mode={"live" if self.live else "dry"} ===')
        stalls = 0
        capture_session = WgcWindowCapture()
        reader = Win32WindowReader(capture=capture_session)
        try:
            while not self.live or not stop_requested():
                try:
                    try:
                        win, img = capture(reader)
                    except (OSError, RuntimeError):
                        capture_session.close()
                        raise
                    popup, board = popup_state(img), looks_like_board(img)
                    if self.live and not self.final_pick and self.handle_page(win, img, popup, board):
                        stalls = 0
                        time.sleep(max(1.5, self.settle_delay))
                        continue
                    if board and popup is None and self.play(win, img):
                        stalls = 0
                        if self.live:
                            time.sleep(self.settle_delay)
                            continue
                    if self.final_pick and not board and stalls >= 2 and time.monotonic() >= self.finish_after:
                        img.save(DATA / 'autoplay-result.png')
                        log('board ended after final triple; captured result for verification')
                        break
                    if not self.live:
                        log(f'dry frame: board={board} popup={popup} (no click)')
                        break
                except (OSError, ValueError, RuntimeError) as error:
                    log(f'frame unavailable: {error}')
                    if not self.live:
                        break
                stalls += 1
                if stalls >= (110 if self.in_ad else 12):
                    try:
                        _, img = capture(reader)
                        img.save(DATA / 'autoplay-stalled.png')
                    except (OSError, RuntimeError):
                        pass
                    log(f'no verified action after {stalls} captures; stopped')
                    break
                # Poll a moving tray sooner. Still require the predicted tray
                # or a confirmed stable transition before the next click.
                fast = self.pending and not self.final_pick and stalls <= 4 and not self.in_ad
                time.sleep(.09 if fast else 1.05)
        finally:
            try:
                capture_session.close()
            finally:
                self.close_session()
                log('=== autoplay end ===')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', nargs='?', choices=('dry', 'live'), default='dry')
    parser.add_argument('--single-attempt', action='store_true',
                        help='board only, no items, speculative picks, navigation or revival')
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if getattr(stream, 'reconfigure', None):
            stream.reconfigure(encoding='utf-8', errors='replace')
    AutoPlayer(live=args.mode == 'live', single_attempt=args.single_attempt).run()

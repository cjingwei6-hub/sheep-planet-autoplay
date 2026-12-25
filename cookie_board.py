"""Gold biscuit skin with rounded edges and a single continuous tray."""
import cv2
import numpy as np
from experiments.public_rollout.screen_vision import (
    Card, StackCard, Observation, _center_match, _quadrants, _striped, stack_mask,
)
from experiments.public_rollout.blind_rims import read_rim, read_stack
from experiments.public_rollout.screen_lightning import observe_lightning
from tray_check import TrayReader


def cookie_rim(rgb):
    if rgb.shape[:2] != (1681, 900):
        return False
    band = rgb[1295:1326, 70:830]
    gold = cv2.inRange(band, (235, 190, 74), (255, 242, 163))
    return (gold.mean(axis=1) > 160).sum() >= 6


def cells(frame):
    rgb = np.asarray(frame)
    result = []
    empty = False
    for i in range(7):
        x = round(49 + (i+.5)*802/7)
        inner = rgb[1350:1422, x-34:x+34]
        pale = cv2.inRange(inner, (235, 222, 163), (255, 255, 206))
        if pale.mean() > 228:
            empty = True
            continue
        if empty or inner.std(axis=(0,1)).max() < 10:
            raise ValueError('饼干底槽尚未稳定')
        result.append((x-55, 1328, x+55, 1440))
    return result


def shapes(frame):
    rgb = np.asarray(frame)
    mask = cv2.inRange(rgb[280:1285,64:-64], (231,186,62), (255,249,181))
    contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    for x,y,w,h in sorted(map(cv2.boundingRect,contours), key=lambda b:(b[1],b[0])):
        if 62 <= w <= 100 and 1.01*w <= h <= 1.19*w:
            cx,cy = round(x+64+w/2), round(y+280+h/2-4)
            reserve = abs(cy-1222) < 24 and abs(cx-450) <= 137
            yield cx, cy, round(w/.90), reserve


def samples(frame):
    rgb = np.asarray(frame)
    for x,y,size,_ in shapes(frame):
        half = size//2
        yield rgb[y-half:y+half, x-half:x+half]
    for l,t,r,b in cells(frame):
        yield rgb[t:b,l:r]


def observe(frame, refs):
    rgb = np.asarray(frame)
    roi = rgb[280:-396,64:-64]
    library = np.full((16,32,32,3), (255,0,255), dtype=np.uint8)
    library[:len(refs)] = refs
    reader = TrayReader(range(1,17), library)
    tray = []
    for x0,y0,x1,y1 in cells(frame):
        crop = cv2.resize(rgb[y0:y1,x0:x1],(24,24),interpolation=cv2.INTER_AREA)
        sample = crop[3:-3,3:-3].astype(np.float32).reshape(-1)*.6
        errors = np.sqrt(np.mean((reader.refs-sample)**2,axis=1))
        i,j = np.argsort(errors)[:2]
        if errors[i] > 33 or errors[j]-errors[i] < 6:
            raise ValueError(f'饼干底槽第 {len(tray)+1} 格图案无法确认')
        tray.append(int(i)+1)
    boxes = list(shapes(frame))
    sizes = [s for _,_,s,r in boxes if not r]
    pitch = round(np.median(sizes)) if sizes else 94
    cards = []
    dark = stack_mask(roi, True)
    for x,y,size,reserve in boxes:
        face,error,margin,_ = _center_match(roi,(x,y),size,library)
        if error > 24 or margin < 5:
            continue
        rim = None if reserve else read_rim(rgb,x,y,pitch)
        stack = None if reserve else read_stack(rgb,x,y,pitch)
        if rim or stack or (not reserve and _striped(dark,x-64,y-280,pitch)):
            cards.append(StackCard(x,y,face,blind=True,rim=rim,stack=stack))
        else:
            cards.append(Card(x,y,face,reserve=reserve))
    active = [i for i,c in enumerate(cards) if not c.reserve]
    scale = 16 / pitch
    positions = [((cards[i].x-64)*scale-8,(cards[i].y-280)*scale-8,cards[i].face)
                 for i in active]
    quads = np.concatenate([library[:,y:y+12,x:x+12]
                           for y in (2,18) for x in (2,18)]).reshape(64,-1).astype(np.float32)
    for x,y,face,parents in _quadrants(roi,quads,positions,pitch,verified=True):
        active.append(len(cards))
        cards.append(Card(round((x+8)/scale+64),round((y+8)/scale+280),
                          face,tuple(active[p] for p in parents)))
    return observe_lightning(frame,Observation(tuple(cards),tuple(tray),pitch))

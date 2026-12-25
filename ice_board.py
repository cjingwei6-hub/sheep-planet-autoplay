"""Register the blue ice tray and reuse plain icons without learning its fill."""
import cv2
import numpy as np
from PIL import Image


def measure(img):
    rgb = np.asarray(img)
    height,width = rgb.shape[:2]
    sky = rgb[height//4:height*7//10:5,::5]
    if cv2.inRange(sky,(196,216,247),(208,225,255)).mean() < 76:
        return None
    y0 = int(height*.73)
    band = rgb[y0:int(height*.91)]
    mask = cv2.inRange(band,(146,175,205),(255,255,255))
    contours = cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)[0]
    boxes = [(x,y,w,h) for x,y,w,h in map(cv2.boundingRect,contours)
             if .89*width < w < .99*width and .19*w < h < .29*w]
    if not boxes:
        return None
    x,y,w,h = max(boxes,key=lambda b:b[2])
    scale = 802/(w*.945)
    cx,cy = width/2, y0+y+.119*w
    return np.array([[scale,0,450-cx*scale],[0,scale,1372-cy*scale]])


def register(img,matrix):
    rgb = cv2.warpAffine(np.asarray(img),matrix,(900,1681),flags=cv2.INTER_CUBIC)
    roi = rgb[280:1285,64:-64]
    r,g,b = roi.astype(np.int16).transpose(2,0,1)
    bright = (b>=231)&(g>=181)&(r>=91)&(b>r)&~((r>=196)&(r<=209)&(g>=215)&(g<=226))
    dark = (b>=125)&(b<=169)&(g>=99)&(g<156)&(r>=61)&(r<=149)&(b>=r)
    roi[bright]=(245,253,205)
    roi[dark]=(147,153,123)
    # The blue tray has a continuous rim. Keep every occupied icon at its
    # registered location, separating its edges for the existing tray reader.
    raw = rgb[1310:1424].copy()
    rgb[1315:1442]=(120,70,28)
    empty = False
    for i in range(7):
        x = round(49+(i+.5)*802/7)
        # The artwork is centred about five pixels above the tray midpoint.
        # Keep the full 114-pixel icon scale for both matching and verification.
        patch = cv2.resize(raw[:,x-57:x+57],(104,103),interpolation=cv2.INTER_AREA)
        core = patch[15:-15,15:-15]
        if cv2.inRange(core,(121,196,236),(159,221,255)).mean()>230:
            empty = True
            continue
        if empty or core.std(axis=(0,1)).max()<9:
            raise ValueError('冰蓝底槽仍在变化')
        fill = cv2.inRange(patch,(133,188,220),(255,255,255))
        patch[fill>0]=(245,253,205)
        patch[[0,-1],:] = (245,253,205)
        patch[:,[0,-1]] = (245,253,205)
        rgb[1320:1423,x-52:x+52]=patch
    out=Image.fromarray(rgb)
    out.info['small_snapshot']=img.width<720
    return out

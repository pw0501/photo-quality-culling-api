"""Advisory diagnostics on the oriented analysis raster. No original pixels leave the Actor."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import math

import cv2
import numpy as np

cv2.setNumThreads(1)


def _pct(mask):
    return round(float(mask.mean()) * 100, 2) if mask.size else None


def _line_consensus(lines):
    """Length-weighted inlier test. Entries are (angle, span, normalized endpoints)."""
    if not lines:
        return None, 0.0, None
    modes = sorted(lines, key=lambda l: l[1], reverse=True)[:32]
    center = max(modes, key=lambda m: sum(s for a, s, _ in modes if abs(a - m[0]) <= 1.2))
    group = [l for l in modes if abs(l[0] - center[0]) <= 1.2]
    weight = sum(l[1] for l in group)
    confidence = weight / sum(l[1] for l in modes) * min(1, weight / .85)
    if confidence < .62 or group[0][1] < .32:
        return None, round(confidence, 2), None
    return round(sum(a * s for a, s, _ in group) / weight, 2), round(confidence, 2), group[0][2]


def alignment(gray):
    """Estimate roll from long edges. Positive angles are clockwise in image coordinates."""
    h, w = gray.shape
    horizontal, vertical = [], []
    if min(h, w) >= 64:
        lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(gray)[0]
        for x1, y1, x2, y2 in ([] if lines is None else lines.reshape(-1, 4).tolist()):
            angle = (math.degrees(math.atan2(y2 - y1, x2 - x1)) + 90) % 180 - 90
            endpoints = [round(x1/w, 4), round(y1/h, 4), round(x2/w, 4), round(y2/h, 4)]
            if abs(angle) <= 15 and abs(x2-x1) >= .25*w and .06 < (y1+y2)/(2*h) < .94:
                horizontal.append((angle, abs(x2-x1)/w, endpoints))
            elif abs(angle) >= 75 and abs(y2-y1) >= .28*h and .04 < (x1+x2)/(2*w) < .96:
                vertical.append((angle - math.copysign(90, angle), abs(y2-y1)/h, endpoints))
    horizon, hc, hline = _line_consensus(horizontal)
    upright, vc, vline = _line_consensus(vertical)
    left = [l for l in vertical if l[2][0]+l[2][2] < .8]
    right = [l for l in vertical if l[2][0]+l[2][2] > 1.2]
    la, _, ll = _line_consensus(left)
    ra, _, rl = _line_consensus(right)
    spread = round(abs(la-ra), 2) if la is not None and ra is not None else None
    perspective = spread is not None and spread >= 4
    conflict = horizon is not None and upright is not None and abs(horizon-upright) > 2
    angle = horizon if horizon is not None else upright
    if conflict or (horizon is None and (perspective or horizontal)):
        angle = None
    confidence = (hc if horizon is not None else vc) if angle is not None else 0
    level = ('unknown' if angle is None else 'level' if abs(angle) <= .5 else
             'slight' if abs(angle) < 1.5 else 'review' if abs(angle) < 3 else 'strong')
    return dict(tiltDegrees=angle, rotationCorrectionDeg=-angle if angle is not None else None,
                tiltConfidence=confidence, tiltLevel=level, horizontalAngleDeg=horizon,
                verticalAngleDeg=upright, verticalDivergenceDeg=spread, perspectiveRisk=perspective,
                referenceLines=[line for line in (hline, ll, rl, vline if not (ll or rl) else None) if line])


@lru_cache(maxsize=1)
def _face_detector():
    # OpenCV on Windows may not decode a non-ASCII installation path.
    model = Path(cv2.data.haarcascades, 'haarcascade_frontalface_default.xml')
    detector = cv2.CascadeClassifier()
    storage = cv2.FileStorage(model.read_text(encoding='utf8'), cv2.FILE_STORAGE_MEMORY | cv2.FILE_STORAGE_READ)
    try:
        detector.read(storage.getFirstTopLevelNode())
    finally:
        storage.release()
    return detector


def _headroom(gray):
    h, w = gray.shape
    detector = _face_detector()
    if min(h, w) < 64 or detector.empty():
        return None, None
    faces = detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=6,
                                      minSize=(max(28, w//12),)*2)
    if not len(faces):
        return None, None
    return face_margin(faces, w, h)


def face_margin(faces, w, h):
    # Upper face box is a proxy. Hair and headwear may extend beyond it.
    x, y, fw, fh = map(int, max(faces, key=lambda box: box[2]*box[3]))
    return round(100 * max(0, y - .22*fh)/h, 2), [x/w, y/h, fw/w, fh/h]


def _region(mask, bright, dark):
    if not mask.any():
        return None
    return dict(highlights=_pct(bright[mask]), shadows=_pct(dark[mask]))


def _heat(mask):
    return cv2.resize(mask.astype(np.float32), (24, 16), interpolation=cv2.INTER_AREA)


def _tiles(matrix, threshold):
    # Sparse, normalized 24 x 16 display cells. No JPEG remeasurement in the browser.
    return np.flatnonzero(matrix >= threshold).tolist()


def inspect_photo(rgb, gray, saliency, foreground, *, portraits=True):
    h, w = gray.shape
    scale = min(1, 512 / max(w, h))
    small = cv2.resize(gray, (max(1, round(w*scale)), max(1, round(h*scale))),
                       interpolation=cv2.INTER_AREA)
    result = alignment(small)
    warnings = []
    if result['tiltLevel'] in ('review', 'strong'):
        warnings.append('tilt')
    if result['perspectiveRisk']:
        warnings.append('perspective')
    margin, face = _headroom(small) if portraits else (None, None)
    if margin is not None and margin < 3:
        warnings.append('headroom')

    studio = foreground is not None and .03 <= foreground.mean() <= .97
    if studio:
        subject = foreground
    else:
        subject = cv2.resize(saliency.astype(np.uint8), (w,h), interpolation=cv2.INTER_NEAREST).astype(bool)
    if gray.std() < 2 or not .005 < subject.mean() < .98:
        subject = np.zeros_like(gray, dtype=bool)
    bright, dark = gray >= 250, gray <= 5
    # Exclude the connected studio backdrop from alarms but show it on the full-frame map.
    meter = subject if studio and subject.any() else np.ones_like(bright)
    hi, lo = _heat(bright & meter), _heat(dark & meter)
    channel = rgb >= 254
    rgb_pct = [_pct(b[meter]) for b in channel.transpose(2, 0, 1)]
    single = channel.any(axis=2) & ~bright & meter
    color = _heat(single)
    local = _region(subject, bright, dark)
    if ((local and local['highlights'] >= 2) or _pct(bright & meter) >= 2
            or (_pct(bright & meter) >= .2 and hi.max() >= .35)):
        warnings.append('highlights')
    if ((local and local['shadows'] >= 5) or _pct(dark & meter) >= 5
            or (_pct(dark & meter) >= .5 and lo.max() >= .65)):
        warnings.append('shadows')
    if _pct(single) >= 1 and color.max() >= .35:
        warnings.append('channel')

    sh, sw = small.shape
    mask = cv2.resize(subject.astype(np.uint8), (sw,sh), interpolation=cv2.INTER_NEAREST)
    moments = cv2.moments(mask)
    center, thirds, edges = None, None, []
    if moments['m00']:
        cx = (moments['m10']/moments['m00'] + .5)/sw
        cy = (moments['m01']/moments['m00'] + .5)/sh
        center = [round(cx, 4), round(cy, 4)]
        thirds = round(100 * min(math.hypot(cx-x/3, cy-y/3) for x in (1,2) for y in (1,2)), 2)
        if studio:
            edges = [k for k, edge in zip(('top','bottom','left','right'),
                     (mask[0], mask[-1], mask[:,0], mask[:,-1])) if edge.mean() > .08]
    if edges:
        warnings.append('crop')
    energy = _heat(cv2.convertScaleAbs(cv2.Laplacian(small, cv2.CV_16S)))
    result.update(photographyWarnings=warnings, frameHighlightPct=_pct(bright), frameShadowPct=_pct(dark),
                  rgbClipPct=rgb_pct, subjectExposure=local,
                  backgroundExposure=_region(~subject, bright, dark) if local else None, subjectCenter=center,
                  subjectMethod='unknown' if not center else 'studio' if studio else 'saliency',
                  thirdsDistancePct=thirds, subjectEdgeContact=edges,
                  headroomPct=margin, faceBox=face,
                  overlayCells=dict(highlights=_tiles(_heat(bright), .1),
                                    shadows=_tiles(_heat(dark), .1),
                                    channel=_tiles(color, .1),
                                    focus=_tiles(energy, max(4., float(np.percentile(energy, 90))))))
    return result

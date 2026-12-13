"""High-precision NumPy + Pillow image quality, saliency focus, clustering color & recommendation engine."""

from __future__ import annotations

import base64
import hashlib
import io
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import cv2

from .memory import guard_decode
from .photography import inspect_photo
from PIL import ExifTags, Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = 100_000_000  # Prevent decompression bombs (~100MP max)

_EXIF_IFD_TAG = 0x8769
_GPS_IFD_TAG = 0x8825


@dataclass(frozen=True)
class AuditConfig:
    mode: str = 'general'
    min_width: int = 0
    min_height: int = 0
    extract_colors: bool = True
    detect_duplicates: bool = True
    duplicate_threshold: int = 8
    include_gps: bool = False
    sharpness_min: float = 0
    min_exposure_score: float = 0
    max_noise: float = 45
    min_white_pct: float = 85
    white_rgb: int = 240
    min_fill_pct: float = 0
    require_white: bool = False
    require_resolution: bool = False
    preview_edge: int = 192
    check_headroom: bool = True
    privacy_mode: bool = False

    def __post_init__(self) -> None:
        for value in (self.sharpness_min, self.min_exposure_score, self.max_noise,
                      self.min_white_pct, self.min_fill_pct):
            if not 0 <= value <= 100:
                raise ValueError('Quality thresholds must be between 0 and 100.')
        if not 200 <= self.white_rgb <= 255:
            raise ValueError('whiteMinRgb must be between 200 and 255.')

    @property
    def effective_min_width(self) -> int:
        if self.min_width > 0:
            return self.min_width
        if self.mode == 'ecommerce':
            return 1000
        if self.mode == 'strict':
            return 1920
        return 0

    @property
    def effective_min_height(self) -> int:
        if self.min_height > 0:
            return self.min_height
        if self.mode == 'ecommerce':
            return 1000
        if self.mode == 'strict':
            return 1080
        return 0

    @property
    def blur_threshold(self) -> float:
        if self.sharpness_min > 0:
            return self.sharpness_min
        if self.mode == 'strict':
            return 48.0
        if self.mode == 'ecommerce':
            return 42.0
        return 36.0


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, tuple) and len(value) == 2 and value[1]:
            return float(value[0]) / float(value[1])
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        text = value.decode('utf-8', errors='ignore')
    else:
        text = str(value)
    text = text.replace('\x00', '').strip()
    return text or None


def _dms_to_decimal(dms: Any, ref: str | None) -> float | None:
    if not dms or not isinstance(dms, (tuple, list)) or len(dms) < 3:
        return None
    d = _to_float(dms[0])
    m = _to_float(dms[1])
    s = _to_float(dms[2])
    if d is None or m is None or s is None:
        return None
    dec = d + (m / 60.0) + (s / 3600.0)
    if ref and str(ref).upper() in {'S', 'W'}:
        dec = -abs(dec)
    return round(dec, 6)


def _format_shutter(exposure_val: Any) -> tuple[str | None, float | None]:
    sec = _to_float(exposure_val)
    if sec is None or sec <= 0:
        return None, None
    if sec >= 1.0:
        return f'{sec:.1f}s', sec
    denom = round(1.0 / sec)
    label = f'1/{denom}s' if denom > 0 else f'{sec:.4f}s'
    return label, sec


def _extract_exif(raw_img: Image.Image, include_gps: bool = False) -> tuple[dict[str, Any], float | None]:
    """Extract key camera, lens, exposure, date, and GPS EXIF fields safely."""
    out: dict[str, Any] = {
        'cameraMake': None,
        'cameraModel': None,
        'lensModel': None,
        'iso': None,
        'fNumber': None,
        'shutterSpeed': None,
        'focalLengthMm': None,
        'dateTaken': None,
        'hasGps': False,
        'gpsLatitude': None,
        'gpsLongitude': None,
    }
    shutter_sec: float | None = None
    try:
        exif = raw_img.getexif()
        if not exif:
            return out, None

        base_map = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
        out['cameraMake'] = _clean_str(base_map.get('Make'))
        out['cameraModel'] = _clean_str(base_map.get('Model'))
        out['dateTaken'] = _clean_str(base_map.get('DateTime'))

        exif_ifd = exif.get_ifd(_EXIF_IFD_TAG) or {}
        if exif_ifd:
            sub_map = {ExifTags.TAGS.get(k, k): v for k, v in exif_ifd.items()}
            out['lensModel'] = _clean_str(sub_map.get('LensModel'))
            date_orig = _clean_str(sub_map.get('DateTimeOriginal'))
            if date_orig:
                out['dateTaken'] = date_orig

            iso_raw = sub_map.get('ISOSpeedRatings') or sub_map.get('PhotographicSensitivity')
            if isinstance(iso_raw, (tuple, list)) and iso_raw:
                iso_raw = iso_raw[0]
            iso_val = _to_float(iso_raw)
            out['iso'] = int(round(iso_val)) if iso_val is not None else None

            fnum = _to_float(sub_map.get('FNumber'))
            out['fNumber'] = round(fnum, 2) if fnum is not None else None

            shutter_str, shutter_sec = _format_shutter(sub_map.get('ExposureTime'))
            out['shutterSpeed'] = shutter_str

            fl = _to_float(sub_map.get('FocalLength'))
            out['focalLengthMm'] = round(fl, 1) if fl is not None else None

        gps_ifd = exif.get_ifd(_GPS_IFD_TAG) if include_gps else None
        if gps_ifd:
            gps_map = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
            lat = _dms_to_decimal(gps_map.get('GPSLatitude'), _clean_str(gps_map.get('GPSLatitudeRef')))
            lon = _dms_to_decimal(gps_map.get('GPSLongitude'), _clean_str(gps_map.get('GPSLongitudeRef')))
            if lat is not None and lon is not None:
                out['hasGps'] = True
                out['gpsLatitude'] = lat
                out['gpsLongitude'] = lon
    except Exception:
        pass

    return out, shutter_sec


def _resize_for_analysis(img: Image.Image, max_side: int = 1024) -> Image.Image:
    w, h = img.size
    if max(w, h) <= max_side:
        return img
    scale = max_side / float(max(w, h))
    new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    return img.resize(new_size, Image.Resampling.LANCZOS)


def _make_thumbnail_data_uri(rgb_img: Image.Image, max_side: int = 480, quality: int = 80) -> str:
    """Create a crisp base64 JPEG data URI for embedding inside REPORT.html."""
    thumb = _resize_for_analysis(rgb_img, max_side=max_side)
    buf = io.BytesIO()
    thumb.save(buf, format='JPEG', quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/jpeg;base64,{b64}'


def _score_from_lap_ten(lap_var: float, ten_mean: float) -> float:
    lap_norm = min(100.0, (math.log1p(max(0.0, lap_var)) / math.log1p(1800.0)) * 100.0)
    ten_norm = min(100.0, (math.log1p(max(0.0, ten_mean)) / math.log1p(140.0)) * 100.0)
    return round(0.60 * lap_norm + 0.40 * ten_norm, 1)


def _compute_saliency_and_focus(
    rgb_arr: np.ndarray,
    gray_arr: np.ndarray,
    blur_threshold: float,
) -> dict[str, Any]:
    """Compute saliency-guided subject/background masks, regional focus, bokeh & composition."""
    g = gray_arr.astype(np.float32)
    h, w = g.shape

    # 3x3 Laplacian
    lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4.0 * g[1:-1, 1:-1]
    lap_var_global = float(np.var(lap))

    # Sobel directional gradients
    gx = -g[:-2, :-2] + g[:-2, 2:] - 2.0 * g[1:-1, :-2] + 2.0 * g[1:-1, 2:] - g[2:, :-2] + g[2:, 2:]
    gy = -g[:-2, :-2] - 2.0 * g[:-2, 1:-1] - g[:-2, 2:] + g[2:, :-2] + 2.0 * g[2:, 1:-1] + g[2:, 2:]
    grad_mag = np.sqrt(gx * gx + gy * gy)
    ten_global = float(np.mean(grad_mag))
    global_sharpness = _score_from_lap_ten(lap_var_global, ten_global)

    # Motion blur vs defocus anisotropy check
    mean_gx = float(np.mean(np.abs(gx))) + 1e-4
    mean_gy = float(np.mean(np.abs(gy))) + 1e-4
    anisotropy = round(max(mean_gx, mean_gy) / min(mean_gx, mean_gy), 2)

    # Build 2D perceptual saliency map on interior grid (h-2, w-2)
    ih, iw = grad_mag.shape
    del gx, gy, g
    rgb_inner = rgb_arr[1:-1, 1:-1, :]

    bh = max(1, int(h * 0.08))
    bw = max(1, int(w * 0.08))
    border_pixels = np.concatenate(
        [
            rgb_arr[:bh, :, :].reshape(-1, 3),
            rgb_arr[h - bh :, :, :].reshape(-1, 3),
            rgb_arr[bh : h - bh, :bw, :].reshape(-1, 3),
            rgb_arr[bh : h - bh, w - bw :, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_median = np.median(border_pixels, axis=0).astype(np.float32)
    del border_pixels

    # Accumulate one channel at a time instead of allocating full RGB float arrays.
    color_dist = np.zeros((ih, iw), dtype=np.float32)
    scratch = np.empty_like(color_dist)
    for i in range(3):
        np.subtract(rgb_inner[:, :, i], bg_median[i], out=scratch)
        np.square(scratch, out=scratch)
        color_dist += scratch
    del scratch
    np.sqrt(color_dist, out=color_dist)
    cd_max = float(np.percentile(color_dist, 98)) + 1e-4
    color_dist /= cd_max
    color_sal = np.clip(color_dist, 0.0, 1.2, out=color_dist)

    ed_max = float(np.percentile(grad_mag, 98)) + 1e-4
    edge_sal = np.clip(grad_mag / ed_max, 0.0, 1.2)

    yy = np.linspace(-1.0, 1.0, ih, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, iw, dtype=np.float32)[None, :]
    center_prior = np.exp(-0.85 * (xx * xx + yy * yy))

    saliency = (0.45 * color_sal + 0.35 * edge_sal + 0.20) * (0.45 + 0.55 * center_prior)
    del color_sal, color_dist, edge_sal, center_prior
    sal_p40, sal_p72 = np.percentile(saliency, [40, 72])

    subject_mask = saliency >= sal_p72
    bg_mask = saliency <= sal_p40

    # Regional sharpness: subject vs background
    if np.sum(subject_mask) >= 64:
        subj_lap = float(np.var(lap[subject_mask]))
        subj_ten = float(np.mean(grad_mag[subject_mask]))
        subject_sharpness = _score_from_lap_ten(subj_lap, subj_ten)
    else:
        subject_sharpness = global_sharpness

    if np.sum(bg_mask) >= 64:
        bg_lap = float(np.var(lap[bg_mask]))
        bg_ten = float(np.mean(grad_mag[bg_mask]))
        bg_sharpness = _score_from_lap_ten(bg_lap, bg_ten)
    else:
        bg_sharpness = global_sharpness

    bokeh_ratio = round(subject_sharpness / max(bg_sharpness, 8.0), 2)

    # Bokeh-aware effective sharpness: protect shallow-DOF portraits/products where subject is sharp
    if subject_sharpness >= (blur_threshold + 10.0) and bokeh_ratio >= 1.45:
        effective_sharpness = round(max(global_sharpness, 0.78 * subject_sharpness + 0.22 * global_sharpness), 1)
        focus_diagnosis = 'sharp_subject_bokeh'
    elif bg_sharpness >= (subject_sharpness + 16.0) and subject_sharpness < (blur_threshold + 4.0):
        effective_sharpness = round(min(global_sharpness, subject_sharpness), 1)
        focus_diagnosis = 'back_focused'
    elif global_sharpness < blur_threshold:
        effective_sharpness = global_sharpness
        focus_diagnosis = 'motion_blur' if anisotropy >= 1.60 else 'defocus_blur'
    elif global_sharpness >= 72.0:
        effective_sharpness = global_sharpness
        focus_diagnosis = 'tack_sharp'
    else:
        effective_sharpness = global_sharpness
        focus_diagnosis = 'acceptable_focus'

    # Rule-of-thirds & framing balance composition score
    total_sal = float(np.sum(saliency)) + 1e-5
    cx_norm = float(np.sum(saliency * ((xx + 1.0) * 0.5)) / total_sal)
    cy_norm = float(np.sum(saliency * ((yy + 1.0) * 0.5)) / total_sal)
    # Distance to nearest rule-of-thirds power point or intentional dead-center symmetry
    thirds_pts = [(1 / 3, 1 / 3), (2 / 3, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2 / 3), (0.5, 0.5)]
    min_dist = min(math.hypot(cx_norm - px, cy_norm - py) for px, py in thirds_pts)
    edge_crowd = float(np.mean(saliency[: max(1, int(ih * 0.06)), :])) / (float(np.mean(saliency)) + 1e-5)

    if ten_global < 3.0:
        composition_score = 35.0
    else:
        placement_score = max(50.0, 100.0 - min_dist * 115.0)
        crowd_penalty = max(0.0, (edge_crowd - 1.15) * 18.0)
        sep_bonus = min(10.0, max(0.0, (bokeh_ratio - 1.0) * 7.0))
        composition_score = round(max(30.0, min(100.0, placement_score - crowd_penalty + sep_bonus)), 1)

    return {
        'sharpnessScore': effective_sharpness,
        'globalSharpness': global_sharpness,
        'subjectSharpness': subject_sharpness,
        'backgroundSharpness': bg_sharpness,
        'bokehRatio': bokeh_ratio,
        'focusDiagnosis': focus_diagnosis,
        'motionAnisotropy': anisotropy,
        'laplacianVariance': round(lap_var_global, 2),
        'tenengradMean': round(ten_global, 2),
        'compositionScore': composition_score,
        'subjectCentroid': [round(cx_norm, 3), round(cy_norm, 3)],
        'subjectMask': subject_mask,
        'bgMask': bg_mask,
    }


def _compute_exposure_and_histogram(
    rgb_arr: np.ndarray, gray_arr: np.ndarray, *, foreground: np.ndarray | None = None,
) -> dict[str, Any]:
    """Evaluate brightness, contrast, dynamic range, clipping, and 24-bin RGB/Luma histogram."""
    g = gray_arr.astype(np.float32)
    # A white backdrop is intentional. Keep a full-frame histogram for the preview,
    # but meter non-white pixels when the border suggests a studio background.
    scope = 'frame'
    if foreground is not None:
        if 0.03 <= foreground.mean() <= 0.97:
            g = g[foreground]
            scope = 'estimated_subject'
        else:
            scope = 'uncertain'
    mean_b = float(np.mean(g))
    std_c = float(np.std(g))
    total = float(g.size) if g.size else 1.0

    highlight_clip_pct = float(np.sum(g >= 250.0) / total * 100.0)
    shadow_clip_pct = float(np.sum(g <= 5.0) / total * 100.0)

    p02, p50, p98 = [float(v) for v in np.percentile(g, [2, 50, 98])]
    dynamic_range_span = round(p98 - p02, 1)

    brightness_penalty = 0.0
    if mean_b < 72.0:
        brightness_penalty = min(58.0, (72.0 - mean_b) * 1.15)
    elif mean_b > 192.0:
        brightness_penalty = min(62.0, (mean_b - 192.0) * 1.2)

    contrast_penalty = 0.0
    if std_c < 28.0:
        contrast_penalty = min(35.0, (28.0 - std_c) * 1.4)

    clip_penalty = 0.0
    if highlight_clip_pct > 8.0:
        clip_penalty += min(38.0, (highlight_clip_pct - 8.0) * 0.85)
    if shadow_clip_pct > 10.0:
        clip_penalty += min(35.0, (shadow_clip_pct - 10.0) * 0.8)

    exposure_score = round(max(0.0, min(100.0, 100.0 - brightness_penalty - contrast_penalty - clip_penalty)), 1)

    if mean_b > 202.0 or highlight_clip_pct > 22.0:
        exposure_status = 'overexposed'
    elif mean_b < 56.0 or shadow_clip_pct > 25.0:
        exposure_status = 'underexposed'
    elif std_c < 22.0:
        exposure_status = 'low_contrast'
    else:
        exposure_status = 'well_exposed'

    # Recommended EV compensation estimate
    target_mid = 126.0
    ev_shift = round(math.log2(max(12.0, target_mid) / max(12.0, mean_b)), 1)
    ev_shift = max(-2.5, min(2.5, ev_shift))

    # 24-bin normalized histogram (0-100) for Luma, R, G, B
    def _norm_hist(channel: np.ndarray) -> list[int]:
        counts = cv2.calcHist([channel], [0], None, [24], [0, 256]).ravel()
        peak = float(np.max(counts)) or 1.0
        return [int(round((float(c) / peak) * 100.0)) for c in counts]

    histogram = {
        'luma': _norm_hist(gray_arr),
        'r': _norm_hist(rgb_arr[:, :, 0]),
        'g': _norm_hist(rgb_arr[:, :, 1]),
        'b': _norm_hist(rgb_arr[:, :, 2]),
    }

    return {
        'exposureScope': scope,
        'exposureScore': exposure_score,
        'exposureStatus': exposure_status,
        'brightnessMean': round(mean_b, 1),
        'medianLuma': round(p50, 1),
        'contrastStd': round(std_c, 1),
        'dynamicRangeSpan': dynamic_range_span,
        'highlightClipPct': round(highlight_clip_pct, 2),
        'shadowClipPct': round(shadow_clip_pct, 2),
        'suggestedEvShift': ev_shift,
        'histogram': histogram,
    }


def _compute_noise(gray_img: Image.Image, gray_arr: np.ndarray) -> float:
    """Estimate sensor noise via residual between grayscale and 3x3 median filter in smooth areas."""
    med_img = gray_img.filter(ImageFilter.MedianFilter(size=3))
    med_arr = np.asarray(med_img, dtype=np.float32)
    residual = np.abs(gray_arr.astype(np.float32) - med_arr)

    p60 = float(np.percentile(residual, 60))
    flat_mask = residual <= max(p60, 1.0)
    sigma = float(np.mean(residual[flat_mask])) * 1.4826 if np.any(flat_mask) else 0.0
    return round(min(100.0, (sigma / 18.0) * 100.0), 1)


def _rgb_to_hsv_deg(r: float, g: float, b: float) -> tuple[float, float, float]:
    """Convert 0-255 RGB to (hue_deg 0-360, sat_pct 0-100, val_pct 0-100)."""
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(rf, gf, bf), min(rf, gf, bf)
    df = mx - mn
    if df == 0:
        h = 0.0
    elif mx == rf:
        h = (60.0 * ((gf - bf) / df) + 360.0) % 360.0
    elif mx == gf:
        h = (60.0 * ((bf - rf) / df) + 120.0) % 360.0
    else:
        h = (60.0 * ((rf - gf) / df) + 240.0) % 360.0
    s = 0.0 if mx == 0 else (df / mx) * 100.0
    v = mx * 100.0
    return round(h, 1), round(s, 1), round(v, 1)


def _hsv_deg_to_hex(h: float, s: float, v: float) -> str:
    """Convert (hue 0-360, sat 0-100, val 0-100) to #RRGGBB."""
    sf, vf = max(0.0, min(1.0, s / 100.0)), max(0.0, min(1.0, v / 100.0))
    c = vf * sf
    x = c * (1.0 - abs(((h / 60.0) % 2.0) - 1.0))
    m = vf - c
    if h < 60:
        rp, gp, bp = c, x, 0.0
    elif h < 120:
        rp, gp, bp = x, c, 0.0
    elif h < 180:
        rp, gp, bp = 0.0, c, x
    elif h < 240:
        rp, gp, bp = 0.0, x, c
    elif h < 300:
        rp, gp, bp = x, 0.0, c
    else:
        rp, gp, bp = c, 0.0, x
    ri, gi, bi = int(round((rp + m) * 255)), int(round((gp + m) * 255)), int(round((bp + m) * 255))
    return f'#{ri:02X}{gi:02X}{bi:02X}'


def _hue_to_color_name(h: float, s: float, v: float) -> str:
    """Return an expressive, accurate photography color family key."""
    if v < 16.0:
        return 'black'
    if s < 12.0:
        if v > 86.0:
            return 'white'
        return 'gray'
    if h < 14 or h >= 346:
        return 'red'
    if h < 28:
        return 'coral'
    if h < 45:
        return 'orange'
    if h < 66:
        return 'gold'
    if h < 150:
        return 'green'
    if h < 182:
        return 'teal'
    if h < 206:
        return 'cyan'
    if h < 252:
        return 'blue'
    if h < 292:
        return 'purple'
    return 'magenta'


def _cluster_dominant_color(pixels_rgb: np.ndarray, prefer_chromatic: bool = False) -> dict[str, Any]:
    """Extract true dominant perceptual color cluster medoid instead of muddy RGB mean."""
    pts = pixels_rgb.reshape(-1, 3).astype(np.float32)
    if pts.shape[0] == 0:
        return {'hex': '#808080', 'hue': 0.0, 'saturation': 0.0, 'brightness': 50.0, 'name': 'gray', 'sharePct': 0.0}

    # Subsample up to 4096 pixels deterministically for speed
    if pts.shape[0] > 4096:
        step = max(1, pts.shape[0] // 4096)
        pts = pts[::step]

    mx = np.max(pts, axis=1)
    mn = np.min(pts, axis=1)
    df = mx - mn
    sat = np.where(mx > 0, (df / np.maximum(mx, 1.0)) * 100.0, 0.0)
    val = (mx / 255.0) * 100.0

    # Vectorized hue 0..360
    r, g, b = pts[:, 0], pts[:, 1], pts[:, 2]
    safe_df = np.where(df > 0, df, 1.0)
    hue = np.zeros_like(mx)
    mask_r = (df > 0) & (mx == r)
    mask_g = (df > 0) & (mx == g) & (~mask_r)
    mask_b = (df > 0) & (~mask_r) & (~mask_g)
    hue[mask_r] = (60.0 * ((g[mask_r] - b[mask_r]) / safe_df[mask_r]) + 360.0) % 360.0
    hue[mask_g] = (60.0 * ((b[mask_g] - r[mask_g]) / safe_df[mask_g]) + 120.0) % 360.0
    hue[mask_b] = (60.0 * ((r[mask_b] - g[mask_b]) / safe_df[mask_b]) + 240.0) % 360.0

    # 15 perceptual buckets: 12 chromatic 30-deg hue bins + 3 achromatic bins (12=black, 13=gray, 14=white)
    chromatic_mask = (sat >= 15.0) & (val >= 16.0)
    bins = np.zeros(pts.shape[0], dtype=np.int32)
    bins[chromatic_mask] = (np.floor(((hue[chromatic_mask] + 15.0) % 360.0) / 30.0).astype(np.int32)) % 12
    achrom = ~chromatic_mask
    bins[achrom & (val < 20.0)] = 12
    bins[achrom & (val >= 20.0) & (val <= 84.0)] = 13
    bins[achrom & (val > 84.0)] = 14

    counts = np.bincount(bins, minlength=15)
    total_n = float(pts.shape[0])

    # If prefer_chromatic (e.g. Subject / Accent) and chromatic pixels represent >= 16% of region, pick top chromatic bin
    chrom_share = float(np.sum(counts[:12])) / total_n
    if prefer_chromatic and chrom_share >= 0.16:
        best_bin = int(np.argmax(counts[:12]))
    else:
        best_bin = int(np.argmax(counts))

    cluster_pts = pts[bins == best_bin]
    if cluster_pts.shape[0] == 0:
        cluster_pts = pts

    # Medoid / median RGB inside the winning homogeneous perceptual bin -> crisp, true color!
    med_rgb = np.median(cluster_pts, axis=0)
    cr, cg, cb = float(med_rgb[0]), float(med_rgb[1]), float(med_rgb[2])
    ch, cs, cv = _rgb_to_hsv_deg(cr, cg, cb)
    return {
        'hex': f'#{int(round(cr)):02X}{int(round(cg)):02X}{int(round(cb)):02X}',
        'hue': ch,
        'saturation': cs,
        'brightness': cv,
        'name': _hue_to_color_name(ch, cs, cv),
        'sharePct': round(float(counts[best_bin]) / total_n * 100.0, 1),
    }


def _hue_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


def _classify_harmony(subj: dict[str, Any], bg: dict[str, Any], accent: dict[str, Any]) -> str:
    if subj['saturation'] < 14.0 and bg['saturation'] < 14.0 and accent['saturation'] < 18.0:
        return 'achromatic'
    d_sb = _hue_diff(subj['hue'], bg['hue']) if (subj['saturation'] >= 14.0 and bg['saturation'] >= 14.0) else 0.0
    d_sa = _hue_diff(subj['hue'], accent['hue']) if (subj['saturation'] >= 14.0 and accent['saturation'] >= 18.0) else 0.0
    span = max(d_sb, d_sa)
    if span >= 150.0:
        return 'complementary'
    if 115.0 <= span < 150.0:
        return 'split_complementary'
    if 65.0 <= span < 115.0:
        return 'triadic'
    if 18.0 <= span < 65.0:
        return 'analogous'
    return 'monochromatic'


def _compute_color_metrics(
    analysis_rgb: Image.Image,
    subject_mask_full: np.ndarray,
    bg_mask_full: np.ndarray,
    extract_colors: bool,
) -> dict[str, Any]:
    """Compute colorfulness, unclipped WB cast, salient subject/bg/accent colors & color wheel harmony."""
    small = _resize_for_analysis(analysis_rgb, max_side=256)
    arr = np.asarray(small, dtype=np.float32)
    sh, sw, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    rg = r - g
    yb = 0.5 * (r + g) - b
    std_root = math.sqrt(float(np.var(rg)) + float(np.var(yb)))
    mean_root = math.sqrt(float(np.mean(rg)) ** 2 + float(np.mean(yb)) ** 2)
    colorfulness = round(std_root + 0.3 * mean_root, 1)

    # Measure White Balance strictly on unclipped midtones so blown highlights never fake a cool cast
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    clipped_ratio = float(np.mean((luma >= 242.0) | (luma <= 10.0)))
    mid_mask = (luma >= 38.0) & (luma <= 222.0)
    if np.sum(mid_mask) >= 100 and clipped_ratio < 0.60:
        rb_diff = float(np.mean(r[mid_mask] - b[mid_mask]))
        gm_diff = float(np.mean(g[mid_mask] - 0.5 * (r[mid_mask] + b[mid_mask])))
    else:
        rb_diff = 0.0 if clipped_ratio >= 0.60 else float(np.mean(r - b))
        gm_diff = 0.0

    if rb_diff > 15.0:
        color_temp = 'warm'
    elif rb_diff < -15.0:
        color_temp = 'cool'
    else:
        color_temp = 'neutral'

    # Estimated correlated color temperature (Kelvin approximation around 5500K daylight)
    kelvin_est = int(round(max(2800.0, min(9500.0, 5500.0 - rb_diff * 42.0))))

    if colorfulness < 12.0:
        vib_score = 55.0 + (colorfulness / 12.0) * 20.0
    elif colorfulness <= 85.0:
        vib_score = 80.0 + ((colorfulness - 12.0) / 73.0) * 20.0
    else:
        vib_score = max(65.0, 100.0 - (colorfulness - 85.0) * 0.4)

    cast_penalty = max(0.0, (abs(rb_diff) - 26.0) * 0.75) + max(0.0, (abs(gm_diff) - 20.0) * 0.6)
    if clipped_ratio >= 0.55:
        cast_penalty += 20.0
    color_score = round(max(20.0, min(100.0, vib_score - cast_penalty)), 1)

    # Downsample saliency masks to match `small` (sh, sw)
    subj_mask_img = Image.fromarray((subject_mask_full.astype(np.uint8) * 255)).resize(
        (sw, sh), Image.Resampling.NEAREST
    )
    bg_mask_img = Image.fromarray((bg_mask_full.astype(np.uint8) * 255)).resize(
        (sw, sh), Image.Resampling.NEAREST
    )
    sm = np.asarray(subj_mask_img) > 127
    bm = np.asarray(bg_mask_img) > 127

    overall_color = _cluster_dominant_color(arr, prefer_chromatic=False)
    subject_color = _cluster_dominant_color(arr[sm] if np.sum(sm) >= 32 else arr, prefer_chromatic=True)
    background_color = _cluster_dominant_color(arr[bm] if np.sum(bm) >= 32 else arr, prefer_chromatic=False)

    # Extract high-chroma Accent Color distinct from subject hue
    flat_pts = arr.reshape(-1, 3)
    mx = np.max(flat_pts, axis=1)
    mn = np.min(flat_pts, axis=1)
    sat_flat = np.where(mx > 0, ((mx - mn) / np.maximum(mx, 1.0)) * 100.0, 0.0)
    vivid_pts = flat_pts[sat_flat >= np.percentile(sat_flat, 82)]
    accent_color = _cluster_dominant_color(vivid_pts if vivid_pts.shape[0] >= 20 else flat_pts, prefer_chromatic=True)

    harmony = _classify_harmony(subject_color, background_color, accent_color)

    # Color wheel grading direction recommendation
    current_hue = subject_color['hue'] if subject_color['saturation'] >= 14.0 else overall_color['hue']
    current_sat = max(subject_color['saturation'], overall_color['saturation'])
    comp_hue = round((current_hue + 180.0) % 360.0, 1)

    if clipped_ratio >= 0.50:
        grading_style = 'recover_highlights_first'
        target_hue = 38.0
    elif rb_diff > 18.0:
        grading_style = 'cool_shadows_balance'
        target_hue = 202.0
    elif rb_diff < -18.0:
        grading_style = 'warm_highlights_balance'
        target_hue = 36.0
    elif colorfulness < 22.0:
        grading_style = 'boost_vibrance'
        target_hue = current_hue if current_sat >= 10.0 else 36.0
    else:
        grading_style = 'complementary_pop'
        target_hue = comp_hue

    color_wheel = {
        'currentHue': current_hue,
        'currentSaturation': round(current_sat, 1),
        'subjectHue': subject_color['hue'],
        'subjectSaturation': subject_color['saturation'],
        'backgroundHue': background_color['hue'],
        'backgroundSaturation': background_color['saturation'],
        'accentHue': accent_color['hue'],
        'accentSaturation': accent_color['saturation'],
        'complementaryHue': comp_hue,
        'gradingTargetHue': target_hue,
        'gradingTargetHex': _hsv_deg_to_hex(target_hue, 74.0, 90.0),
        'gradingTargetName': _hue_to_color_name(target_hue, 74.0, 90.0),
        'gradingStyle': grading_style,
        'harmony': harmony,
        'kelvinEstimate': kelvin_est,
    }

    dominant_colors: list[dict[str, Any]] = []
    if extract_colors:
        quantized = small.quantize(colors=5, method=Image.Quantize.MEDIANCUT)
        palette = quantized.getpalette() or []
        color_counts = quantized.getcolors() or []
        total_px = sum(count for count, _ in color_counts) or 1
        color_counts.sort(key=lambda x: x[0], reverse=True)
        for count, idx in color_counts[:5]:
            base = idx * 3
            if base + 2 < len(palette):
                pr, pg, pb = palette[base], palette[base + 1], palette[base + 2]
                dominant_colors.append(
                    {
                        'hex': f'#{pr:02X}{pg:02X}{pb:02X}',
                        'percentage': round(count / total_px * 100.0, 1),
                    }
                )

    return {
        'colorScore': color_score,
        'colorfulnessScore': colorfulness,
        'colorTemperature': color_temp,
        'kelvinEstimate': kelvin_est,
        'colorHarmony': harmony,
        'overallColor': overall_color,
        'subjectColor': subject_color,
        'backgroundColor': background_color,
        'accentColor': accent_color,
        'colorWheel': color_wheel,
        'dominantColors': dominant_colors,
    }


def _compute_resolution_score(width: int, height: int, config: AuditConfig) -> float:
    mp = (width * height) / 1_000_000.0
    target_mp = 2.0 if config.mode == 'strict' else (1.0 if config.mode == 'ecommerce' else 0.9)
    base = min(100.0, (math.log1p(mp * 4.0) / math.log1p(target_mp * 6.0)) * 100.0)
    return round(max(10.0, min(100.0, base)), 1)


def _subject_mask(rgb: np.ndarray) -> np.ndarray:
    """Remove only light pixels connected to the outside, retaining enclosed whites."""
    h, w = rgb.shape[:2]
    small = Image.fromarray(rgb)
    small.thumbnail((256, 256), Image.Resampling.BOX)
    pixels = np.asarray(small)
    edges = np.concatenate((pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]))
    # Adapt to light grey backgrounds without relaxing the separate border QA rule.
    floor = max(210, int(np.median(edges.min(axis=1))) - 15)
    light = (pixels.min(axis=2) >= floor) & (np.ptp(pixels, axis=2) <= 22)
    padded = np.pad(light.astype(np.uint8), 1, constant_values=1)
    cv2.floodFill(padded, None, (0, 0), 2, flags=4)
    subject = Image.fromarray((padded[1:-1, 1:-1] != 2).astype(np.uint8))
    return np.asarray(subject.resize((w, h), Image.Resampling.NEAREST), dtype=bool)


def _measure_product(rgb: np.ndarray) -> tuple[np.ndarray, dict]:
    mask = _subject_mask(rgb)
    h, w = mask.shape
    # Ignore isolated edge specks when locating the bounding rectangle.
    ys = np.flatnonzero(mask.sum(axis=1) >= max(1, w * 0.005))
    xs = np.flatnonzero(mask.sum(axis=0) >= max(1, h * 0.005))
    area = float(mask.mean())
    metrics = {'subjectAreaPct': None, 'subjectBoxPct': None, 'productFillPct': None}
    if len(xs) and len(ys) and 0.03 <= area <= 0.97:
        width = float(xs[-1] - xs[0] + 1) / w
        height = float(ys[-1] - ys[0] + 1) / h
        metrics.update(subjectAreaPct=round(area * 100, 2),
                       subjectBoxPct=round(width * height * 100, 2),
                       productFillPct=round(max(width, height) * 100, 2))
    return mask, metrics


def _compute_white_background(rgb_arr: np.ndarray, config: AuditConfig) -> tuple[float, bool]:
    h, w, _ = rgb_arr.shape
    bh = max(1, int(h * 0.05))
    bw = max(1, int(w * 0.05))

    top = rgb_arr[:bh, :, :].reshape(-1, 3)
    bottom = rgb_arr[h - bh :, :, :].reshape(-1, 3)
    left = rgb_arr[bh : h - bh, :bw, :].reshape(-1, 3)
    right = rgb_arr[bh : h - bh, w - bw :, :].reshape(-1, 3)
    border = np.concatenate([top, bottom, left, right], axis=0)

    is_near_white = border.min(axis=1) >= config.white_rgb
    pct = round(float(np.mean(is_near_white) * 100.0), 1)
    return pct, pct >= config.min_white_pct


def _compute_dhash(gray_img: Image.Image) -> str:
    resized = gray_img.resize((9, 8), Image.Resampling.LANCZOS)
    pixels = np.asarray(resized, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return f'{bits:016x}'


def hamming_distance(hex_a: str, hex_b: str) -> int:
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def _score_to_grade(score: float) -> str:
    if score >= 90.0:
        return 'A+'
    if score >= 80.0:
        return 'A'
    if score >= 68.0:
        return 'B'
    if score >= 50.0:
        return 'C'
    return 'D'


def _build_lightroom_recipe(
    *,
    exposure: dict[str, Any],
    sharpness_score: float,
    noise_level: float,
    colors: dict[str, Any],
) -> dict[str, Any]:
    """Generate concrete Lightroom / Capture One adjustment slider suggestions."""
    ev = exposure['suggestedEvShift']
    exp_status = exposure['exposureStatus']
    highlights = 0
    shadows = 0
    contrast = 0

    if exp_status == 'overexposed':
        highlights = -int(min(85, round(25 + exposure['highlightClipPct'] * 0.9)))
        ev = min(ev, -0.7)
    elif exp_status == 'underexposed':
        shadows = int(min(75, round(25 + exposure['shadowClipPct'] * 0.8)))
        ev = max(ev, 0.7)
    elif exp_status == 'low_contrast':
        contrast = 22
        ev = 0.0
    else:
        ev = 0.0 if abs(ev) < 0.25 else round(ev * 0.5, 1)
        if exposure['highlightClipPct'] > 3.0:
            highlights = -20
        if exposure['shadowClipPct'] > 3.0:
            shadows = 18

    sharpening = 40 if sharpness_score >= 70 else (58 if sharpness_score >= 38 else 25)
    denoise = int(round(min(65, max(0.0, (noise_level - 12.0) * 1.3))))
    vibrance = 16 if colors['colorfulnessScore'] < 24.0 else (0 if colors['colorfulnessScore'] <= 65.0 else -8)

    wheel = colors['colorWheel']
    return {
        'exposureEv': ev,
        'highlights': highlights,
        'shadows': shadows,
        'contrast': contrast,
        'sharpening': sharpening,
        'denoise': denoise,
        'vibrance': vibrance,
        'splitToneHue': int(round(wheel['gradingTargetHue'])),
        'splitToneHex': wheel['gradingTargetHex'],
    }


def _build_recommendations(
    *,
    issues: list[str],
    focus: dict[str, Any],
    blur_threshold: float,
    exposure: dict[str, Any],
    noise_level: float,
    width: int,
    height: int,
    config: AuditConfig,
    white_bg_pct: float,
    colors: dict[str, Any],
    recipe: dict[str, Any],
    exif_data: dict[str, Any],
    shutter_sec: float | None,
) -> list[str]:
    """Generate concrete, camera- & Lightroom-specific improvement advice."""
    tips: list[str] = []
    f_diag = focus['focusDiagnosis']
    sharp = focus['sharpnessScore']

    if 'blurry' in issues or f_diag == 'back_focused':
        fl = exif_data.get('focalLengthMm')
        shutter_str = exif_data.get('shutterSpeed')
        if f_diag == 'motion_blur':
            min_shutter = f'1/{max(125, int(round((fl or 50) * 2)))}s'
            shutter_note = f' (shot at {shutter_str})' if shutter_str else ''
            tips.append(
                f'Directional motion blur detected{shutter_note} (sharpness {sharp}/100). '
                f'Raise shutter speed to >= {min_shutter} or enable IBIS/tripod stabilization.'
            )
        elif f_diag == 'back_focused':
            tips.append(
                f'Missed focus / back-focus: background ({focus["backgroundSharpness"]}/100) is sharper than '
                f'the main subject ({focus["subjectSharpness"]}/100). Use Eye/Subject AF tracking or stop down aperture.'
            )
        else:
            tips.append(
                f'Out-of-focus lens softness (sharpness {sharp}/100 vs {blur_threshold:.0f} target). '
                'Stop down by 1–2 f-stops to deepen DOF, verify AF lock, or pick a sharper burst frame.'
            )
    elif f_diag == 'sharp_subject_bokeh':
        tips.append(
            f'Strong shallow-DOF separation ({focus["bokehRatio"]}x): subject is crisp ({focus["subjectSharpness"]}/100) '
            f'against smooth background bokeh ({focus["backgroundSharpness"]}/100).'
        )

    exp_status = exposure['exposureStatus']
    if exp_status == 'overexposed':
        tips.append(
            f'Blown highlights ({exposure["highlightClipPct"]}% clipped, mean {exposure["brightnessMean"]}/255). '
            f'Apply Exposure {recipe["exposureEv"]:+.1f} EV and Highlights {recipe["highlights"]} in RAW, or bracket -1.3 EV.'
        )
    elif exp_status == 'underexposed':
        tips.append(
            f'Underexposed shadows ({exposure["shadowClipPct"]}% crushed, mean {exposure["brightnessMean"]}/255). '
            f'Lift Exposure {recipe["exposureEv"]:+.1f} EV, Shadows +{recipe["shadows"]}, or add key/fill lighting.'
        )
    elif exp_status == 'low_contrast':
        tips.append(
            f'Flat dynamic range (contrast std {exposure["contrastStd"]}). '
            f'Apply Contrast +{recipe["contrast"]} and set crisp black/white anchor points.'
        )

    if 'high_noise' in issues:
        iso_note = f' at ISO {exif_data["iso"]}' if exif_data.get('iso') else ''
        tips.append(
            f'Elevated luminance grain ({noise_level}/100{iso_note}). '
            f'Run AI Denoise (~{recipe["denoise"]}%) and shoot 1–2 stops lower ISO with wider aperture.'
        )

    if 'low_resolution' in issues:
        tips.append(
            f'Dimensions ({width}×{height} px) fall below {config.effective_min_width or 1000}×{config.effective_min_height or 1000} px requirement. '
            'Export from full-res master or apply 2x super-resolution upscaling.'
        )

    if 'non_white_background' in issues:
        tips.append(
            f'Outer frame is {white_bg_pct}% near white (border target >= {config.min_white_pct:g}%). '
            'Mask subject and fill pure #FFFFFF backdrop for marketplace compliance.'
        )

    wheel = colors['colorWheel']
    if wheel['gradingStyle'] != 'recover_highlights_first' and colors['colorScore'] < 76.0:
        tips.append(
            f'Color balance (~{colors["kelvinEstimate"]}K, {colors["colorHarmony"].replace("_", " ")}): '
            f'grade shadows/accents toward {wheel["gradingTargetName"].title()} ({wheel["gradingTargetHue"]:.0f}° / {wheel["gradingTargetHex"]}).'
        )

    if not tips:
        tips.append('Review the original at full size before deciding.')

    return tips


def analyze_image_bytes(
    image_bytes: bytes,
    url: str,
    config: AuditConfig,
    include_thumbnail: bool = False,
) -> dict[str, Any] | tuple[dict[str, Any], str]:
    """Analyze a single image from raw bytes and return a flat, MCP-ready dictionary."""
    with Image.open(io.BytesIO(image_bytes), formats=('JPEG', 'PNG', 'WEBP', 'TIFF', 'BMP')) as raw_img:
        img_format = (raw_img.format or 'UNKNOWN').upper()
        exif_data, shutter_sec = ({}, None) if config.privacy_mode else _extract_exif(raw_img, config.include_gps)
        width, height = raw_img.size
        if width * height > Image.MAX_IMAGE_PIXELS:
            raise ValueError('Image exceeds 100 MP / 圖片超過一億像素')
        if raw_img.getexif().get(274) in (5, 6, 7, 8):
            width, height = height, width
        # Draft BEFORE load, transpose or RGB conversion. Keep original dimensions for QA.
        if img_format == 'JPEG':
            ratio = max(raw_img.size) / 1024
            if ratio >= 2:
                raw_img.draft('RGB', tuple(max(1, round(n / ratio)) for n in raw_img.size))
        guard_decode(raw_img.width * raw_img.height,
                     width * height if raw_img.info.get('progressive') else 0)
        raw_img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        with ImageOps.exif_transpose(raw_img) as img:
            if 'A' in img.getbands() or 'transparency' in img.info:
                with img.convert('RGBA') as rgba:
                    analysis_rgb = Image.new('RGB', rgba.size, 'white')
                    analysis_rgb.paste(rgba, mask=rgba.getchannel('A'))
            else:
                analysis_rgb = img.convert('RGB')

    with analysis_rgb, analysis_rgb.convert('L') as gray:
        return _score_photo(image_bytes, url, config, include_thumbnail, width, height,
                            img_format, exif_data, shutter_sec, analysis_rgb, gray)


def _exposure_limit(exposure, warnings):
    """Bound a high global score when localized clipping deserves inspection."""
    cap = 100.0
    if 'highlights' in warnings:
        cap = min(cap, max(82, 96 - exposure['highlightClipPct']))
    if 'shadows' in warnings:
        cap = min(cap, max(82, 96 - exposure['shadowClipPct'] * .6))
    if 'channel' in warnings:
        cap = min(cap, 96)
    return round(min(cap, exposure['exposureScore']), 1)


def _score_photo(image_bytes, url, config, include_thumbnail, width, height,
                 img_format, exif_data, shutter_sec, analysis_rgb, analysis_gray_img):
    file_size_bytes = len(image_bytes)
    megapixels = round(width * height / 1_000_000, 2)
    aspect_ratio = round(width / height, 3)
    orientation = 'landscape' if width > height else 'portrait' if height > width else 'square'
    analysis_gray_arr = np.asarray(analysis_gray_img, dtype=np.uint8)
    analysis_rgb_arr = np.asarray(analysis_rgb, dtype=np.uint8)
    focus = _compute_saliency_and_focus(analysis_rgb_arr, analysis_gray_arr, config.blur_threshold)
    sharpness_score = focus['sharpnessScore']
    composition_score = focus['compositionScore']

    white_bg_pct, is_white_bg = _compute_white_background(analysis_rgb_arr, config)
    foreground = None
    metrics = {'subjectAreaPct': None, 'subjectBoxPct': None, 'productFillPct': None}
    if config.mode == 'ecommerce' or config.min_fill_pct:
        foreground, metrics = _measure_product(analysis_rgb_arr)
        # Compliance thresholds should not change exposure or photographic scores.
        if config.mode != 'ecommerce' or (metrics['productFillPct'] is None and foreground.mean() > 0.97):
            foreground = None
    exposure = _compute_exposure_and_histogram(
        analysis_rgb_arr, analysis_gray_arr, foreground=foreground,
    )
    diagnostics = inspect_photo(analysis_rgb_arr, analysis_gray_arr, focus['subjectMask'], foreground,
                                portraits=config.check_headroom)
    raw_exposure = exposure['exposureScore']
    exposure['exposureScore'] = _exposure_limit(exposure, diagnostics['photographyWarnings'])
    noise_level = _compute_noise(analysis_gray_img, analysis_gray_arr)
    noise_score = round(max(0.0, 100.0 - noise_level), 1)

    colors = _compute_color_metrics(
        analysis_rgb,
        focus['subjectMask'],
        focus['bgMask'],
        extract_colors=config.extract_colors,
    )
    resolution_score = _compute_resolution_score(width, height, config)
    dhash = _compute_dhash(analysis_gray_img)

    issues: list[str] = []
    is_blurry = sharpness_score < config.blur_threshold or focus['focusDiagnosis'] == 'back_focused'
    if is_blurry:
        issues.append('blurry')

    if exposure['exposureStatus'] != 'well_exposed':
        issues.append(exposure['exposureStatus'])

    if exposure['exposureScore'] < config.min_exposure_score:
        issues.append('low_exposure_score')
    if noise_level > config.max_noise:
        issues.append('high_noise')

    # Listing requirements affect eligibility independently of the photographic score.
    compliance = []
    if config.require_resolution:
        if width < (config.effective_min_width or 1000) or height < (config.effective_min_height or 1000):
            compliance.append('low_resolution')
    if config.require_white and not is_white_bg:
        compliance.append('non_white_background')
    if config.min_fill_pct and (metrics['productFillPct'] or 0) < config.min_fill_pct:
        compliance.append('insufficient_product_fill')
    issues.extend(compliance)

    # Bottleneck-calibrated Overall Score:
    # Linear weighted base multiplied by critical focus/exposure bottleneck damping so unusable
    # blurry or blown-out rejects score realistically in the 28-45 range rather than 65-72.
    base_score = (
        0.38 * sharpness_score
        + 0.28 * exposure['exposureScore']
        + 0.12 * noise_score
        + 0.10 * colors['colorScore']
        + 0.07 * composition_score
        + 0.05 * resolution_score
    )

    bottleneck = 1.0
    if sharpness_score < config.blur_threshold:
        ratio = max(0.25, sharpness_score / max(1.0, config.blur_threshold))
        bottleneck *= 0.48 + 0.52 * (ratio ** 1.15)
    if exposure['exposureScore'] < 45.0:
        eratio = max(0.20, exposure['exposureScore'] / 45.0)
        bottleneck *= 0.52 + 0.48 * eratio

    # Severe clipping with poor exposure cannot be offset by crisp edges.
    if exposure['exposureScore'] < 35 and max(exposure['highlightClipPct'], exposure['shadowClipPct']) >= 40:
        bottleneck *= 0.8

    overall_score = base_score * bottleneck
    overall_score = round(max(5.0, min(100.0, overall_score)), 1)
    quality_grade = _score_to_grade(overall_score)

    hard_reject_issues = {'blurry', 'overexposed', 'underexposed'}

    if exposure['exposureScope'] == 'uncertain':
        issues.append('uncertain_foreground')
        verdict = 'review'
    elif (
        overall_score < 50.0
        or len(hard_reject_issues.intersection(issues)) >= 2
        or (is_blurry and sharpness_score < (config.blur_threshold - 2.0))
        or exposure['exposureScore'] < 30.0
    ):
        verdict = 'reject'
    elif issues or overall_score < 70.0:
        verdict = 'review'
    else:
        verdict = 'keep'

    recipe = _build_lightroom_recipe(
        exposure=exposure,
        sharpness_score=sharpness_score,
        noise_level=noise_level,
        colors=colors,
    )

    recommendations = _build_recommendations(
        issues=issues,
        focus=focus,
        blur_threshold=config.blur_threshold,
        exposure=exposure,
        noise_level=noise_level,
        width=width,
        height=height,
        config=config,
        white_bg_pct=white_bg_pct,
        colors=colors,
        recipe=recipe,
        exif_data=exif_data,
        shutter_sec=shutter_sec,
    )

    if 'insufficient_product_fill' in issues:
        recommendations.append('Check subject size or crop more tightly before publishing.')
    if 'low_exposure_score' in issues:
        recommendations.append('Check the exposure against the configured minimum.')
    result: dict[str, Any] = {
        **metrics,
        **diagnostics,
        'globalExposureScore': raw_exposure,
        'sha256': hashlib.sha256(image_bytes).hexdigest(),
        'minWhiteBackgroundPct': config.min_white_pct,
        'url': url,
        'status': 'ok',
        'verdict': verdict,
        'overallScore': overall_score,
        'qualityGrade': quality_grade,
        'issues': issues,
        'complianceIssues': compliance,
        'complianceStatus': ('review' if compliance else 'pass' if
                             config.require_white or config.require_resolution or config.min_fill_pct else 'not_checked'),
        'qualityIssues': [issue for issue in issues if issue not in compliance],
        'backgroundInfo': (not config.require_white and not is_white_bg and config.mode == 'ecommerce'),
        'recommendations': recommendations,
        'lightroomRecipe': recipe,
        'width': width,
        'height': height,
        'megapixels': megapixels,
        'aspectRatio': aspect_ratio,
        'orientation': orientation,
        'format': img_format,
        'fileSizeBytes': file_size_bytes,
        'sharpnessScore': sharpness_score,
        'subjectSharpness': focus['subjectSharpness'],
        'backgroundSharpness': focus['backgroundSharpness'],
        'bokehRatio': focus['bokehRatio'],
        'focusDiagnosis': focus['focusDiagnosis'],
        'isBlurry': is_blurry,
        'laplacianVariance': focus['laplacianVariance'],
        'tenengradMean': focus['tenengradMean'],
        'exposureScope': exposure['exposureScope'],
        'exposureScore': exposure['exposureScore'],
        'exposureStatus': exposure['exposureStatus'],
        'brightnessMean': exposure['brightnessMean'],
        'contrastStd': exposure['contrastStd'],
        'dynamicRangeSpan': exposure['dynamicRangeSpan'],
        'highlightClipPct': exposure['highlightClipPct'],
        'shadowClipPct': exposure['shadowClipPct'],
        'suggestedEvShift': exposure['suggestedEvShift'],
        'histogram': exposure['histogram'],
        'noiseLevel': noise_level,
        'noiseScore': noise_score,
        'colorScore': colors['colorScore'],
        'compositionScore': composition_score,
        'resolutionScore': resolution_score,
        'colorfulnessScore': colors['colorfulnessScore'],
        'colorTemperature': colors['colorTemperature'],
        'kelvinEstimate': colors['kelvinEstimate'],
        'colorHarmony': colors['colorHarmony'],
        'overallColor': colors['overallColor'],
        'subjectColor': colors['subjectColor'],
        'backgroundColor': colors['backgroundColor'],
        'accentColor': colors['accentColor'],
        'colorWheel': colors['colorWheel'],
        'dominantColors': colors['dominantColors'],
        'whiteBackgroundPct': white_bg_pct,
        'isWhiteBackground': is_white_bg,
        'perceptualHash': dhash,
        'duplicateGroupId': None,
        'isBestInGroup': True,
        **exif_data,
        'error': None,
    }

    if include_thumbnail:
        return result, _make_thumbnail_data_uri(analysis_rgb, max_side=config.preview_edge, quality=80 if config.preview_edge > 192 else 68)
    return result


def _compatible_colors(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Guard against grayscale hash collisions between different colorways."""
    for field in ('subjectColor', 'overallColor', 'accentColor'):
        left, right = a.get(field), b.get(field)
        if not left or not right:
            continue
        sat_a, sat_b = left['saturation'], right['saturation']
        if abs(sat_a - sat_b) > 40:
            return False
        if min(sat_a, sat_b) >= 20 and _hue_diff(left['hue'], right['hue']) > 30:
            return False
    return True


def annotate_duplicate_groups(items: list[dict[str, Any]], threshold: int = 8) -> int:
    """Match directly against a better candidate within the same SKU and variant."""
    scopes: dict[tuple, list[dict[str, Any]]] = {}
    for item in items:
        if item.get('status') == 'ok' and item.get('perceptualHash'):
            key = (item.get('sku'), item.get('variantId'))
            scopes.setdefault(key, []).append(item)

    group_counter = 0
    priority = {'keep': 2, 'review': 1, 'reject': 0}
    for candidates in scopes.values():
        candidates.sort(key=lambda x: (
            priority[x['verdict']], x['overallScore'], x['sharpnessScore'],
        ), reverse=True)
        leaders: list[dict[str, Any]] = []
        for candidate in candidates:
            for best in leaders:
                distance = hamming_distance(candidate['perceptualHash'], best['perceptualHash'])
                if distance > threshold or not _compatible_colors(candidate, best):
                    continue
                if not best.get('duplicateGroupId'):
                    group_counter += 1
                    best.update(duplicateGroupId=f'dup-{group_counter:03d}', duplicateSimilarityPct=100.0,
                                isBestInGroup=True)
                candidate.update(duplicateGroupId=best['duplicateGroupId'], isBestInGroup=False,
                                 duplicateSimilarityPct=round((64 - distance) / 64 * 100, 1))
                candidate['issues'].append('near_duplicate')
                if candidate['verdict'] == 'keep':
                    candidate['verdict'] = 'review'
                recs = candidate.setdefault('recommendations', [])
                recs[:] = [r for r in recs if r != 'Review the original at full size before deciding.']
                recs.append(f"Possible duplicate in {best['duplicateGroupId']}. Compare with {best['url']} before removing.")
                break
            else:
                leaders.append(candidate)
    return group_counter

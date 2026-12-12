"""Pure NumPy + Pillow image quality, EXIF, 6-score audit, thumbnail & recommendation engine."""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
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
        if self.mode == 'strict':
            return 48.0
        if self.mode == 'ecommerce':
            return 42.0
        return 35.0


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


def _format_shutter(exposure_val: Any) -> str | None:
    sec = _to_float(exposure_val)
    if sec is None or sec <= 0:
        return None
    if sec >= 1.0:
        return f'{sec:.1f}s'
    denom = round(1.0 / sec)
    return f'1/{denom}s' if denom > 0 else f'{sec:.4f}s'


def _extract_exif(raw_img: Image.Image) -> dict[str, Any]:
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
    try:
        exif = raw_img.getexif()
        if not exif:
            return out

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

            out['shutterSpeed'] = _format_shutter(sub_map.get('ExposureTime'))

            fl = _to_float(sub_map.get('FocalLength'))
            out['focalLengthMm'] = round(fl, 1) if fl is not None else None

        gps_ifd = exif.get_ifd(_GPS_IFD_TAG) or {}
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

    return out


def _resize_for_analysis(img: Image.Image, max_side: int = 1024) -> Image.Image:
    w, h = img.size
    if max(w, h) <= max_side:
        return img
    scale = max_side / float(max(w, h))
    new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    return img.resize(new_size, Image.Resampling.LANCZOS)


def _make_thumbnail_data_uri(rgb_img: Image.Image, max_side: int = 420, quality: int = 75) -> str:
    """Create a compact base64 JPEG data URI for embedding inside REPORT.html."""
    thumb = _resize_for_analysis(rgb_img, max_side=max_side)
    buf = io.BytesIO()
    thumb.save(buf, format='JPEG', quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/jpeg;base64,{b64}'


def _compute_sharpness_and_composition(gray: np.ndarray) -> tuple[float, float, float, float]:
    """Compute resolution-normalized sharpness + rule-of-thirds composition balance."""
    g = gray.astype(np.float32)

    lap = (
        g[:-2, 1:-1]
        + g[2:, 1:-1]
        + g[1:-1, :-2]
        + g[1:-1, 2:]
        - 4.0 * g[1:-1, 1:-1]
    )
    lap_var = float(np.var(lap))

    gx = (
        -g[:-2, :-2] + g[:-2, 2:]
        - 2.0 * g[1:-1, :-2] + 2.0 * g[1:-1, 2:]
        - g[2:, :-2] + g[2:, 2:]
    )
    gy = (
        -g[:-2, :-2] - 2.0 * g[:-2, 1:-1] - g[:-2, 2:]
        + g[2:, :-2] + 2.0 * g[2:, 1:-1] + g[2:, 2:]
    )
    grad_mag = np.sqrt(gx * gx + gy * gy)
    tenengrad_mean = float(np.mean(grad_mag))

    lap_norm = min(100.0, (math.log1p(lap_var) / math.log1p(1800.0)) * 100.0)
    ten_norm = min(100.0, (math.log1p(tenengrad_mean) / math.log1p(140.0)) * 100.0)
    sharpness_score = round(0.6 * lap_norm + 0.4 * ten_norm, 1)

    # Composition score: compare visual detail energy in the central 60% / rule-of-thirds
    # power zone against outer edges, plus check subject presence.
    gh, gw = grad_mag.shape
    total_energy = float(np.mean(grad_mag)) + 1e-6
    y1, y2 = int(gh * 0.18), max(int(gh * 0.82), int(gh * 0.18) + 1)
    x1, x2 = int(gw * 0.18), max(int(gw * 0.82), int(gw * 0.18) + 1)
    inner_energy = float(np.mean(grad_mag[y1:y2, x1:x2]))
    focus_ratio = inner_energy / total_energy  # >1.0 means subject detail sits nicely inside frame

    # Penalize completely blank/flat frames; reward strong interior subject framing
    if total_energy < 3.0:
        composition_score = 35.0
    else:
        ratio_score = min(100.0, max(45.0, 55.0 + (focus_ratio - 0.75) * 65.0))
        detail_bonus = min(15.0, (math.log1p(total_energy) / math.log1p(80.0)) * 15.0)
        composition_score = round(min(100.0, max(30.0, ratio_score * 0.85 + detail_bonus)), 1)

    return sharpness_score, round(lap_var, 2), round(tenengrad_mean, 2), composition_score


def _compute_exposure(gray: np.ndarray) -> dict[str, Any]:
    """Evaluate brightness, contrast, and highlight/shadow clipping."""
    g = gray.astype(np.float32)
    mean_b = float(np.mean(g))
    std_c = float(np.std(g))
    total = float(g.size) if g.size else 1.0

    highlight_clip_pct = float(np.sum(g >= 250.0) / total * 100.0)
    shadow_clip_pct = float(np.sum(g <= 5.0) / total * 100.0)

    brightness_penalty = 0.0
    if mean_b < 70.0:
        brightness_penalty = min(55.0, (70.0 - mean_b) * 1.1)
    elif mean_b > 195.0:
        brightness_penalty = min(55.0, (mean_b - 195.0) * 1.1)

    contrast_penalty = 0.0
    if std_c < 28.0:
        contrast_penalty = min(35.0, (28.0 - std_c) * 1.4)

    clip_penalty = 0.0
    if highlight_clip_pct > 10.0:
        clip_penalty += min(30.0, (highlight_clip_pct - 10.0) * 0.8)
    if shadow_clip_pct > 10.0:
        clip_penalty += min(30.0, (shadow_clip_pct - 10.0) * 0.8)

    exposure_score = round(max(0.0, min(100.0, 100.0 - brightness_penalty - contrast_penalty - clip_penalty)), 1)

    if mean_b > 205.0 or highlight_clip_pct > 25.0:
        exposure_status = 'overexposed'
    elif mean_b < 55.0 or shadow_clip_pct > 25.0:
        exposure_status = 'underexposed'
    elif std_c < 22.0:
        exposure_status = 'low_contrast'
    else:
        exposure_status = 'well_exposed'

    return {
        'exposureScore': exposure_score,
        'exposureStatus': exposure_status,
        'brightnessMean': round(mean_b, 1),
        'contrastStd': round(std_c, 1),
        'highlightClipPct': round(highlight_clip_pct, 2),
        'shadowClipPct': round(shadow_clip_pct, 2),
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
    """Return a clean machine-readable color family name."""
    if v < 16.0:
        return 'black'
    if s < 12.0:
        if v > 85.0:
            return 'white'
        return 'gray'
    if h < 15 or h >= 345:
        return 'red'
    if h < 42:
        return 'orange'
    if h < 68:
        return 'yellow'
    if h < 155:
        return 'green'
    if h < 195:
        return 'cyan'
    if h < 250:
        return 'blue'
    if h < 290:
        return 'purple'
    return 'magenta'


def _summarize_region_color(region_rgb: np.ndarray) -> dict[str, Any]:
    """Summarize a region's representative color, preferring chromatic pixels when present."""
    pixels = region_rgb.reshape(-1, 3).astype(np.float32)
    if pixels.size == 0:
        return {'hex': '#808080', 'hue': 0.0, 'saturation': 0.0, 'brightness': 50.0, 'name': 'gray'}

    mx = np.max(pixels, axis=1)
    mn = np.min(pixels, axis=1)
    chroma = mx - mn
    # Weight chromatic pixels slightly higher so subject color isn't washed out by neutral shadows
    weights = 1.0 + (chroma / 255.0) * 2.5
    mean_rgb = np.average(pixels, axis=0, weights=weights)
    r, g, b = float(mean_rgb[0]), float(mean_rgb[1]), float(mean_rgb[2])
    h, s, v = _rgb_to_hsv_deg(r, g, b)
    hex_code = f'#{int(round(r)):02X}{int(round(g)):02X}{int(round(b)):02X}'
    return {
        'hex': hex_code,
        'hue': h,
        'saturation': s,
        'brightness': v,
        'name': _hue_to_color_name(h, s, v),
    }


def _compute_color_metrics(rgb_img: Image.Image, extract_colors: bool) -> dict[str, Any]:
    """Compute colorfulness, overall/subject/background colors, and color-wheel grading direction."""
    small = _resize_for_analysis(rgb_img, max_side=256)
    arr = np.asarray(small, dtype=np.float32)
    h_px, w_px, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    rg = r - g
    yb = 0.5 * (r + g) - b
    std_root = math.sqrt(float(np.var(rg)) + float(np.var(yb)))
    mean_root = math.sqrt(float(np.mean(rg)) ** 2 + float(np.mean(yb)) ** 2)
    colorfulness = round(std_root + 0.3 * mean_root, 1)

    luma = 0.299 * r + 0.587 * g + 0.114 * b
    mid_mask = (luma >= 40.0) & (luma <= 220.0)
    if np.any(mid_mask):
        rb_diff = float(np.mean(r[mid_mask] - b[mid_mask]))
    else:
        rb_diff = float(np.mean(r - b))

    if rb_diff > 14.0:
        color_temp = 'warm'
    elif rb_diff < -14.0:
        color_temp = 'cool'
    else:
        color_temp = 'neutral'

    if colorfulness < 12.0:
        vib_score = 55.0 + (colorfulness / 12.0) * 20.0
    elif colorfulness <= 85.0:
        vib_score = 80.0 + ((colorfulness - 12.0) / 73.0) * 20.0
    else:
        vib_score = max(65.0, 100.0 - (colorfulness - 85.0) * 0.4)

    cast_penalty = max(0.0, (abs(rb_diff) - 28.0) * 0.7)
    color_score = round(max(20.0, min(100.0, vib_score - cast_penalty)), 1)

    # Region-based color breakdown: overall, center subject (50%), outer background (15% frame)
    overall_color = _summarize_region_color(arr)

    y1, y2 = int(h_px * 0.25), max(int(h_px * 0.75), int(h_px * 0.25) + 1)
    x1, x2 = int(w_px * 0.25), max(int(w_px * 0.75), int(w_px * 0.25) + 1)
    subject_color = _summarize_region_color(arr[y1:y2, x1:x2, :])

    bh = max(1, int(h_px * 0.15))
    bw = max(1, int(w_px * 0.15))
    bg_pixels = np.concatenate(
        [
            arr[:bh, :, :].reshape(-1, 3),
            arr[h_px - bh :, :, :].reshape(-1, 3),
            arr[bh : h_px - bh, :bw, :].reshape(-1, 3),
            arr[bh : h_px - bh, w_px - bw :, :].reshape(-1, 3),
        ],
        axis=0,
    )
    background_color = _summarize_region_color(bg_pixels)

    # Color wheel grading direction recommendation
    current_hue = subject_color['hue'] if subject_color['saturation'] >= 14.0 else overall_color['hue']
    current_sat = max(subject_color['saturation'], overall_color['saturation'])
    comp_hue = round((current_hue + 180.0) % 360.0, 1)

    if rb_diff > 18.0:
        grading_style = 'cool_shadows_balance'
        target_hue = 200.0  # Cool teal/cyan shadow counter-balance
    elif rb_diff < -18.0:
        grading_style = 'warm_highlights_balance'
        target_hue = 38.0  # Warm golden amber highlight balance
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
        'backgroundHue': background_color['hue'],
        'complementaryHue': comp_hue,
        'gradingTargetHue': target_hue,
        'gradingTargetHex': _hsv_deg_to_hex(target_hue, 72.0, 88.0),
        'gradingTargetName': _hue_to_color_name(target_hue, 72.0, 88.0),
        'gradingStyle': grading_style,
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
        'overallColor': overall_color,
        'subjectColor': subject_color,
        'backgroundColor': background_color,
        'colorWheel': color_wheel,
        'dominantColors': dominant_colors,
    }


def _compute_resolution_score(width: int, height: int, config: AuditConfig) -> float:
    """Score resolution readiness (0-100) relative to target mode."""
    mp = (width * height) / 1_000_000.0
    target_mp = 2.0 if config.mode == 'strict' else (1.0 if config.mode == 'ecommerce' else 0.9)
    base = min(100.0, (math.log1p(mp * 4.0) / math.log1p(target_mp * 6.0)) * 100.0)
    min_w = config.effective_min_width
    min_h = config.effective_min_height
    if (min_w > 0 and width < min_w) or (min_h > 0 and height < min_h):
        base = min(base, 55.0)
    return round(max(10.0, min(100.0, base)), 1)


def _compute_white_background(rgb_arr: np.ndarray) -> tuple[float, bool]:
    """Check outer 5% border frame for near-white background compliance (e-commerce QA)."""
    h, w, _ = rgb_arr.shape
    bh = max(1, int(h * 0.05))
    bw = max(1, int(w * 0.05))

    top = rgb_arr[:bh, :, :].reshape(-1, 3)
    bottom = rgb_arr[h - bh :, :, :].reshape(-1, 3)
    left = rgb_arr[bh : h - bh, :bw, :].reshape(-1, 3)
    right = rgb_arr[bh : h - bh, w - bw :, :].reshape(-1, 3)
    border = np.concatenate([top, bottom, left, right], axis=0)

    is_near_white = (border[:, 0] >= 240) & (border[:, 1] >= 240) & (border[:, 2] >= 240)
    pct = round(float(np.mean(is_near_white) * 100.0), 1)
    return pct, pct >= 85.0


def _compute_dhash(gray_img: Image.Image) -> str:
    """Compute a 64-bit difference hash (dHash) as a 16-character hex string."""
    resized = gray_img.resize((9, 8), Image.Resampling.LANCZOS)
    pixels = np.asarray(resized, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return f'{bits:016x}'


def hamming_distance(hex_a: str, hex_b: str) -> int:
    """Compute Hamming distance between two 64-bit hex perceptual hashes."""
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def _build_recommendations(
    *,
    issues: list[str],
    sharpness_score: float,
    blur_threshold: float,
    exposure: dict[str, Any],
    noise_level: float,
    width: int,
    height: int,
    config: AuditConfig,
    white_bg_pct: float,
    color_temp: str,
    color_score: float,
) -> list[str]:
    """Generate concrete, actionable photography & e-commerce improvement tips."""
    tips: list[str] = []

    if 'blurry' in issues:
        tips.append(
            f'Focus is soft/blurry (sharpness {sharpness_score}/100 vs threshold {blur_threshold:.0f}). '
            'Use a faster shutter speed (>= 1/250s), verify autofocus lock, or select a sharper frame.'
        )

    exp_status = exposure['exposureStatus']
    if exp_status == 'overexposed':
        tips.append(
            f'Overexposed highlights (mean brightness {exposure["brightnessMean"]}/255, '
            f'{exposure["highlightClipPct"]}% clipped white). Reduce exposure by -1.0 to -1.5 EV or recover highlights in RAW.'
        )
    elif exp_status == 'underexposed':
        tips.append(
            f'Underexposed frame (mean brightness {exposure["brightnessMean"]}/255, '
            f'{exposure["shadowClipPct"]}% crushed shadows). Lift exposure by +1.0 EV, add fill light, or widen aperture.'
        )
    elif exp_status == 'low_contrast':
        tips.append(
            f'Flat tonal contrast (std {exposure["contrastStd"]}). Set proper black/white points or add +15–25 contrast/clarity in post.'
        )

    if 'high_noise' in issues:
        tips.append(
            f'High sensor noise ({noise_level}/100). Apply denoise in post-processing or shoot at a lower ISO with better lighting.'
        )

    if 'low_resolution' in issues:
        tips.append(
            f'Resolution ({width}x{height} px) is below target ({config.effective_min_width}x{config.effective_min_height} px). '
            'Re-export from original master or avoid heavy cropping.'
        )

    if 'non_white_background' in issues:
        tips.append(
            f'Border is only {white_bg_pct}% near-white (e-commerce target >= 85%). '
            'Use a pure white backdrop or apply automated background removal before listing.'
        )

    if color_score < 72.0 and color_temp in {'warm', 'cool'}:
        tips.append(
            f'Noticeable {color_temp} color cast detected. Check white balance calibration if accurate product/skin tones are required.'
        )

    if not tips:
        tips.append('Ready to publish — crisp focus, balanced exposure, clean noise floor, and solid framing.')

    return tips


def analyze_image_bytes(
    image_bytes: bytes,
    url: str,
    config: AuditConfig,
    include_thumbnail: bool = False,
) -> dict[str, Any] | tuple[dict[str, Any], str]:
    """Analyze a single image from raw bytes and return a flat, MCP-ready dictionary.

    When `include_thumbnail=True`, returns `(result_dict, thumbnail_data_uri)` so the
    caller can embed visual previews in REPORT.html without bloating the JSON dataset.
    """
    file_size_bytes = len(image_bytes)
    with Image.open(io.BytesIO(image_bytes)) as raw_img:
        img_format = (raw_img.format or 'UNKNOWN').upper()
        exif_data = _extract_exif(raw_img)
        img = ImageOps.exif_transpose(raw_img)
        width, height = img.size
        rgb_img = img.convert('RGB')

    megapixels = round((width * height) / 1_000_000.0, 2)
    aspect_ratio = round(width / height, 3) if height else 0.0
    if width > height:
        orientation = 'landscape'
    elif height > width:
        orientation = 'portrait'
    else:
        orientation = 'square'

    analysis_rgb = _resize_for_analysis(rgb_img, max_side=1024)
    analysis_gray_img = analysis_rgb.convert('L')
    analysis_gray_arr = np.asarray(analysis_gray_img, dtype=np.uint8)
    analysis_rgb_arr = np.asarray(analysis_rgb, dtype=np.uint8)

    sharpness_score, laplacian_var, tenengrad_mean, composition_score = _compute_sharpness_and_composition(
        analysis_gray_arr
    )
    exposure = _compute_exposure(analysis_gray_arr)
    noise_level = _compute_noise(analysis_gray_img, analysis_gray_arr)
    noise_score = round(max(0.0, 100.0 - noise_level), 1)
    colors = _compute_color_metrics(analysis_rgb, extract_colors=config.extract_colors)
    resolution_score = _compute_resolution_score(width, height, config)
    white_bg_pct, is_white_bg = _compute_white_background(analysis_rgb_arr)
    dhash = _compute_dhash(analysis_gray_img)

    issues: list[str] = []
    is_blurry = sharpness_score < config.blur_threshold
    if is_blurry:
        issues.append('blurry')

    if exposure['exposureStatus'] != 'well_exposed':
        issues.append(exposure['exposureStatus'])

    if noise_level > 45.0:
        issues.append('high_noise')

    min_w = config.effective_min_width
    min_h = config.effective_min_height
    if (min_w > 0 and width < min_w) or (min_h > 0 and height < min_h):
        issues.append('low_resolution')

    if config.mode == 'ecommerce' and not is_white_bg:
        issues.append('non_white_background')

    overall_score = (
        0.38 * sharpness_score
        + 0.28 * exposure['exposureScore']
        + 0.12 * noise_score
        + 0.10 * colors['colorScore']
        + 0.07 * composition_score
        + 0.05 * resolution_score
    )
    if 'low_resolution' in issues:
        overall_score -= 15.0
    if 'non_white_background' in issues:
        overall_score -= 15.0
    overall_score = round(max(0.0, min(100.0, overall_score)), 1)

    hard_reject_issues = {'blurry', 'overexposed', 'underexposed'}
    if config.mode == 'ecommerce':
        hard_reject_issues.add('low_resolution')

    if overall_score < 48.0 or (len(hard_reject_issues.intersection(issues)) >= 2):
        verdict = 'reject'
    elif is_blurry and sharpness_score < (config.blur_threshold - 4.0):
        verdict = 'reject'
    elif issues or overall_score < 68.0:
        verdict = 'review'
    else:
        verdict = 'keep'

    recommendations = _build_recommendations(
        issues=issues,
        sharpness_score=sharpness_score,
        blur_threshold=config.blur_threshold,
        exposure=exposure,
        noise_level=noise_level,
        width=width,
        height=height,
        config=config,
        white_bg_pct=white_bg_pct,
        color_temp=colors['colorTemperature'],
        color_score=colors['colorScore'],
    )

    result: dict[str, Any] = {
        'url': url,
        'status': 'ok',
        'verdict': verdict,
        'overallScore': overall_score,
        'issues': issues,
        'recommendations': recommendations,
        'width': width,
        'height': height,
        'megapixels': megapixels,
        'aspectRatio': aspect_ratio,
        'orientation': orientation,
        'format': img_format,
        'fileSizeBytes': file_size_bytes,
        'sharpnessScore': sharpness_score,
        'isBlurry': is_blurry,
        'laplacianVariance': laplacian_var,
        'tenengradMean': tenengrad_mean,
        'exposureScore': exposure['exposureScore'],
        'exposureStatus': exposure['exposureStatus'],
        'brightnessMean': exposure['brightnessMean'],
        'contrastStd': exposure['contrastStd'],
        'highlightClipPct': exposure['highlightClipPct'],
        'shadowClipPct': exposure['shadowClipPct'],
        'noiseLevel': noise_level,
        'noiseScore': noise_score,
        'colorScore': colors['colorScore'],
        'compositionScore': composition_score,
        'resolutionScore': resolution_score,
        'colorfulnessScore': colors['colorfulnessScore'],
        'colorTemperature': colors['colorTemperature'],
        'overallColor': colors['overallColor'],
        'subjectColor': colors['subjectColor'],
        'backgroundColor': colors['backgroundColor'],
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
        return result, _make_thumbnail_data_uri(analysis_rgb)
    return result


def annotate_duplicate_groups(items: list[dict[str, Any]], threshold: int = 8) -> int:
    """Cluster near-duplicate images via Union-Find on dHash Hamming distance.

    Marks the highest-scoring (tie-broken by sharpness) image in each cluster as
    `isBestInGroup = True` and flags other copies with `near_duplicate` + culling advice.
    """
    valid_indices = [i for i, item in enumerate(items) if item.get('status') == 'ok' and item.get('perceptualHash')]
    n = len(valid_indices)
    if n < 2:
        return 0

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    hashes = [items[idx]['perceptualHash'] for idx in valid_indices]
    for i in range(n):
        for j in range(i + 1, n):
            if hamming_distance(hashes[i], hashes[j]) <= threshold:
                union(i, j)

    clusters: dict[int, list[int]] = {}
    for local_i, orig_i in enumerate(valid_indices):
        root = find(local_i)
        clusters.setdefault(root, []).append(orig_i)

    group_counter = 0
    for members in clusters.values():
        if len(members) < 2:
            continue
        group_counter += 1
        group_id = f'dup-{group_counter:03d}'
        best_idx = max(
            members,
            key=lambda idx: (items[idx].get('overallScore', 0.0), items[idx].get('sharpnessScore', 0.0)),
        )
        best_url = items[best_idx].get('url', '')
        for idx in members:
            items[idx]['duplicateGroupId'] = group_id
            if idx == best_idx:
                items[idx]['isBestInGroup'] = True
            else:
                items[idx]['isBestInGroup'] = False
                if 'near_duplicate' not in items[idx]['issues']:
                    items[idx]['issues'].append('near_duplicate')
                if items[idx]['verdict'] == 'keep':
                    items[idx]['verdict'] = 'review'
                recs = items[idx].setdefault('recommendations', [])
                if recs == ['Ready to publish — crisp focus, balanced exposure, clean noise floor, and solid framing.']:
                    recs.clear()
                recs.append(
                    f'Near-duplicate in burst {group_id} — safe to cull and keep the sharper ★ Best in Group shot ({best_url}).'
                )

    return group_counter

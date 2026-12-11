"""Pure NumPy + Pillow image quality, sharpness, exposure, color & duplicate analysis engine."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = 100_000_000  # Prevent decompression bombs (~100MP max)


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


def _resize_for_analysis(img: Image.Image, max_side: int = 1024) -> Image.Image:
    w, h = img.size
    if max(w, h) <= max_side:
        return img
    scale = max_side / float(max(w, h))
    new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    return img.resize(new_size, Image.Resampling.LANCZOS)


def _compute_sharpness(gray: np.ndarray) -> tuple[float, float, float]:
    """Compute resolution-normalized sharpness using Laplacian variance and Sobel gradient."""
    g = gray.astype(np.float32)

    # 3x3 discrete Laplacian: [0, 1, 0; 1, -4, 1; 0, 1, 0]
    lap = (
        g[:-2, 1:-1]
        + g[2:, 1:-1]
        + g[1:-1, :-2]
        + g[1:-1, 2:]
        - 4.0 * g[1:-1, 1:-1]
    )
    lap_var = float(np.var(lap))

    # Sobel gradients (Tenengrad)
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

    # Calibrated logarithmic mapping to 0-100:
    # Heavily blurred images typically have lap_var < 25 and tenengrad < 15.
    # Crisp photos typically have lap_var 200-2000+ and tenengrad 35-150+.
    lap_norm = min(100.0, (math.log1p(lap_var) / math.log1p(1800.0)) * 100.0)
    ten_norm = min(100.0, (math.log1p(tenengrad_mean) / math.log1p(140.0)) * 100.0)
    score = round(0.6 * lap_norm + 0.4 * ten_norm, 1)
    return score, round(lap_var, 2), round(tenengrad_mean, 2)


def _compute_exposure(gray: np.ndarray) -> dict[str, Any]:
    """Evaluate brightness, contrast, and highlight/shadow clipping."""
    g = gray.astype(np.float32)
    mean_b = float(np.mean(g))
    std_c = float(np.std(g))
    total = float(g.size) if g.size else 1.0

    highlight_clip_pct = float(np.sum(g >= 250.0) / total * 100.0)
    shadow_clip_pct = float(np.sum(g <= 5.0) / total * 100.0)

    # Ideal midtone mean is roughly 90-170, ideal contrast std is roughly 35-75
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

    # Focus on the lower 60% of residuals (excluding strong real edges)
    p60 = float(np.percentile(residual, 60))
    flat_mask = residual <= max(p60, 1.0)
    sigma = float(np.mean(residual[flat_mask])) * 1.4826 if np.any(flat_mask) else 0.0
    # Normalize: sigma ~0 -> 0, sigma >= 18 -> 100
    return round(min(100.0, (sigma / 18.0) * 100.0), 1)


def _compute_color_metrics(rgb_img: Image.Image, extract_colors: bool) -> dict[str, Any]:
    """Compute Hasler-Susstrunk colorfulness, color temperature, and dominant hex palette."""
    small = _resize_for_analysis(rgb_img, max_side=256)
    arr = np.asarray(small, dtype=np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    rg = r - g
    yb = 0.5 * (r + g) - b
    std_root = math.sqrt(float(np.var(rg)) + float(np.var(yb)))
    mean_root = math.sqrt(float(np.mean(rg)) ** 2 + float(np.mean(yb)) ** 2)
    colorfulness = round(std_root + 0.3 * mean_root, 1)

    # Color temperature estimate from midtone R-B bias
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
        'colorfulnessScore': colorfulness,
        'colorTemperature': color_temp,
        'dominantColors': dominant_colors,
    }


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


def analyze_image_bytes(
    image_bytes: bytes,
    url: str,
    config: AuditConfig,
) -> dict[str, Any]:
    """Analyze a single image from raw bytes and return a flat, MCP-ready dictionary."""
    file_size_bytes = len(image_bytes)
    with Image.open(io.BytesIO(image_bytes)) as raw_img:
        img_format = (raw_img.format or 'UNKNOWN').upper()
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

    sharpness_score, laplacian_var, tenengrad_mean = _compute_sharpness(analysis_gray_arr)
    exposure = _compute_exposure(analysis_gray_arr)
    noise_level = _compute_noise(analysis_gray_img, analysis_gray_arr)
    colors = _compute_color_metrics(analysis_rgb, extract_colors=config.extract_colors)
    white_bg_pct, is_white_bg = _compute_white_background(analysis_rgb_arr)
    dhash = _compute_dhash(analysis_gray_img)

    # Identify issues based on mode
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

    # Composite overall score (0-100)
    noise_score = max(0.0, 100.0 - noise_level)
    overall_score = 0.50 * sharpness_score + 0.35 * exposure['exposureScore'] + 0.15 * noise_score
    if 'low_resolution' in issues:
        overall_score -= 15.0
    if 'non_white_background' in issues:
        overall_score -= 15.0
    overall_score = round(max(0.0, min(100.0, overall_score)), 1)

    # Verdict logic
    hard_reject_issues = {'blurry', 'overexposed', 'underexposed'}
    if config.mode == 'ecommerce':
        hard_reject_issues.add('low_resolution')

    if overall_score < 45.0 or (len(hard_reject_issues.intersection(issues)) >= 2):
        verdict = 'reject'
    elif is_blurry and sharpness_score < config.blur_threshold - 10.0:
        verdict = 'reject'
    elif issues or overall_score < 68.0:
        verdict = 'review'
    else:
        verdict = 'keep'

    return {
        'url': url,
        'status': 'ok',
        'verdict': verdict,
        'overallScore': overall_score,
        'issues': issues,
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
        'colorfulnessScore': colors['colorfulnessScore'],
        'colorTemperature': colors['colorTemperature'],
        'dominantColors': colors['dominantColors'],
        'whiteBackgroundPct': white_bg_pct,
        'isWhiteBackground': is_white_bg,
        'perceptualHash': dhash,
        'duplicateGroupId': None,
        'isBestInGroup': True,
        'error': None,
    }


def annotate_duplicate_groups(items: list[dict[str, Any]], threshold: int = 8) -> int:
    """Cluster near-duplicate images via Union-Find on dHash Hamming distance.

    Marks the highest-scoring (tie-broken by sharpness) image in each cluster as
    `isBestInGroup = True` and flags other copies with `near_duplicate`.
    Returns the number of duplicate clusters detected.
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

    return group_counter

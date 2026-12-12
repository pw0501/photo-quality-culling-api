"""Photographic procedural sample scenes with embedded Camera EXIF for zero-config demo runs."""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, TiffImagePlugin


def _build_exif_bytes(
    *,
    make: str,
    model: str,
    lens: str,
    iso: int,
    f_num: float,
    shutter_denom: int,
    focal_mm: float,
    date_str: str,
) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = make
    exif[0x0110] = model
    exif[0x8769] = {
        0xA434: lens,
        0x8827: int(iso),
        0x829D: TiffImagePlugin.IFDRational(int(round(f_num * 10)), 10),
        0x829A: TiffImagePlugin.IFDRational(1, int(shutter_denom)),
        0x920A: TiffImagePlugin.IFDRational(int(round(focal_mm * 10)), 10),
        0x9003: date_str,
    }
    return exif.tobytes()


def _encode_jpeg(img: Image.Image, exif_bytes: bytes | None = None, quality: int = 93) -> bytes:
    buf = io.BytesIO()
    if exif_bytes:
        img.save(buf, format='JPEG', quality=quality, exif=exif_bytes)
    else:
        img.save(buf, format='JPEG', quality=quality)
    return buf.getvalue()


def _make_alpine_sunset_scene(width: int = 1200, height: int = 800) -> Image.Image:
    """Create a rich golden-hour mountain lake sunset with crisp pine silhouettes & sun reflection."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    # Golden-hour sky transitioning from deep twilight teal/cobalt at top to warm amber-coral horizon
    horizon = 0.56
    sky_t = np.clip(y / horizon, 0.0, 1.0)
    sun_dx = (x - 0.62) * 1.5
    sun_dy = (y - 0.40) * 1.8
    sun_glow = np.exp(-2.8 * (sun_dx * sun_dx + sun_dy * sun_dy))

    r_sky = 24.0 + 175.0 * (sky_t ** 1.45) + 75.0 * sun_glow
    g_sky = 52.0 + 96.0 * (sky_t ** 1.25) + 48.0 * sun_glow
    b_sky = 108.0 + 30.0 * (1.0 - sky_t) + 18.0 * sun_glow

    # Calm alpine lake below horizon reflecting sky & golden sun shimmer
    water_t = np.clip((y - horizon) / (1.0 - horizon), 0.0, 1.0)
    ripple = np.sin(y * 340.0 + np.sin(x * 28.0) * 2.5) * 10.0 * (1.0 - 0.5 * water_t)
    refl_glow = np.exp(-9.0 * ((x - 0.62) ** 2)) * np.exp(-2.2 * water_t)

    r_wat = 20.0 + 55.0 * (1.0 - water_t) + 165.0 * refl_glow + ripple
    g_wat = 48.0 + 62.0 * (1.0 - water_t) + 108.0 * refl_glow + ripple * 0.7
    b_wat = 82.0 + 46.0 * (1.0 - water_t) + 35.0 * refl_glow + ripple * 0.4

    is_water = y >= horizon
    r = np.where(is_water, r_wat, r_sky)
    g = np.where(is_water, g_wat, g_sky)
    b = np.where(is_water, b_wat, b_sky)

    arr = np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255)], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode='RGB')
    draw = ImageDraw.Draw(img)

    # Crisp glowing sun disc & warm halo ring
    sx, sy = int(width * 0.62), int(height * 0.40)
    draw.ellipse([sx - 56, sy - 56, sx + 56, sy + 56], fill=(255, 198, 120))
    draw.ellipse([sx - 40, sy - 40, sx + 40, sy + 40], fill=(255, 238, 195), outline=(255, 250, 230), width=2)

    # Layered mountain ridges with crisp snow/rock ridgelines
    far_ridge = [(0, int(height * 0.56))]
    for px in range(0, width + 20, 20):
        nx = px / width
        py = height * (0.43 - 0.11 * math.sin(nx * 4.5 + 0.4) - 0.05 * math.cos(nx * 13.0) - 0.02 * math.sin(nx * 31.0))
        far_ridge.append((px, int(py)))
    far_ridge.append((width, int(height * 0.56)))
    draw.polygon(far_ridge, fill=(44, 64, 96), outline=(215, 145, 110))

    near_ridge = [(0, int(height * 0.56))]
    for px in range(0, width + 16, 16):
        nx = px / width
        py = height * (0.49 - 0.08 * math.cos(nx * 5.8 - 0.8) - 0.035 * math.sin(nx * 19.0))
        near_ridge.append((px, int(py)))
    near_ridge.append((width, int(height * 0.56)))
    draw.polygon(near_ridge, fill=(24, 38, 62), outline=(140, 102, 96))

    # Crisp foreground cabin dock & pine tree silhouettes for realistic high-frequency focus edges
    for tx, th in [(110, 190), (165, 235), (225, 165), (990, 210), (1055, 255), (1120, 180)]:
        base_y = int(height * 0.88)
        draw.line([tx, base_y, tx, base_y - th], fill=(12, 18, 28), width=5)
        for tier in range(7):
            ty = base_y - int(th * (0.25 + tier * 0.11))
            span = int((7 - tier) * 7 + 8)
            draw.polygon([(tx, ty - 26), (tx - span, ty + 6), (tx + span, ty + 6)], fill=(14, 22, 34))

    # Crisp wooden pier & red expedition canoe focal subject
    draw.polygon([(370, 560), (545, 515), (595, 525), (445, 585)], fill=(218, 72, 54), outline=(252, 218, 182), width=3)
    draw.line([395, 553, 562, 520], fill=(255, 236, 205), width=2)
    for post_x in range(420, 560, 28):
        draw.rectangle([post_x, 492, post_x + 7, 545], fill=(38, 28, 24), outline=(235, 180, 125), width=1)

    return img


def _make_night_city_scene(width: int = 1200, height: int = 800) -> Image.Image:
    """Create a distinct neon cyberpunk street / bokeh night scene (used for out-of-focus sample)."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    r = np.clip(18.0 + 45.0 * y + 55.0 * np.exp(-4.0 * ((x - 0.35) ** 2 + (y - 0.48) ** 2)), 0, 255)
    g = np.clip(22.0 + 30.0 * (1.0 - y) + 70.0 * np.exp(-4.5 * ((x - 0.68) ** 2 + (y - 0.45) ** 2)), 0, 255)
    b = np.clip(48.0 + 65.0 * (1.0 - y) + 80.0 * np.exp(-3.5 * ((x - 0.5) ** 2)), 0, 255)
    img = Image.fromarray(np.stack([r, g, b], axis=-1).astype(np.uint8), mode='RGB')
    draw = ImageDraw.Draw(img)

    bokeh_circles = [
        (240, 310, 55, (255, 75, 145)),
        (410, 380, 72, (255, 165, 60)),
        (610, 340, 84, (55, 220, 235)),
        (820, 300, 62, (180, 95, 255)),
        (960, 410, 58, (255, 95, 90)),
        (510, 520, 48, (90, 205, 255)),
    ]
    for cx, cy, rad, col in bokeh_circles:
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=col)

    return img


def _make_overexposed_product_scene(width: int = 640, height: int = 426) -> Image.Image:
    """Create a washed-out, overexposed low-resolution tabletop product photo."""
    base = _make_alpine_sunset_scene(width, height)
    arr = np.asarray(base, dtype=np.float32)
    blown = np.clip(arr * 1.55 + 118.0, 0, 255).astype(np.uint8)
    return Image.fromarray(blown, mode='RGB')


def generate_example_images() -> list[tuple[str, bytes]]:
    """Return 4 photographic test images with realistic EXIF demonstrating keep, burst, blurry & overexposed."""
    sunset_sharp = _make_alpine_sunset_scene(1200, 800)
    exif_sharp = _build_exif_bytes(
        make='Sony',
        model='ILCE-7M4',
        lens='FE 35mm F1.4 GM',
        iso=100,
        f_num=2.8,
        shutter_denom=640,
        focal_mm=35.0,
        date_str='2026:11:28 17:34:12',
    )

    # Burst shot #2: same golden-hour scene with slight hand-held softness at slower shutter
    burst_soft = sunset_sharp.filter(ImageFilter.GaussianBlur(radius=1.35))
    exif_burst = _build_exif_bytes(
        make='Sony',
        model='ILCE-7M4',
        lens='FE 35mm F1.4 GM',
        iso=100,
        f_num=2.8,
        shutter_denom=80,
        focal_mm=35.0,
        date_str='2026:11:28 17:34:13',
    )

    # Distinct out-of-focus night neon scene (defocus reject)
    night_blurry = _make_night_city_scene(1200, 800).filter(ImageFilter.GaussianBlur(radius=10.5))
    exif_blurry = _build_exif_bytes(
        make='Canon',
        model='EOS R5',
        lens='RF 85mm F1.2L USM',
        iso=1600,
        f_num=1.2,
        shutter_denom=30,
        focal_mm=85.0,
        date_str='2026:11:29 21:14:05',
    )

    # Overexposed low-res shot (highlight blowout reject)
    overexposed = _make_overexposed_product_scene(640, 426)
    exif_over = _build_exif_bytes(
        make='FUJIFILM',
        model='X-T5',
        lens='XF 23mm F1.4 R LM WR',
        iso=800,
        f_num=2.0,
        shutter_denom=25,
        focal_mm=23.0,
        date_str='2026:11:30 13:08:44',
    )

    return [
        ('example://sharp-well-exposed.jpg', _encode_jpeg(sunset_sharp, exif_sharp)),
        ('example://burst-near-duplicate.jpg', _encode_jpeg(burst_soft, exif_burst)),
        ('example://out-of-focus-blurry.jpg', _encode_jpeg(night_blurry, exif_blurry)),
        ('example://overexposed-lowres.jpg', _encode_jpeg(overexposed, exif_over)),
    ]

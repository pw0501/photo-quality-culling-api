"""Built-in deterministic sample images for zero-config 'example' runs and automated tests."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _encode_jpeg(img: Image.Image, quality: int = 92) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=quality)
    return buf.getvalue()


def _make_base_scene(width: int = 1200, height: int = 800) -> Image.Image:
    """Create a rich, high-frequency synthetic studio scene with crisp edges and natural tones."""
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, width, dtype=np.float32)[None, :]

    r = np.clip(70 + 110 * (1 - y) + 30 * np.sin(x * 10.0), 0, 255)
    g = np.clip(95 + 85 * (1 - y) + 25 * np.cos(x * 8.0), 0, 255)
    b = np.clip(130 + 60 * y + 20 * np.sin((x + y) * 12.0), 0, 255)
    arr = np.stack([r, g, b], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode='RGB')

    draw = ImageDraw.Draw(img)
    # Crisp architectural / geometric details for realistic edge sharpness
    for i in range(60, width - 60, 80):
        draw.rectangle([i, 180, i + 45, 620], fill=(35, 50, 75), outline=(235, 220, 195), width=3)
        for wy in range(205, 590, 45):
            draw.rectangle([i + 10, wy, i + 35, wy + 22], fill=(240, 210, 150))

    draw.ellipse([480, 240, 720, 480], fill=(210, 85, 60), outline=(255, 250, 240), width=5)
    for k in range(0, 360, 15):
        angle = np.deg2rad(k)
        x1 = int(600 + 60 * np.cos(angle))
        y1 = int(360 + 60 * np.sin(angle))
        x2 = int(600 + 115 * np.cos(angle))
        y2 = int(360 + 115 * np.sin(angle))
        draw.line([x1, y1, x2, y2], fill=(255, 245, 220), width=2)

    return img


def generate_example_images() -> list[tuple[str, bytes]]:
    """Return 4 representative test images demonstrating sharp, duplicate burst, blurry, and overexposed."""
    sharp_img = _make_base_scene(1200, 800)

    # Burst shot #2: near-duplicate of sharp_img with slight softness
    burst_soft = sharp_img.filter(ImageFilter.GaussianBlur(radius=1.2))

    # Heavily out-of-focus shot
    blurry_img = sharp_img.filter(ImageFilter.GaussianBlur(radius=9.0))

    # Overexposed low-resolution shot
    over_arr = np.clip(np.asarray(sharp_img.resize((640, 426)), dtype=np.float32) * 1.45 + 110.0, 0, 255).astype(
        np.uint8
    )
    overexposed_img = Image.fromarray(over_arr, mode='RGB')

    return [
        ('example://sharp-well-exposed.jpg', _encode_jpeg(sharp_img)),
        ('example://burst-near-duplicate.jpg', _encode_jpeg(burst_soft)),
        ('example://out-of-focus-blurry.jpg', _encode_jpeg(blurry_img)),
        ('example://overexposed-lowres.jpg', _encode_jpeg(overexposed_img)),
    ]

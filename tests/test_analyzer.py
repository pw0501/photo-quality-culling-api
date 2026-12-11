"""Unit and integration tests for Photo Quality, Blur & Exposure Analyzer."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from src.analyzer import AuditConfig, analyze_image_bytes, annotate_duplicate_groups
from src.samples import generate_example_images


def _to_jpeg_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=92)
    return buf.getvalue()


def test_example_images_quality_and_duplicates() -> None:
    samples = generate_example_images()
    assert len(samples) == 4

    config = AuditConfig(mode='general', detect_duplicates=True, extract_colors=True)
    results = [analyze_image_bytes(raw, url, config) for url, raw in samples]
    dup_groups = annotate_duplicate_groups(results, threshold=8)

    by_url = {r['url']: r for r in results}

    sharp = by_url['example://sharp-well-exposed.jpg']
    burst = by_url['example://burst-near-duplicate.jpg']
    blurry = by_url['example://out-of-focus-blurry.jpg']
    over = by_url['example://overexposed-lowres.jpg']

    assert sharp['status'] == 'ok'
    assert sharp['isBlurry'] is False
    assert sharp['exposureStatus'] == 'well_exposed'
    assert sharp['verdict'] == 'keep'
    assert len(sharp['dominantColors']) == 5

    # Blurry image must be flagged as blurry and score significantly lower than sharp
    assert blurry['isBlurry'] is True
    assert 'blurry' in blurry['issues']
    assert blurry['sharpnessScore'] < sharp['sharpnessScore']
    assert blurry['verdict'] == 'reject'

    # Overexposed image must be flagged
    assert over['exposureStatus'] == 'overexposed'
    assert 'overexposed' in over['issues']

    # Sharp and burst-soft should be clustered as near-duplicates with sharp chosen as best
    assert dup_groups >= 1
    assert sharp['duplicateGroupId'] is not None
    assert sharp['duplicateGroupId'] == burst['duplicateGroupId']
    assert sharp['isBestInGroup'] is True
    assert burst['isBestInGroup'] is False
    assert 'near_duplicate' in burst['issues']


def test_ecommerce_white_background_and_resolution() -> None:
    # Product centered on pure white background, 1200x1200
    img = Image.new('RGB', (1200, 1200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for step in range(300, 900, 40):
        draw.rectangle([step, 300, step + 25, 900], fill=(40, 80, 140), outline=(10, 20, 40), width=2)
    raw = _to_jpeg_bytes(img)

    ecom_cfg = AuditConfig(mode='ecommerce')
    res = analyze_image_bytes(raw, 'test://product-white-bg.jpg', ecom_cfg)

    assert res['isWhiteBackground'] is True
    assert res['whiteBackgroundPct'] >= 95.0
    assert 'non_white_background' not in res['issues']
    assert 'low_resolution' not in res['issues']

    # Now test a small dark image in ecommerce mode -> fails both resolution and white BG
    small_dark = Image.new('RGB', (400, 400), (15, 15, 15))
    raw_dark = _to_jpeg_bytes(small_dark)
    res_dark = analyze_image_bytes(raw_dark, 'test://small-dark.jpg', ecom_cfg)

    assert res_dark['isWhiteBackground'] is False
    assert 'non_white_background' in res_dark['issues']
    assert 'low_resolution' in res_dark['issues']
    assert res_dark['exposureStatus'] == 'underexposed'
    assert res_dark['verdict'] == 'reject'


def test_color_temperature_detection() -> None:
    warm_arr = np.full((300, 300, 3), [180, 130, 80], dtype=np.uint8)
    cool_arr = np.full((300, 300, 3), [80, 130, 185], dtype=np.uint8)
    cfg = AuditConfig(mode='general', extract_colors=True)

    warm_res = analyze_image_bytes(_to_jpeg_bytes(Image.fromarray(warm_arr)), 'test://warm.jpg', cfg)
    cool_res = analyze_image_bytes(_to_jpeg_bytes(Image.fromarray(cool_arr)), 'test://cool.jpg', cfg)

    assert warm_res['colorTemperature'] == 'warm'
    assert cool_res['colorTemperature'] == 'cool'

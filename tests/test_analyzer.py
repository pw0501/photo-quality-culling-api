"""Unit and integration tests for Photo Quality, Blur, EXIF & Exposure Studio Analyzer."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from src.analyzer import AuditConfig, analyze_image_bytes, annotate_duplicate_groups
from src.report import build_html_report
from src.samples import generate_example_images


def _to_jpeg_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=92)
    return buf.getvalue()


def test_example_images_quality_and_duplicates() -> None:
    samples = generate_example_images()
    assert len(samples) == 4

    config = AuditConfig(mode='general', detect_duplicates=True, extract_colors=True)
    results = []
    thumbs = {}
    for url, raw in samples:
        item, thumb = analyze_image_bytes(raw, url, config, include_thumbnail=True)
        results.append(item)
        thumbs[url] = thumb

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
    assert sharp['qualityGrade'] in {'A+', 'A'}
    assert sharp['cameraModel'] == 'ILCE-7M4'
    assert len(sharp['dominantColors']) == 5
    assert sharp['subjectColor'] is not None
    assert sharp['accentColor'] is not None
    assert sharp['histogram'] is not None
    assert len(sharp['histogram']['luma']) == 24
    assert sharp['lightroomRecipe'] is not None

    # Bottleneck calibration: blurry and severely overexposed shots must be rejected with < 50 overallScore
    assert blurry['isBlurry'] is True
    assert 'blurry' in blurry['issues']
    assert blurry['overallScore'] < 50.0
    assert blurry['verdict'] == 'reject'

    assert over['exposureStatus'] == 'overexposed'
    assert 'overexposed' in over['issues']
    assert over['overallScore'] < 50.0
    assert over['verdict'] == 'reject'

    assert dup_groups >= 1
    assert sharp['duplicateGroupId'] is not None
    assert sharp['duplicateGroupId'] == burst['duplicateGroupId']
    assert sharp['isBestInGroup'] is True
    assert burst['isBestInGroup'] is False
    assert 'near_duplicate' in burst['issues']

    summary = {
        'mode': 'general',
        'totalRequested': 4,
        'keptCount': 1,
        'reviewCount': 1,
        'rejectedCount': 2,
        'duplicateGroupsCount': dup_groups,
        'averageOverallScore': 63.0,
        'keepUrls': [sharp['url']],
    }
    html_out = build_html_report(results, summary, thumbnails=thumbs)
    assert 'Photo Quality &amp; Culling Studio' in html_out
    assert 'data:image/jpeg;base64,' in html_out
    assert 'hist-svg' in html_out


def test_ecommerce_white_background_and_resolution() -> None:
    img = Image.new('RGB', (1200, 1200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for step in range(300, 900, 40):
        draw.rectangle([step, 300, step + 25, 900], fill=(40, 80, 140), outline=(10, 20, 40), width=2)
    raw = _to_jpeg_bytes(img)

    ecom_cfg = AuditConfig(mode='ecommerce', require_white=True, require_resolution=True)
    res = analyze_image_bytes(raw, 'test://product-white-bg.jpg', ecom_cfg)
    assert isinstance(res, dict)

    assert res['isWhiteBackground'] is True
    assert res['verdict'] == 'keep'
    assert res['exposureScope'] == 'estimated_subject'
    assert res['exposureStatus'] == 'well_exposed'
    assert res['whiteBackgroundPct'] >= 95.0
    assert 'non_white_background' not in res['issues']
    assert 'low_resolution' not in res['issues']

    small_dark = Image.new('RGB', (400, 400), (15, 15, 15))
    raw_dark = _to_jpeg_bytes(small_dark)
    res_dark = analyze_image_bytes(raw_dark, 'test://small-dark.jpg', ecom_cfg)
    assert isinstance(res_dark, dict)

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
    assert isinstance(warm_res, dict) and isinstance(cool_res, dict)

    assert warm_res['colorTemperature'] == 'warm'
    assert cool_res['colorTemperature'] == 'cool'


def test_colorways_with_identical_grayscale_hash_are_not_duplicates() -> None:
    rows = []
    for color in [(25, 70, 180), (180, 32, 40), (20, 140, 70)]:
        img = Image.new('RGB', (1200, 1200), 'white')
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([220, 60, 980, 1140], radius=45, fill=color, outline=(20, 20, 20), width=6)
        for y in range(155, 1060, 30):
            draw.line([250, y, 950, y], fill=(100, 100, 100), width=2)
        rows.append(analyze_image_bytes(_to_jpeg_bytes(img), str(color), AuditConfig(mode='ecommerce')))
    assert len({r['perceptualHash'] for r in rows}) == 1
    assert annotate_duplicate_groups(rows) == 0
    assert all('overexposed' not in r['issues'] for r in rows)


def test_blank_white_does_not_pass() -> None:
    raw = _to_jpeg_bytes(Image.new('RGB', (1200, 1200), 'white'))
    result = analyze_image_bytes(raw, 'empty.jpg', AuditConfig(mode='ecommerce'))
    assert result['verdict'] == 'review'
    assert 'uncertain_foreground' in result['issues']


def test_subject_geometry_and_enclosed_white():
    img = Image.new('RGB', (1000, 1000), 'white')
    draw = ImageDraw.Draw(img)
    draw.rectangle((200, 100, 799, 899), fill=(50, 70, 90))
    draw.rectangle((350, 350, 649, 649), fill='white')
    raw = _to_jpeg_bytes(img)
    result = analyze_image_bytes(raw, 'box', AuditConfig(mode='ecommerce', min_fill_pct=85))
    assert 46 < result['subjectAreaPct'] < 50
    assert 46 < result['subjectBoxPct'] < 50
    assert 78 < result['productFillPct'] < 82
    assert result['highlightClipPct'] > 10
    assert 'insufficient_product_fill' in result['issues']


def test_thresholds():
    raw = generate_example_images()[3][1]
    item = analyze_image_bytes(raw, 'thresholds', AuditConfig(
        min_exposure_score=99, max_noise=0, sharpness_min=99,
        min_white_pct=100, white_rgb=255, require_white=True, mode='ecommerce'))
    assert {'low_exposure_score', 'high_noise', 'blurry', 'non_white_background'} <= set(item['issues'])
    permissive = analyze_image_bytes(raw, 'relaxed', AuditConfig(
        min_exposure_score=0, max_noise=100, sharpness_min=1, min_white_pct=0, mode='ecommerce'))
    assert not {'low_exposure_score', 'high_noise', 'non_white_background'}.intersection(permissive['issues'])


def test_jpeg_draft_before_decode_preserves_rotated_dimensions(monkeypatch):
    from PIL import JpegImagePlugin
    raw = io.BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    with Image.new('RGB', (6000, 4000), 'white') as img:
        img.save(raw, 'JPEG', exif=exif)
    sizes = []
    original = JpegImagePlugin.JpegImageFile.load

    def observe(self, *args, **kwargs):
        sizes.append(self.size)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(JpegImagePlugin.JpegImageFile, 'load', observe)
    row = analyze_image_bytes(raw.getvalue(), 'rotated.jpg', AuditConfig())
    assert sizes and max(max(size) for size in sizes) <= 1500
    assert (row['width'], row['height'], row['orientation']) == (4000, 6000, 'portrait')


def test_memory_guard(monkeypatch):
    import pytest
    from src import memory
    monkeypatch.setattr(memory, 'limit_mib', lambda: 1024)
    monkeypatch.setattr(memory, 'resident_mib', lambda: 900)
    with pytest.raises(ValueError, match='safe decode budget'):
        memory.guard_decode(24_000_000)

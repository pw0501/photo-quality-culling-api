"""Release checks with the SDK's real local charging manager and synthetic data."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from src.analyzer import _exposure_limit, analyze_image_bytes, AuditConfig


def test_local_warning_limits_are_conservative():
    e = dict(exposureScore=100, highlightClipPct=6, shadowClipPct=10)
    assert _exposure_limit(e, ['highlights']) == 90
    assert _exposure_limit(e, ['shadows']) == 90
    assert _exposure_limit(e, ['channel']) == 96
    assert _exposure_limit(e, ['tilt', 'crop']) == 100
    assert _exposure_limit({**e, 'exposureScore': 70}, ['highlights']) == 70


def test_clipping_affects_threshold_and_keeps_original_score():
    from PIL import Image
    import io
    import numpy as np
    arr = np.tile(np.linspace(40, 200, 512, dtype=np.uint8), (384, 1))
    arr[25:110, 25:100] = 255
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, 'PNG')
    row = analyze_image_bytes(buf.getvalue(), 'scene', AuditConfig(min_exposure_score=99))
    assert 'highlights' in row['photographyWarnings']
    assert row['globalExposureScore'] == 100 and row['exposureScore'] < 96
    assert 'low_exposure_score' in row['issues']


@pytest.mark.parametrize('budget,expected,partial', [('0.004', 2, True), ('0.010', 3, False)])
def test_real_sdk_event_log(tmp_path, budget, expected, partial):
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith(('APIFY_', 'ACTOR_', 'CRAWLEE_'))}
    prices = {'image-analyzed': .002, 'apify-default-dataset-item': 0}
    events = {key: dict(eventTitle=key, eventPriceUsd=value) for key, value in prices.items()}
    pricing = dict(pricingModel='PAY_PER_EVENT', pricingPerEvent=dict(actorChargeEvents=events))
    env.update(PYTHONPATH=os.pathsep.join([str(root), env.get('PYTHONPATH','')]),
               APIFY_IS_AT_HOME='0', CRAWLEE_PURGE_ON_START='false',
               ACTOR_TEST_PAY_PER_EVENT='1', ACTOR_MAX_TOTAL_CHARGE_USD=budget,
               APIFY_ACTOR_PRICING_INFO=json.dumps(pricing), APIFY_CHARGED_ACTOR_EVENT_COUNTS=json.dumps({'image-analyzed': 0}))
    store = tmp_path / 'storage/key_value_stores/default'
    store.mkdir(parents=True)
    data = dict(imageUrls=['https://fixture.invalid/'+s for s in ['bad','sharp','sharp','reject']],
                generateReport=False)
    (store/'INPUT.json').write_text(json.dumps(data))
    code = """
import asyncio
from src import main
from src.samples import generate_example_images
photos = generate_example_images()
async def download(client, url, **kwargs):
    if url.endswith('bad'):
        return b'unreadable'
    return photos[0 if url.endswith('sharp') else 2][1]
main._download_bytes = download
asyncio.run(main.main())
"""
    subprocess.run([sys.executable, '-c', code], cwd=tmp_path, env=env, check=True, timeout=60)
    summary_path = store / 'SUMMARY'
    if not summary_path.exists():
        summary_path = store / 'SUMMARY.json'
    summary = json.loads(summary_path.read_text(encoding='utf-8'))
    assert summary['chargedImageCount'] == summary['analyzedCount'] == expected
    assert summary['partial'] is partial and summary['errorCount'] == 1
    assert summary['exactDuplicateCount'] == 1
    if not partial:
        assert summary['rejectedCount'] >= 1
    logs = [json.loads(p.read_text(encoding='utf8')) for p in
            (tmp_path/'storage/datasets/charging-log').glob('[0-9]*.json')]
    assert sum(r['charged_count'] for r in logs if r['event_name']=='image-analyzed') == expected, logs
    assert sum(r['charged_count']*r['event_price_usd'] for r in logs) == pytest.approx(expected*.002)

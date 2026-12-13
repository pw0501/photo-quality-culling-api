"""Offline: real JPEG encoding/decoding, HTTP streams, ZIPs and Actor entrypoint."""
import asyncio
import io
import json
import os
from pathlib import Path
import resource
import sys
import tempfile
import time
from types import SimpleNamespace
import zipfile

import httpx
import numpy as np
from PIL import Image, ImageDraw

from src import main
from src.memory import limit_mib, resident_mib

COUNT = int(sys.argv[1])
BATCH = 50
START = time.monotonic()
ROOT = Path(tempfile.mkdtemp())
ARCHIVE = ROOT / 'images.zip'
JOURNAL = ROOT / 'journal'
JOURNAL.mkdir()


def create_archive(index):
    # One 24 MP raster at a time. Camera-like grain over a gradient. No padding.
    rng = np.random.default_rng(index)
    scene = rng.integers(0, 128 if COUNT <= 100 else 32, size=(4000, 6000), dtype=np.uint8)
    scene += np.linspace(0, 125, 6000, dtype=np.uint8)
    with Image.fromarray(scene).convert('RGB') as image, zipfile.ZipFile(ARCHIVE, 'w') as z:
        del scene
        draw = ImageDraw.Draw(image)
        for i in range(BATCH):
            x = i * 90
            draw.rectangle((x, 400, x+800, 1350), fill=(i*5, 140, 210))
            with z.open(f'frame-{index}-{i}.jpg', 'w') as out:
                image.save(out, 'JPEG', quality=94 if COUNT <= 100 else 81)
    size = ARCHIVE.stat().st_size
    print('ZIP', index, 'MiB', round(size/2**20, 2), flush=True)
    assert size < 2048 * 2**20


class Stream(httpx.AsyncByteStream):
    async def __aiter__(self):
        with ARCHIVE.open('rb') as f:
            while block := f.read(256 * 1024):
                yield block


def serve(req):
    create_archive(int(req.url.path[1:-4]))
    return httpx.Response(200, stream=Stream())


class Actor:
    log = SimpleNamespace(info=lambda *args: None)

    def __init__(self):
        self.published = 0
        self.hashes = set()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get_input(self):
        return dict(uploadedFiles=[f'https://fixture.invalid/{i}.zip' for i in range(COUNT // BATCH)],
                    generateReport=True, mode='ecommerce', maxConcurrency=1)

    def get_charging_manager(self):
        return self

    def get_pricing_info(self):
        return SimpleNamespace(is_pay_per_event=False)

    async def get_value(self, key):
        p = JOURNAL / key
        return json.loads(p.read_text()) if p.exists() else None

    async def set_value(self, key, value, **kwargs):
        (JOURNAL / key).write_text(value if isinstance(value, str) else json.dumps(value))
        if key == 'PROGRESS' and value['saved'] % 50 == 0 and value['phase'] == 'analysis':
            print('saved', value['saved'], 'RSS MiB', resident_mib(), flush=True)

    async def open_key_value_store(self):
        return self

    async def delete_value(self, key):
        (JOURNAL / key).unlink(missing_ok=True)

    async def record_exists(self, key):
        return (JOURNAL / key).exists()

    async def push_data(self, rows):
        assert len(rows) <= 25
        for row in rows:
            assert row['status'] == 'ok', row.get('error')
            assert (row['width'], row['height']) == (6000, 4000)
            self.hashes.add(row['sha256'])
        self.published += len(rows)


from src import download as network
async def fixture_address(url):
    return '93.184.216.34'
network.resolve_public = fixture_address
main.public_client = lambda: httpx.MockTransport(serve)
main.Actor = Actor()
asyncio.run(main.main())
s = json.loads((JOURNAL / 'SUMMARY').read_text())
assert not s['partial'] and s['errorCount'] == 0
assert s['analyzedCount'] == COUNT == main.Actor.published == len(main.Actor.hashes)
assert (JOURNAL / 'REPORT.html').stat().st_size > 1000
assert limit_mib() == int(sys.argv[2])
print('BENCH', json.dumps(dict(images=COUNT, limitMiB=limit_mib(),
    peakRSSMiB=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    secondsIncludingGeneration=round(time.monotonic()-START, 1),
    htmlMiB=round((JOURNAL / 'REPORT.html').stat().st_size / 2**20, 2))))

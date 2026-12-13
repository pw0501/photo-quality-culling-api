import asyncio
import io
import zipfile

import httpx
import pytest

from src import main, download as network
from src.catalog import Source
from src.download import download, MIB, describe_error
from src.samples import generate_example_images

URL = 'https://api.apify.com/v2/key-value-stores/Example123/records/test.zip'


@pytest.fixture(autouse=True)
def offline_dns(monkeypatch):
    async def resolve(url):
        return '93.184.216.34'
    monkeypatch.setattr(network, 'resolve_public', resolve)


def test_upload_permissions_and_redirects(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "mock-only")
    requests = []

    def respond(req):
        requests.append(req.headers.get('authorization'))
        if req.headers['host'] == 'api.apify.com' and req.url.scheme == 'https' and not req.url.query:
            return httpx.Response(302, headers={'location': 'https://cdn.test/data'})
        return httpx.Response(200, content=b'test')

    async def run():
        async with httpx.MockTransport(respond) as client:
            for url, upload in [(URL, True), (URL, False), (URL.replace('.com/', '.com.example/'), True),
                                (URL.replace('https:', 'http:'), True), (URL+'?signature=test', True)]:
                with await download(client, url, upload=upload) as f:
                    assert f.read() == b'test'
    asyncio.run(run())
    assert requests == ['Bearer mock-only'] + [None] * 6


@pytest.mark.parametrize('status', [403, 200])
def test_safe_download_errors(status):
    async def run():
        transport = httpx.MockTransport(lambda r: httpx.Response(status, content=b'abc'))
        async with transport as client:
            with pytest.raises((ValueError, httpx.HTTPStatusError)) as e:
                await download(client, URL+'?signature=sensitive', max_bytes=2)
            reason = describe_error(e.value)
            assert 'sensitive' not in reason
            assert ('403' if status == 403 else 'exceeds') in reason
    asyncio.run(run())


def test_stream_large_archive(tmp_path, monkeypatch):
    # Pad valid JPEGs to exercise both the 840 MiB download and expanded-photo path.
    path = tmp_path / 'batch.zip'
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as archive:
        photo = generate_example_images()[0][1]
        chunk = bytes(MIB)
        for i in range(21):
            with archive.open(f'{i}.jpg', 'w') as writer:
                writer.write(photo)
                for _ in range(40):
                    writer.write(chunk)

    monkeypatch.setenv("APIFY_TOKEN", "mock-only")

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            with path.open('rb') as f:
                while block := f.read(256 * 1024):
                    yield block

    async def run():
        def serve(request):
            assert request.headers.get('authorization') == 'Bearer mock-only'
            return httpx.Response(200, stream=Stream())
        transport = httpx.MockTransport(serve)
        async with transport as client:
            with await download(client, URL, upload=True) as f:
                assert f.seek(0, io.SEEK_END) > 835 * MIB
                f.seek(0)
                rows, _, skipped = await main._process_source(
                    Source(URL, upload=True), f, main.AuditConfig(), 1000, 0, 1000)
                assert skipped == 0 and len(rows) == 21
                assert all(row['status'] == 'ok' for row in rows)
            assert f.closed
    asyncio.run(run())


def test_archive_expansion_limit(monkeypatch):
    monkeypatch.setattr(main, 'MAX_ZIP_BYTES', 100)
    f = io.BytesIO()
    with zipfile.ZipFile(f, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('big.jpg', bytes(101))
    with main._open_archive(f) as z:
        with pytest.raises(ValueError, match='ZIP exceeds'):
            main._zip_members(z)

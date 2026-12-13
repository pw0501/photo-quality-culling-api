"""Offline security policy checks. No external DNS, live URLs or paid events."""
import asyncio
import io
import socket
import zipfile

import httpx
import pytest

from src import download as net
from src.archives import open_archive
from src.catalog import excel_products
from src.report import build_html_report


def fixture_dns(monkeypatch, answers):
    def getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, port)) for ip in answers[host]]
    monkeypatch.setattr(socket, 'getaddrinfo', getaddrinfo)


@pytest.mark.parametrize('ip', ['127.0.0.1', '192.168.1.2', '::1', 'fe80::1', '0.0.0.0', '224.0.0.1'])
def test_block_mixed_dns(monkeypatch, ip):
    fixture_dns(monkeypatch, {'image.test': ['93.184.216.34', ip]})
    with pytest.raises(net.SourcePolicyError):
        asyncio.run(net.resolve_public(httpx.URL('https://image.test/file')))


def test_public_address_pinned_and_redirect_rechecked(monkeypatch):
    fixture_dns(monkeypatch, {'image.test': ['93.184.216.34'], 'cdn.test': ['192.168.0.2']})
    calls = []

    def serve(request):
        calls.append(request)
        assert request.url.host == '93.184.216.34'
        assert request.headers['host'] == request.extensions['sni_hostname'] == 'image.test'
        assert request.url.query == b'size=2'
        return httpx.Response(302, headers={'Location': 'https://cdn.test/a.jpg'})

    with pytest.raises(net.SourcePolicyError):
        asyncio.run(net.download(httpx.MockTransport(serve), 'https://image.test/a.jpg?size=2'))
    assert len(calls) == 1


@pytest.mark.parametrize('location', ['http://image.test/file', 'https://image.test:8888/file',
                                      'https://user:pass@image.test/file', '/again'])
def test_unsafe_redirect_or_loop(monkeypatch, location):
    fixture_dns(monkeypatch, {'image.test': ['93.184.216.34']})
    calls = []

    def serve(request):
        calls.append(request)
        return httpx.Response(302, headers={'Location': location})

    with pytest.raises(net.SourcePolicyError):
        asyncio.run(net.download(httpx.MockTransport(serve), 'https://image.test/file'))
    assert len(calls) == (6 if location == '/again' else 1)


@pytest.mark.parametrize('filename', ['../private.jpg', '/absolute.jpg', 'dir\\..\\photo.jpg'])
def test_reject_unsafe_archive_paths(filename):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr(filename, b'data')
    with pytest.raises(ValueError, match='unsafe'):
        open_archive(stream)


def test_workbook_external_links():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('xl/externalLinks/link1.xml', b'data')
    with pytest.raises(ValueError, match='macro-free'):
        excel_products(stream.getvalue())


def test_standalone_html_policy():
    page = build_html_report([{'url': 'sample<text>.jpg', 'verdict': 'review'}], {})
    assert 'Content-Security-Policy' in page and "default-src 'none'" in page
    assert 'sample&lt;text&gt;.jpg' in page
    assert '通過全部專業檢測' not in page
    assert all(phrase in page for phrase in ['Back up originals', '備份原相', '备份原图', 'バックアップ'])


@pytest.mark.parametrize('privacy', [True, False])
def test_apify_sdk_local_storage(tmp_path, privacy):
    """Use the real SDK offline, isolated from cloud credentials and user storage."""
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if not k.startswith(('APIFY_', 'ACTOR_', 'CRAWLEE_'))}
    env['PYTHONPATH'] = os.pathsep.join([str(Path(__file__).resolve().parents[1]), env.get('PYTHONPATH', '')])
    env['APIFY_IS_AT_HOME'] = '0'
    env['CRAWLEE_PURGE_ON_START'] = 'false'
    store = tmp_path / 'storage/key_value_stores/default'
    store.mkdir(parents=True)
    (store / 'INPUT.json').write_text(json.dumps({'imageUrls': ['example'], 'privacyMode': privacy}))
    subprocess.run([sys.executable, '-m', 'src'], cwd=tmp_path, env=env, timeout=60, check=True)

    def record(key):
        path = store / key
        return json.loads((path if path.exists() else path.with_suffix('.json')).read_text(encoding='utf8'))

    assert record('PROGRESS')['cleaned'] and not list(store.glob('ANALYSIS-*'))
    assert record('SUMMARY')['analyzedCount'] == 4 and record('SUMMARY')['chargedImageCount'] == 0
    assert record('OUTPUT')['privacyMode'] is privacy
    assert (store / 'REPORT.html').exists() is not privacy
    assert (store / 'INPUT.json').exists()

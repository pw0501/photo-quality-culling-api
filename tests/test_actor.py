"""Offline integration checks using real image bytes and a simulated PPE account."""
import asyncio
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from src import catalog, main
from src.samples import generate_example_images


@pytest.fixture(scope='module')
def photos():
    return [data for _, data in generate_example_images()]


class Run:
    def __init__(self, data, budget=None):
        self.data = data
        self.budget = budget
        self.rows = []
        self.events = []
        self.store = {}
        self.prices = {'image-analyzed': 0.002}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get_input(self):
        return self.data

    def get_charging_manager(self):
        return self

    def get_pricing_info(self):
        return SimpleNamespace(is_pay_per_event=True, per_event_prices=self.prices)

    def is_at_home(self):
        return True

    def calculate_max_event_charge_count_within_limit(self, name):
        assert name == 'image-analyzed'
        return self.budget

    async def push_data(self, items, charged_event_name=None):
        self.rows.extend(items)
        if charged_event_name:
            self.events.extend([charged_event_name] * len(items))
        return SimpleNamespace(charged_count=len(items) if charged_event_name else 0)

    async def get_value(self, key):
        return json.loads(json.dumps(self.store.get(key)))

    async def set_value(self, key, value, **kwargs):
        self.store[key] = json.loads(json.dumps(value))

    async def open_key_value_store(self):
        return self

    async def record_exists(self, key):
        return key in self.store

    async def delete_value(self, key):
        self.store.pop(key, None)

    log = SimpleNamespace(info=lambda *args: None)


@pytest.fixture
def execute(monkeypatch, photos):
    async def download(client, url, **kwargs):
        index = url.split('/')[-1]
        if index == 'bad':
            return b'unreadable'
        if index == 'batch.zip':
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, 'w') as z:
                for i, data in enumerate([b'bad', photos[1], photos[0]]):
                    z.writestr(f'folder/{i}.jpg', data)
            return archive.getvalue()
        return photos[int(index)]

    monkeypatch.setattr(main, '_download_bytes', download)

    def run(data, budget=None, double=False):
        actor = Run(data, budget)
        if double:
            actor.prices['apify-default-dataset-item'] = 0.001
        monkeypatch.setattr(main, 'Actor', actor)
        asyncio.run(main.main())
        assert actor.store['SUMMARY']['chargedImageCount'] == len(actor.events)
        return actor
    return run


def test_empty_input_and_no_charge_demo(execute):
    with pytest.raises(ValueError):
        execute({})
    demo = execute({'imageUrls': ['example']})
    assert len(demo.rows) == 4 and not demo.events
    assert demo.store['SUMMARY']['demo'] and 'REPORT.html' in demo.store
    assert demo.store['SUMMARY']['keepUrls'] == []


def test_examples_ignored_with_real_input_and_errors_free(execute):
    run = execute({'imageUrls': ['example', 'https://test/0', 'https://test/bad'], 'generateReport': False})
    assert len(run.rows) == 2 and run.events == ['image-analyzed']
    assert run.store['SUMMARY']['keepUrls'] == ['https://test/0']
    assert run.store['SUMMARY']['errorCount'] == 1
    assert 'REPORT.html' not in run.store


def test_guard_against_automatic_charges(execute):
    with pytest.raises(ValueError, match='automatic Dataset'):
        execute({'imageUrls': ['https://test/0']}, double=True)


def test_zip_limit_no_unpublished_winner(execute):
    run = execute({'uploadedFiles': ['https://test/batch.zip']}, budget=1)
    summary = run.store['SUMMARY']
    assert summary['partial'] and summary['stopReason'] == 'budget_limit'
    assert summary['skippedArchiveImageCount'] == 1 and summary['errorCount'] == 1
    assert summary['keptCount'] == 1 and summary['keepUrls'] == []
    assert run.rows[0]['archivePath'] == 'folder/1.jpg'
    assert run.rows[0]['duplicateGroupId'] is None
    assert len(run.events) == 1
    assert 'Partial run' in run.store['REPORT.html']


def test_zero_budget_stops_before_download(execute):
    run = execute({'imageUrls': ['https://test/0']}, budget=0)
    assert not run.events and not run.rows
    assert run.store['SUMMARY']['unprocessedSourceCount'] == 1


def test_sku_ranking_does_not_cross_variant_or_pick_reject(execute):
    run = execute({'products': [
        {'sku': 'A', 'variantId': 'red', 'imageUrls': ['https://test/1', 'https://test/0']},
        {'sku': 'A', 'variantId': 'blue', 'imageUrl': 'https://test/0'},
        {'sku': 'B', 'imageUrl': 'https://test/2'},
    ], 'duplicateThreshold': 0})
    red, blue, rejected = run.store['SUMMARY']['products']
    assert red['suggestedMainUrl'] == blue['suggestedMainUrl'] == 'https://test/0'
    assert run.rows[2]['duplicateGroupId'] is None
    assert run.rows[1]['productRank'] == run.rows[2]['productRank'] == 1
    assert rejected['suggestedMainUrl'] is None and rejected['needsReview']
    assert 'blurry' in rejected['reviewReasons']


def test_dataset_and_spreadsheet_rows(monkeypatch):
    async def items(**kwargs):
        yield {'sku': 'A', 'imageUrls': ['https://test/1']}

    async def open_dataset(id):
        assert id == 'catalog'
        return SimpleNamespace(iterate_items=items)

    monkeypatch.setattr(catalog, 'Actor', SimpleNamespace(open_dataset=open_dataset))
    data = {'imageUrls': ['example'], 'datasetId': 'catalog',
            'productCsv': 'sku\tvariantId\timageUrl\nB\tRed\thttps://test/0'}
    sources = asyncio.run(catalog.input_sources(data))
    assert [(s.sku, s.variant) for s in sources] == [('B', 'Red'), ('A', None)]


def test_output_schema_and_input_defaults():
    root = Path(__file__).resolve().parents[1] / '.actor'
    actor = json.loads((root / 'actor.json').read_text(encoding='utf8'))
    schema = json.loads((root / actor['output']).read_text(encoding='utf8'))
    assert schema['actorOutputSchemaVersion'] == 1
    assert set(schema['properties']) == {'images', 'summary', 'report'}
    args = json.loads((root / actor['input']).read_text(encoding='utf8'))['properties']
    assert not args['includeGps']['default']
    assert args['duplicateThreshold']['minimum'] == 0


def test_exact_bytes_independent_of_variant_and_visual_matching(execute):
    run = execute({'detectDuplicates': False, 'products': [
        {'sku': 'A', 'imageUrl': 'https://one/0'},
        {'sku': 'B', 'imageUrls': ['https://two/0', 'https://two/1']},
    ]})
    assert [r['isExactDuplicate'] for r in run.rows] == [False, True, False]
    assert [r['identicalFileCount'] for r in run.rows] == [2, 2, 1]
    assert run.rows[0]['sha256'] == run.rows[1]['sha256']
    assert run.store['OUTPUT']['exactDuplicateCount'] == 1
    assert run.rows[1]['verdict'] == 'keep'


def workbook_bytes(url):
    from openpyxl import Workbook
    buffer = io.BytesIO()
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(['sku', 'imageUrl', 'variantId'])
    sheet.append(['001', url, 0])
    workbook.save(buffer)
    return buffer.getvalue()


def test_excel_upload(monkeypatch, execute, photos):
    async def download(client, url, **kwargs):
        if url.endswith('.xlsx'):
            assert kwargs['max_bytes'] == 5 * 1024 * 1024
            return workbook_bytes('https://test/0')
        return photos[0]
    monkeypatch.setattr(main, '_download_bytes', download)
    run = execute({'productWorkbook': 'https://test/a.xlsx', 'imageUrls': ['example']})
    assert len(run.events) == 1
    row = run.store['SUMMARY']['products'][0]
    assert (row['sku'], row['variantId'], row['suggestedMainUrl']) == ('001', '0', 'https://test/0')


def test_excel_formula_refused():
    with pytest.raises(ValueError, match='plain values'):
        catalog.excel_products(workbook_bytes('=1+2'))

def test_all_failed_run_preserves_diagnostics(monkeypatch, execute):
    actor = Run({'imageUrls': ['https://test/bad']})
    monkeypatch.setattr(main, 'Actor', actor)
    with pytest.raises(RuntimeError, match='No images analyzed'):
        asyncio.run(main.main())
    summary = actor.store['SUMMARY']
    assert (summary['analyzedCount'], summary['rejectedCount'], summary['errorCount']) == (0, 0, 1)
    assert not actor.events
    report = actor.store['REPORT.html']
    assert 'data-filter="reject"' in report
    assert 'data-i18n="filterReject"></span><b>0</b><small>N/A</small>' in report
    assert 'data-i18n="errorLabel"></span><b>1</b>' in report


def test_mixed_errors_and_rejects(execute):
    actor = execute({'imageUrls': ['https://test/0', 'https://test/2', 'https://test/bad']})
    assert actor.store['SUMMARY']['rejectedCount'] == 1
    assert 'data-i18n="filterReject"></span><b>1</b><small>50.0%</small>' in actor.store['REPORT.html']


def test_independent_rules(execute):
    config = {'imageUrls': ['https://test/0'], 'mode': 'ecommerce'}
    item = execute(config).rows[0]
    assert item['complianceStatus'] == 'not_checked'
    assert item['verdict'] == 'keep' and item['backgroundInfo']
    for key, issue in [('requireWhiteBackground', 'non_white_background'),
                       ('requireMinimumResolution', 'low_resolution'),
                       ('requireProductFill', 'insufficient_product_fill')]:
        checked = execute({**config, key: True}).rows[0]
        assert checked['overallScore'] == item['overallScore']
        assert checked['complianceIssues'] == [issue]
        assert checked['verdict'] == 'review'

def test_upload_access_denied_is_redacted(monkeypatch):
    import httpx
    url = 'https://api.apify.com/v2/key-value-stores/Example123/records/test.zip'
    actor = Run({'uploadedFiles': [url]})
    monkeypatch.setattr(main, 'Actor', actor)
    monkeypatch.setenv('APIFY_TOKEN', 'test-only-secret')
    from src import download as network
    async def resolve(url):
        return '93.184.216.34'
    monkeypatch.setattr(network, 'resolve_public', resolve)
    seen = []

    def deny(request):
        seen.append(request.headers.get('authorization'))
        return httpx.Response(403)

    monkeypatch.setattr(main, 'public_client', lambda: httpx.MockTransport(deny))
    with pytest.raises(RuntimeError, match='HTTP 403'):
        asyncio.run(main.main())
    assert seen == ['Bearer test-only-secret']
    assert actor.rows[0]['url'] == 'test.zip'
    assert 'test-only-secret' not in str(actor.store) and url not in str(actor.store)
    assert not actor.events


def test_recovery_reuses_completed_batch(monkeypatch, photos):
    actor = Run({'uploadedFiles': ['https://test/batch.zip'], 'generateReport': False})
    monkeypatch.setattr(main, 'Actor', actor)
    z = io.BytesIO()
    with zipfile.ZipFile(z, 'w') as archive:
        for i in range(12):
            archive.writestr(f'{i}.jpg', photos[0])

    async def download(*args, **kwargs):
        return z.getvalue()

    monkeypatch.setattr(main, '_download_bytes', download)
    calls = []

    class Stop(BaseException):
        pass

    def analyze(raw, name, *args):
        if len(calls) == 10 and not getattr(actor, 'restarted', False):
            raise Stop()
        calls.append(name)
        return dict(status='ok', sha256=main.hashlib.sha256(raw).hexdigest(),
                    url=name, issues=[], overallScore=80, verdict='keep')

    monkeypatch.setattr(main, 'analyze_image_bytes', analyze)
    with pytest.raises(Stop):
        asyncio.run(main.main())
    assert actor.store['PROGRESS']['saved'] == 10
    assert not actor.events and not actor.rows
    actor.restarted = True
    asyncio.run(main.main())
    assert actor.store['SUMMARY']['restoredCount'] == 10
    assert len(calls) == len(set(calls)) == len(actor.events) == 12
    asyncio.run(main.main())
    assert len(actor.rows) == len(actor.events) == 12


def test_publish_resume_avoids_double_charge(monkeypatch, photos):
    actor = Run({'imageUrls': ['https://test/a'] * 27 + ['https://test/bad'],
                 'generateReport': False})
    monkeypatch.setattr(main, 'Actor', actor)

    async def download(client, url, **kwargs):
        return photos[0] if url.endswith('a') else b'bad'

    def analyze(raw, name, *args):
        if raw == b'bad':
            raise ValueError('bad')
        return dict(status='ok', sha256=main.hashlib.sha256(raw).hexdigest(),
                    url=name, issues=[], overallScore=80, verdict='keep')

    monkeypatch.setattr(main, '_download_bytes', download)
    monkeypatch.setattr(main, 'analyze_image_bytes', analyze)
    save = actor.set_value

    async def interrupt(key, value, **kwargs):
        await save(key, value, **kwargs)
        if key == 'PROGRESS' and value['published'] == 25:
            raise RuntimeError('simulated shutdown')

    actor.set_value = interrupt
    with pytest.raises(RuntimeError, match='simulated shutdown'):
        asyncio.run(main.main())
    assert len(actor.events) == 25
    actor.set_value = save
    asyncio.run(main.main())
    assert len(actor.events) == 27
    assert len(actor.rows) == 28
    assert actor.store['PROGRESS']['charged'] == 27
    assert actor.store['SUMMARY']['errorCount'] == 1


def test_unconfirmed_charge_blocks_replay(monkeypatch, photos):
    actor = Run({'imageUrls': ['https://test/0']})
    monkeypatch.setattr(main, 'Actor', actor)

    async def download(*args, **kwargs):
        return photos[0]

    monkeypatch.setattr(main, '_download_bytes', download)
    push = actor.push_data

    async def uncertain(*args, **kwargs):
        await push(*args, **kwargs)
        raise RuntimeError('receipt lost')

    actor.push_data = uncertain
    with pytest.raises(RuntimeError, match='receipt lost'):
        asyncio.run(main.main())
    with pytest.raises(main.ProgressError, match='Unconfirmed'):
        asyncio.run(main.main())
    assert len(actor.events) == 1
    actor.data['mode'] = 'strict'
    with pytest.raises(main.ProgressError, match='Inputs changed'):
        asyncio.run(main.main())


def test_storage_permissions():
    from src.download import validate_upload_selection
    args = json.loads(Path('.actor/input_schema.json').read_text())['properties']
    for name in ['uploadStoreIds', 'datasetId']:
        assert args[name]['resourcePermissions'] == ['READ']
        assert args[name]['editor'] == 'resourcePicker'
    url = 'https://api.apify.com/v2/key-value-stores/Test1/records/photo.jpg'
    validate_upload_selection({'uploadedFiles': [url], 'uploadStoreIds': ['Test1']})
    with pytest.raises(ValueError, match='matching'):
        validate_upload_selection({'productWorkbook': url, 'uploadStoreIds': ['Test2']})


def test_private_archive_minimizes_outputs_and_forces_cleanup(execute):
    actor = execute({'uploadedFiles': ['https://test/batch.zip'], 'privacyMode': True,
                     'generateReport': True, 'includeGps': True, 'cleanupCheckpoints': False})
    summary = actor.store['SUMMARY']
    assert summary['privacyMode'] and summary['reportKey'] is None and not summary['previewCount']
    assert 'REPORT.html' not in actor.store
    assert actor.store['PROGRESS']['cleaned'] and not any(k.startswith('ANALYSIS-') for k in actor.store)
    assert {row['archiveIndex'] for row in actor.rows} == {1, 2, 3}
    assert all(row['sourceIndex'] == 1 and row['sourceType'] == 'archive' for row in actor.rows)
    output = json.dumps([actor.store, actor.rows])
    for value in ['folder/', 'batch.zip', 'https://test', 'data:image', 'archivePath', 'sha256',
                  'gpsLatitude', 'cameraModel', 'dateTaken', 'perceptualHash', 'faceBox']:
        assert value not in output


def test_private_catalog(execute):
    actor = execute({'products': [
        {'sku': 'Confidential', 'variantId': 'private-red', 'imageUrls': ['https://test/0'] * 2},
        {'sku': 'Confidential', 'variantId': 'private-blue', 'imageUrl': 'https://test/1'}],
        'privacyMode': True})
    output = json.dumps([actor.store, actor.rows])
    assert all(k not in output for k in ('Confidential', 'private-red', 'private-blue', 'https://test'))
    assert [r['sku'] for r in actor.rows] == ['group-0001', 'group-0001', 'group-0002']
    assert all(r['needsReview'] for r in actor.store['SUMMARY']['products'])
    assert len(actor.events) == 3


def test_sensitive_links_withheld_even_from_errors_and_checkpoints(monkeypatch, photos):
    actor = Run({'products': [{'sku': 'group', 'imageUrls': [
        'https://test/client.jpg?signature=private-value', 'https://test/bad#private-value']}],
        'cleanupCheckpoints': False})
    monkeypatch.setattr(main, 'Actor', actor)

    async def download(client, url, **kwargs):
        return photos[0] if 'client' in url else b'bad'

    monkeypatch.setattr(main, '_download_bytes', download)
    asyncio.run(main.main())
    assert 'ANALYSIS-0000' in actor.store and 'REPORT.html' in actor.store
    assert all(not r['sourceUrl'] for r in actor.rows)
    assert actor.store['SUMMARY']['products'][0]['needsReview']
    for secret in ('private-value', 'client.jpg', 'https://test/'):
        assert secret not in json.dumps([actor.rows, actor.store])


def test_cleanup_resume_never_republishes(monkeypatch, execute):
    actor = Run({'imageUrls': ['https://test/0']})
    monkeypatch.setattr(main, 'Actor', actor)
    delete = actor.delete_value

    async def fail_cleanup(key):
        assert key == 'ANALYSIS-0000' and actor.store['PROGRESS']['phase'] == 'complete'
        # A backend that acknowledges a delete but still exposes the record.
        return None

    actor.delete_value = fail_cleanup
    with pytest.raises(main.ProgressError, match='Cleanup incomplete'):
        asyncio.run(main.main())
    assert 'ANALYSIS-0000' in actor.store
    actor.delete_value = delete
    asyncio.run(main.main())
    assert actor.store['PROGRESS']['cleaned'] and 'ANALYSIS-0000' not in actor.store
    assert len(actor.rows) == len(actor.events) == 1


def test_payment_limit_recheck_before_write(monkeypatch, execute):
    actor = Run({'imageUrls': ['https://test/0']})
    monkeypatch.setattr(main, 'Actor', actor)
    remaining = iter([1, 0])
    actor.calculate_max_event_charge_count_within_limit = lambda name: next(remaining)
    with pytest.raises(main.ProgressError, match='available budget'):
        asyncio.run(main.main())
    assert not actor.rows and not actor.events
    actor.prices['image-analyzed'] = 0.004
    actor.calculate_max_event_charge_count_within_limit = lambda name: 1
    with pytest.raises(main.ProgressError, match='Pricing changed'):
        asyncio.run(main.main())
    assert not actor.rows and not actor.events


def test_partial_receipt_stops_resubmission(monkeypatch, execute):
    actor = Run({'imageUrls': ['https://test/0']})
    monkeypatch.setattr(main, 'Actor', actor)
    push = actor.push_data

    async def partial(*args, **kwargs):
        await push(*args, **kwargs)
        return SimpleNamespace(charged_count=0)

    actor.push_data = partial
    with pytest.raises(main.ProgressError, match='Partial charge'):
        asyncio.run(main.main())
    with pytest.raises(main.ProgressError, match='Unconfirmed'):
        asyncio.run(main.main())
    assert len(actor.events) == 1 and 'ANALYSIS-0000' in actor.store


def test_reject_formula_and_invalid_privacy_flags(execute):
    with pytest.raises(ValueError, match='plain text'):
        execute({'productCsv': 'sku,imageUrl\n=1+1,https://test/0'})
    with pytest.raises(ValueError, match='boolean'):
        execute({'imageUrls': ['example'], 'privacyMode': 'false'})

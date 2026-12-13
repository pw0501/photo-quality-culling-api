"""Apify Actor entrypoint for Photo Quality, Blur, EXIF & Exposure Analyzer."""

from __future__ import annotations

import asyncio
from collections import Counter
import io
import os
import zipfile
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
from apify import Actor

from .analyzer import AuditConfig, analyze_image_bytes, annotate_duplicate_groups
from .catalog import Source, excel_products, input_sources, rank_products
from .report import build_html_report

MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024  # 200 MB cap (supports batch .zip archives)
MAX_SINGLE_IMAGE_BYTES = 50 * 1024 * 1024  # 50 MB cap per image
SUPPORTED_IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp'}
CHARGE_EVENT_NAME = 'image-analyzed'


async def _download_bytes(client: httpx.AsyncClient, url: str, max_bytes: int = MAX_DOWNLOAD_BYTES) -> bytes:
    """Download bytes from a URL with streaming size protection."""
    async with client.stream('GET', url, follow_redirects=True) as resp:
        resp.raise_for_status()
        content_length = resp.headers.get('content-length')
        if content_length and int(content_length) > max_bytes:
            raise ValueError(f'File exceeds maximum size limit ({max_bytes // (1024 * 1024)} MB).')

        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.aiter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f'File exceeds maximum size limit ({max_bytes // (1024 * 1024)} MB).')
            chunks.append(chunk)
        return b''.join(chunks)


def _display_name_from_url(url: str) -> str:
    """Return a clean filename for Apify uploaded file URLs, or keep full URL for external links."""
    parsed = urlparse(url)
    if parsed.hostname == 'api.apify.com' and '/records/' in parsed.path:
        base = unquote(parsed.path.rsplit('/records/', 1)[-1])
        return base or url
    return url


def _is_zip_payload(url: str, data: bytes) -> bool:
    if data[:4] == b'PK\x03\x04':
        return True
    path = urlparse(url).path.lower()
    return path.endswith('.zip')


MAX_ZIP_BYTES = 512 * 1024 * 1024
MAX_ZIP_IMAGES = 500
MAX_IMAGES = 1000
MAX_PREVIEWS = MAX_IMAGES


def _zip_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = []
    total = 0
    for info in archive.infolist():
        name = info.filename
        base = os.path.basename(name)
        if info.is_dir() or base.startswith('.') or '__MACOSX' in name.split('/'):
            continue
        if os.path.splitext(base)[1].lower() not in SUPPORTED_IMAGE_EXTS:
            continue
        total += info.file_size
        if total > MAX_ZIP_BYTES or len(members) >= MAX_ZIP_IMAGES:
            raise ValueError('ZIP exceeds 500 images or 512 MiB of expanded image files.')
        members.append(info)
    if not members:
        raise ValueError('ZIP contained no supported images.')
    return members


def _make_error_item(url: str, error_msg: str) -> dict[str, Any]:
    return {
        'url': url,
        'status': 'error',
        'verdict': 'error',
        'overallScore': None,
        'qualityGrade': None,
        'issues': ['download_or_decode_error'],
        'recommendations': ['Verify that the file/URL is a valid JPEG/PNG/WebP/TIFF image or ZIP archive.'],
        'lightroomRecipe': None,
        'width': None,
        'height': None,
        'megapixels': None,
        'aspectRatio': None,
        'orientation': None,
        'format': None,
        'fileSizeBytes': None,
        'sharpnessScore': None,
        'subjectSharpness': None,
        'backgroundSharpness': None,
        'bokehRatio': None,
        'focusDiagnosis': None,
        'isBlurry': None,
        'laplacianVariance': None,
        'tenengradMean': None,
        'exposureScore': None,
        'exposureStatus': None,
        'brightnessMean': None,
        'contrastStd': None,
        'dynamicRangeSpan': None,
        'highlightClipPct': None,
        'shadowClipPct': None,
        'suggestedEvShift': None,
        'histogram': None,
        'noiseLevel': None,
        'noiseScore': None,
        'colorScore': None,
        'compositionScore': None,
        'resolutionScore': None,
        'colorfulnessScore': None,
        'colorTemperature': None,
        'kelvinEstimate': None,
        'colorHarmony': None,
        'overallColor': None,
        'subjectColor': None,
        'backgroundColor': None,
        'accentColor': None,
        'colorWheel': None,
        'dominantColors': [],
        'whiteBackgroundPct': None,
        'isWhiteBackground': None,
        'perceptualHash': None,
        'duplicateGroupId': None,
        'isBestInGroup': None,
        'cameraMake': None,
        'cameraModel': None,
        'lensModel': None,
        'iso': None,
        'fNumber': None,
        'shutterSpeed': None,
        'focalLengthMm': None,
        'dateTaken': None,
        'hasGps': False,
        'gpsLatitude': None,
        'gpsLongitude': None,
        'error': error_msg,
    }


def _image_budget(demo: bool) -> int | None:
    manager = Actor.get_charging_manager()
    pricing = manager.get_pricing_info()
    if not pricing.is_pay_per_event:
        return None
    if pricing.per_event_prices.get('apify-default-dataset-item', 0) > 0:
        raise ValueError('Disable automatic Dataset row charges before using image-analyzed pricing.')
    if demo:
        return None
    if CHARGE_EVENT_NAME not in pricing.per_event_prices and Actor.is_at_home():
        raise ValueError('Configure the image-analyzed event in Apify Console before accepting requests.')
    return manager.calculate_max_event_charge_count_within_limit(CHARGE_EVENT_NAME)


async def _process_source(source: Source, raw: bytes | Exception, config: AuditConfig,
                          limit: int, previews: int, row_limit: int) -> tuple[list[dict], dict, int]:
    """Read ZIP entries one at a time. Return rows, thumbnails and known skipped entries."""
    label = _display_name_from_url(source.url) if source.upload else source.url
    rows: list[dict] = []
    thumbs: dict[str, str] = {}

    async def analyze(name: str, raw: bytes) -> dict:
        if len(raw) > MAX_SINGLE_IMAGE_BYTES:
            raise ValueError('Image exceeds the 50 MiB limit.')
        with_preview = len(thumbs) < previews
        result = await asyncio.to_thread(analyze_image_bytes, raw, name, config, with_preview)
        if isinstance(result, tuple):
            item, thumbs[name] = result
            return item
        return result

    skipped = 0
    try:
        if isinstance(raw, Exception):
            raise raw
        if _is_zip_payload(source.url, raw):
            if source.sku:
                raise ValueError('Product rows require individual image URLs, not ZIP archives.')
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                members = _zip_members(archive)
                successes = 0
                for member in members:
                    if successes >= limit or len(rows) >= row_limit:
                        break
                    name = f'{label}/{member.filename}'
                    try:
                        if member.file_size > MAX_SINGLE_IMAGE_BYTES:
                            raise ValueError('ZIP image exceeds the 50 MiB limit.')
                        img = await asyncio.to_thread(archive.read, member)
                        item = await analyze(name, img)
                    except Exception as exc:
                        item = _make_error_item(name, str(exc))
                    item['archivePath'] = member.filename
                    rows.append(item)
                    successes += item['status'] == 'ok'
                skipped = len(members) - len(rows)
        else:
            rows.append(await analyze(label, raw))
    except Exception as exc:
        rows.append(_make_error_item(label, str(exc)))
    for row in rows:
        kind = ('demo' if source.sample is not None else 'archive' if 'archivePath' in row
                else 'upload' if source.upload else 'url')
        row.update(sku=source.sku, variantId=source.variant, sourceType=kind,
                   sourceUrl=source.url if kind == 'url' else None, productRank=None)
    return rows, thumbs, skipped


async def _collect(sources: list[Source], config: AuditConfig, data: dict, budget: int | None):
    """Bound the download window and stop analysis before exceeding the budget."""
    results: list[dict] = []
    thumbs: dict[str, str] = {}
    concurrency = max(1, min(20, int(data.get('maxConcurrency', 4))))
    timeout = max(5, min(120, int(data.get('requestTimeoutSecs', 30))))
    previews = MAX_PREVIEWS if data.get('generateReport', True) else 0
    position = skipped = successes = 0
    remaining = MAX_IMAGES
    async with httpx.AsyncClient(timeout=timeout, headers={'User-Agent': 'PhotoQualityCullingAPI/1.2'}) as client:
        while position < len(sources) and remaining:
            allowance = remaining if budget is None else min(remaining, budget - successes)
            if allowance <= 0:
                break
            batch = sources[position:position + min(concurrency, allowance)]
            # Keep large archives out of concurrent download batches when identified upfront.
            for idx, candidate in enumerate(batch):
                if urlparse(candidate.url).path.lower().endswith('.zip'):
                    batch = batch[:max(1, idx)]
                    break
            # Direct URL downloads can return archives even without .zip suffixes.
            # Fetch a batch concurrently, then process archives against the live allowance.
            async def fetch(source: Source):
                try:
                    return source.sample if source.sample is not None else await _download_bytes(client, source.url)
                except Exception as exc:
                    return exc

            downloads = await asyncio.gather(*(fetch(s) for s in batch))
            for source, raw in zip(batch, downloads):
                allowance = remaining if budget is None else min(remaining, budget - successes)
                if allowance <= 0:
                    break
                rows, images, omitted = await _process_source(
                    source, raw, config, allowance, previews - len(thumbs), remaining,
                )
                results.extend(rows)
                thumbs.update(images)
                skipped += omitted
                successes += sum(i['status'] == 'ok' for i in rows)
                remaining -= len(rows)
                position += 1
            del downloads, raw
    return results, thumbs, skipped, len(sources) - position


async def main() -> None:
    async with Actor:
        data = await Actor.get_input() or {}
        workbook = data.get('productWorkbook')
        if workbook:
            async with httpx.AsyncClient(timeout=30) as client:
                raw = await _download_bytes(client, workbook, max_bytes=5 * 1024 * 1024)
            products = await asyncio.to_thread(excel_products, raw)
            data = {**data, 'products': [*(data.get('products') or []), *products]}
        sources = await input_sources(data)
        demo = sources[0].sample is not None
        budget = _image_budget(demo)
        mode = data.get('mode', 'general')
        if mode not in ('general', 'ecommerce', 'strict'):
            raise ValueError('Unknown audit mode.')
        config = AuditConfig(
            mode=mode,
            min_width=int(data.get('minWidth', 0)),
            min_height=int(data.get('minHeight', 0)),
            extract_colors=data.get('extractColors', True),
            detect_duplicates=data.get('detectDuplicates', True),
            duplicate_threshold=int(data.get('duplicateThreshold', 8)),
            include_gps=data.get('includeGps', False),
            min_exposure_score=float(data.get('minExposureScore', 0)),
            min_white_pct=float(data.get('minWhiteBackgroundPct', 85)),
            white_rgb=int(data.get('whiteMinRgb', 240)),
            max_noise=float(data.get('maxNoiseLevel', 45)),
            min_fill_pct=float(data.get('minProductFillPct', 0)),
            sharpness_min=float(data.get('minSharpness', 0)),
        )
        rows, thumbnails, skipped, pending = await _collect(sources, config, data, budget)
        duplicate_count = annotate_duplicate_groups(rows, config.duplicate_threshold) if config.detect_duplicates else 0
        # Byte identity across the batch is informational. Keep variant decisions isolated.
        copies = Counter(i['sha256'] for i in rows if i['status'] == 'ok')
        seen = set()
        for row in rows:
            digest = row.get('sha256')
            row.update(isExactDuplicate=digest in seen, identicalFileCount=copies[digest])
            if digest:
                seen.add(digest)
        picks = rank_products(rows)
        successful = [item for item in rows if item['status'] == 'ok']
        errors = [item for item in rows if item['status'] != 'ok']
        published = rows if data.get('includeFailedItems', True) else successful
        pricing = Actor.get_charging_manager().get_pricing_info()
        charge = pricing.is_pay_per_event and not demo
        # SDK writes the records before charging for those same rows.
        if charge:
            for start in range(0, len(successful), 100):
                batch = successful[start:start + 100]
                receipt = await Actor.push_data(batch, charged_event_name=CHARGE_EVENT_NAME)
                if receipt.charged_count != len(batch):
                    raise RuntimeError('Unexpected partial charge. Check the run before retrying.')
            if errors and data.get('includeFailedItems', True):
                await Actor.push_data(errors)
        elif published:
            await Actor.push_data(published)

        def urls(verdict: str) -> list[str]:
            return [i['sourceUrl'] for i in rows if i['verdict'] == verdict and i['sourceUrl']]

        count = len(successful)
        partial = bool(skipped or pending)
        report = data.get('generateReport', True)
        summary = {
            'releaseVersion': '1.2.1',
            'mode': config.mode,
            'demo': demo,
            'totalRequested': len(rows) + skipped + pending,
            'inputSourceCount': len(sources),
            'unprocessedSourceCount': pending,
            'skippedArchiveImageCount': skipped,
            'partial': partial,
            'stopReason': ('image_limit' if len(rows) >= MAX_IMAGES else 'budget_limit') if partial else None,
            'analyzedCount': count,
            'chargedImageCount': count if charge else 0,
            'errorCount': len(errors),
            'keptCount': sum(i['verdict'] == 'keep' for i in successful),
            'reviewCount': sum(i['verdict'] == 'review' for i in successful),
            'rejectedCount': sum(i['verdict'] == 'reject' for i in successful),
            'exactDuplicateCount': sum(row['isExactDuplicate'] for row in rows),
            'duplicateGroupsCount': duplicate_count,
            'averageOverallScore': round(sum(i['overallScore'] for i in successful) / count, 1) if count else None,
            'keepUrls': urls('keep'),
            'reviewUrls': urls('review'),
            'rejectUrls': urls('reject'),
            'errorUrls': urls('error'),
            'bestInDuplicateGroupUrls': [
                i['sourceUrl'] for i in successful
                if i['sourceUrl'] and i.get('duplicateGroupId') and i['isBestInGroup']
            ],
            'fileResults': [
                {'name': i['url'], 'type': i['sourceType'], 'verdict': i['verdict']}
                for i in rows if not i['sourceUrl']
            ],
            'products': picks,
            'previewCount': len(thumbnails),
            'reportKey': 'REPORT.html' if report else None,
        }
        await Actor.set_value('SUMMARY', summary)
        await Actor.set_value('OUTPUT', summary)
        if report:
            html = build_html_report(published, summary, thumbnails=thumbnails,
                                     default_lang=data.get('reportLanguage', 'en'))
            await Actor.set_value('REPORT.html', html, content_type='text/html; charset=utf-8')
        Actor.log.info('Analyzed %d images, %d errors, %d product groups, partial=%s.',
                       count, len(errors), len(picks), partial)

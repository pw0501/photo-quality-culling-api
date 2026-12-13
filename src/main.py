"""Apify Actor entrypoint for Photo Quality, Blur, EXIF & Exposure Analyzer."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from collections import Counter
import io
import hashlib
import struct
from contextlib import ExitStack
import os
import zipfile
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
from apify import Actor

from .analyzer import AuditConfig, analyze_image_bytes, annotate_duplicate_groups
from .catalog import Source, excel_products, input_sources, rank_products
from .download import validate_upload_selection, MIB, describe_error, download as _download_bytes
from .progress import Progress, ProgressError
from .report import build_html_report

MAX_SINGLE_IMAGE_BYTES = 50 * 1024 * 1024  # 50 MB cap per image
SUPPORTED_IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp'}
CHARGE_EVENT_NAME = 'image-analyzed'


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


MAX_ZIP_BYTES = 3072 * MIB
MAX_ZIP_IMAGES = 1000
MAX_IMAGES = 1000
MAX_PREVIEWS = MAX_IMAGES


def _open_archive(stream):
    # Bound metadata before ZipFile allocates its member index. Ordinary ZIP only.
    stream.seek(0, 2)
    end = stream.tell()
    stream.seek(max(0, end - 65557))
    tail = stream.read()
    offset = tail.rfind(b'PK\x05\x06')
    if offset < 0 or len(tail) - offset < 22:
        raise zipfile.BadZipFile()
    entries, directory = struct.unpack_from('<HI', tail, offset + 10)
    if entries > 4096 or directory > 4 * MIB or tail[max(0, offset-20):offset-16] == b'PK\x06\x07':
        raise ValueError('ZIP index too large or ZIP64 / ZIP 目錄過大或使用 ZIP64，請分拆')
    stream.seek(0)
    return zipfile.ZipFile(stream)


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
            raise ValueError('ZIP exceeds 1,000 images or 3 GiB expanded / 解壓超出上限，請分拆')
        members.append(info)
    if not members:
        raise ValueError('ZIP contained no supported images / 無支援圖片，請使用 JPEG、PNG、WebP、TIFF 或 BMP')
    return members


def _make_error_item(url: str, error_msg: str) -> dict[str, Any]:
    return {
        'url': url,
        'status': 'error',
        'verdict': 'error',
        'overallScore': None,
        'qualityGrade': None,
        'issues': ['download_or_decode_error'],
        'recommendations': [error_msg],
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


async def _process_source(source: Source, raw: Any, config: AuditConfig,
                          limit: int, previews: int, row_limit: int, progress=None) -> tuple[list[dict], dict, int]:
    """Read ZIP entries one at a time. Return rows, thumbnails and known skipped entries."""
    label = _display_name_from_url(source.url) if source.upload else source.url
    rows: list[dict] = []
    thumbs: dict[str, str] = {}

    async def analyze(name: str, raw: bytes) -> dict:
        if len(raw) > MAX_SINGLE_IMAGE_BYTES:
            raise ValueError('Image exceeds the 50 MiB limit.')
        with_preview = len(thumbs) < previews
        # Spend the preview budget on small batches, keeping long reports bounded.
        position = progress.index if progress else len(thumbs)
        edge = 640 if position < 60 else 384 if position < 180 else 192
        result = await asyncio.to_thread(analyze_image_bytes, raw, name,
                                         replace(config, preview_edge=edge), with_preview)
        if isinstance(result, tuple):
            item, thumbs[name] = result
            return item
        return result

    def identify(item):
        kind = ('demo' if source.sample is not None else 'archive' if 'archivePath' in item
                else 'upload' if source.upload else 'url')
        item.update(sku=source.sku, variantId=source.variant, sourceType=kind,
                    sourceUrl=source.url if kind == 'url' else None, productRank=None)
        return item

    async def process(name, payload, member=None, remaining=None):
        digest = None
        if progress and progress.index < len(progress.saved):
            digest = hashlib.sha256(payload).hexdigest() if isinstance(payload, bytes) else None
            restored = progress.replay(name, digest)
            if restored['preview']:
                thumbs[name] = restored['preview']
            return restored['row']
        try:
            if isinstance(payload, Exception):
                raise payload
            item = await analyze(name, payload)
            digest = item['sha256']
        except Exception as exc:
            item = _make_error_item(name, describe_error(exc))
            if isinstance(payload, bytes):
                digest = hashlib.sha256(payload).hexdigest()
        if member:
            item['archivePath'] = member.filename
        identify(item)
        if progress:
            await progress.record(item, thumbs.get(name), digest, remaining)
        return item

    skipped = 0
    try:
        if isinstance(raw, Exception):
            raise raw
        stream = io.BytesIO(raw) if isinstance(raw, bytes) else raw
        prefix = stream.read(4)
        stream.seek(0)
        if _is_zip_payload(source.url, prefix):
            if source.sku:
                raise ValueError('Product rows require individual image URLs, not ZIP archives.')
            with _open_archive(stream) as archive:
                members = _zip_members(archive)
                Actor.log.info('ZIP: %d images queued / 待處理', len(members))
                successes = 0
                for member in members:
                    if successes >= limit or len(rows) >= row_limit:
                        break
                    name = f'{label}/{member.filename}'
                    try:
                        if member.file_size > MAX_SINGLE_IMAGE_BYTES:
                            raise ValueError('ZIP image exceeds 50 MiB / 單張圖片過大')
                        img = await asyncio.to_thread(archive.read, member)
                    except Exception as exc:
                        img = exc
                    try:
                        item = await process(name, img, member, len(members) - len(rows) - 1)
                    finally:
                        del img
                    rows.append(item)
                    successes += item['status'] == 'ok'
                    if len(rows) % 10 == 0 or len(rows) == len(members) or successes >= limit or len(rows) >= row_limit:
                        Actor.log.info('ZIP: %d/%d processed, %d remaining / 剩餘', len(rows), len(members), len(members) - len(rows))
                skipped = len(members) - len(rows)
        else:
            rows.append(await process(label, stream.read(MAX_SINGLE_IMAGE_BYTES + 1)))
    except ProgressError:
        raise
    except Exception as exc:
        rows.append(await process(label, exc.with_traceback(None)))
    return rows, thumbs, skipped


async def _collect(sources: list[Source], config: AuditConfig, data: dict, budget: int | None, progress=None):
    """Bound the download window and stop analysis before exceeding the budget."""
    results: list[dict] = []
    thumbs: dict[str, str] = {}
    concurrency = max(1, min(20, int(data.get('maxConcurrency', 4))))
    timeout = max(5, min(120, int(data.get('requestTimeoutSecs', 30))))
    previews = MAX_PREVIEWS if data.get('generateReport', True) else 0
    download_limit = int(data.get('maxDownloadMiB', 2048))
    if not 1 <= download_limit <= 2048:
        raise ValueError('maxDownloadMiB must be between 1 and 2048')
    position = skipped = successes = 0
    remaining = MAX_IMAGES
    async with httpx.AsyncClient(timeout=timeout, headers={'User-Agent': 'PhotoQualityCullingAPI/1.5'}) as client:
        while position < len(sources) and remaining:
            allowance = remaining if budget is None else min(remaining, budget - successes)
            if allowance <= 0:
                break
            batch = sources[position:position + min(concurrency, allowance)]
            # Keep large archives out of concurrent download batches when identified upfront.
            for idx, candidate in enumerate(batch):
                if candidate.upload or urlparse(candidate.url).path.lower().endswith('.zip'):
                    batch = batch[:max(1, idx)]
                    break
            # Direct URL downloads can return archives even without .zip suffixes.
            # Fetch a batch concurrently, then process archives against the live allowance.
            async def fetch(source: Source):
                try:
                    if source.sample is not None:
                        return source.sample
                    result = await _download_bytes(client, source.url, max_bytes=download_limit * MIB,
                                                   upload=source.upload)
                    if hasattr(result, 'close'):
                        stack.callback(result.close)
                    return result
                except Exception as exc:
                    return exc

            with ExitStack() as stack:
                downloads = await asyncio.gather(*(fetch(s) for s in batch))
                for source, raw in zip(batch, downloads):
                    allowance = remaining if budget is None else min(remaining, budget - successes)
                    if allowance <= 0:
                        break
                    rows, images, omitted = await _process_source(
                        source, raw, config, allowance, previews - len(thumbs), remaining, progress,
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
        validate_upload_selection(data)
        workbook = data.get('productWorkbook')
        if workbook:
            async with httpx.AsyncClient(timeout=30) as client:
                try:
                    raw = await _download_bytes(client, workbook, max_bytes=5 * MIB, upload=True, workbook=True)
                except Exception as exc:
                    raise ValueError(describe_error(exc)) from None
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
            check_headroom=data.get('checkHeadroom', True),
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
            require_white=data.get('requireWhiteBackground', False),
            require_resolution=data.get('requireMinimumResolution',
                                        mode == 'strict' or bool(data.get('minWidth') or data.get('minHeight'))),
            min_fill_pct=(float(data.get('minProductFillPct') or 75)
                          if data.get('requireProductFill', bool(data.get('minProductFillPct'))) else 0),
            sharpness_min=float(data.get('minSharpness', 0)),
        )
        progress = Progress(Actor, sources, data)
        await progress.load()
        if progress.state['phase'] == 'complete':
            Actor.log.info('Already completed, no writes or charges repeated.')
            return
        pricing = Actor.get_charging_manager().get_pricing_info()
        charge = pricing.is_pay_per_event and not demo
        if progress.state['phase'] == 'publish':
            if progress.state['paid'] != charge:
                raise ProgressError('Pricing changed during recovery.')
            rows = [entry['row'] for entry in progress.saved]
            thumbnails = {e['row']['url']: e['preview'] for e in progress.saved if e['preview']}
            skipped, pending = progress.state['skipped'], progress.state['unprocessed']
        else:
            progress.state['paid'] = charge
            rows, thumbnails, skipped, pending = await _collect(sources, config, data, budget, progress)
            await progress.ready(skipped, pending)
        progress.saved.clear()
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
        if charge:
            await progress.publish(successful, True, CHARGE_EVENT_NAME)
            if data.get('includeFailedItems', True):
                await progress.publish(errors, False, CHARGE_EVENT_NAME, len(successful))
        else:
            await progress.publish(published, False, CHARGE_EVENT_NAME)

        def urls(verdict: str) -> list[str]:
            return [i['sourceUrl'] for i in rows if i['verdict'] == verdict and i['sourceUrl']]

        count = len(successful)
        partial = bool(skipped or pending)
        report = data.get('generateReport', True)
        summary = {
            'releaseVersion': '1.5',
            'restoredCount': progress.reused,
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
            'photographyReviewCount': sum(bool(i.get('photographyWarnings')) for i in successful),
            'photographyWarningCounts': dict(Counter(flag for i in successful
                                                      for flag in i.get('photographyWarnings', []))),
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
            html = await asyncio.to_thread(build_html_report, published, summary, thumbnails=thumbnails,
                                     default_lang=data.get('reportLanguage', 'en'))
            thumbnails.clear()
            await Actor.set_value('REPORT.html', html, content_type='text/html; charset=utf-8')
        if errors and not successful:
            raise RuntimeError('No images analyzed / 未能分析任何圖片。Check SUMMARY and Dataset. ' + errors[0]['error'])
        progress.state.update(phase='complete')
        await progress.persist()
        Actor.log.info('Analyzed %d images, %d errors, %d product groups, partial=%s.',
                       count, len(errors), len(picks), partial)

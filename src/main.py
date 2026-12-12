"""Apify Actor entrypoint for Photo Quality, Blur, EXIF & Exposure Analyzer."""

from __future__ import annotations

import asyncio
import io
import os
import zipfile
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
from apify import Actor

from .analyzer import AuditConfig, analyze_image_bytes, annotate_duplicate_groups
from .report import build_html_report
from .samples import generate_example_images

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
    if 'api.apify.com' in (parsed.netloc or '') and '/records/' in parsed.path:
        base = unquote(parsed.path.rsplit('/records/', 1)[-1])
        return base or url
    return url


def _is_zip_payload(url: str, data: bytes) -> bool:
    if data[:4] == b'PK\x03\x04':
        return True
    path = urlparse(url).path.lower()
    return path.endswith('.zip')


def _extract_images_from_zip(zip_bytes: bytes, source_label: str) -> list[tuple[str, bytes]]:
    """Safely extract supported image files from a ZIP archive."""
    extracted: list[tuple[str, bytes]] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            base = os.path.basename(name)
            if not base or base.startswith('.') or '__MACOSX' in name.split('/'):
                continue
            ext = os.path.splitext(base)[1].lower()
            if ext not in SUPPORTED_IMAGE_EXTS:
                continue
            if info.file_size > MAX_SINGLE_IMAGE_BYTES:
                continue
            extracted.append((f'{source_label}/{name}', zf.read(info)))
    return extracted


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


async def main() -> None:
    async with Actor:
        actor_input = await Actor.get_input() or {}

        raw_uploads = actor_input.get('uploadedFiles') or []
        if isinstance(raw_uploads, str):
            raw_uploads = [raw_uploads]
        uploaded_urls = [str(u).strip() for u in raw_uploads if str(u).strip()]

        raw_urls = actor_input.get('imageUrls') or []
        if isinstance(raw_urls, str):
            raw_urls = [raw_urls]
        cleaned_urls = [str(u).strip() for u in raw_urls if str(u).strip()]

        # Smart UX: if user uploaded files directly and left the prefilled "example",
        # skip "example" so they only audit and pay for their own photos.
        if uploaded_urls:
            cleaned_urls = [u for u in cleaned_urls if u.lower() != 'example']
        elif not cleaned_urls:
            cleaned_urls = ['example']

        mode = str(actor_input.get('mode', 'general')).lower()
        if mode not in {'general', 'ecommerce', 'strict'}:
            mode = 'general'

        report_language = str(actor_input.get('reportLanguage', 'en'))
        if report_language not in {'en', 'zh-TW', 'zh-CN', 'ja'}:
            report_language = 'en'

        config = AuditConfig(
            mode=mode,
            min_width=int(actor_input.get('minWidth', 0) or 0),
            min_height=int(actor_input.get('minHeight', 0) or 0),
            extract_colors=bool(actor_input.get('extractColors', True)),
            detect_duplicates=bool(actor_input.get('detectDuplicates', True)),
            duplicate_threshold=int(actor_input.get('duplicateThreshold', 8) or 8),
        )
        max_concurrency = max(1, min(20, int(actor_input.get('maxConcurrency', 8) or 8)))
        timeout_secs = max(5, min(120, int(actor_input.get('requestTimeoutSecs', 30) or 30)))
        include_failed = bool(actor_input.get('includeFailedItems', True))

        # Combine uploaded files (first) + imageUrls
        source_entries: list[tuple[str, bytes | None]] = []
        for up_url in uploaded_urls:
            source_entries.append((up_url, None))

        for entry in cleaned_urls:
            if entry.lower() == 'example':
                for sample_url, sample_bytes in generate_example_images():
                    source_entries.append((sample_url, sample_bytes))
            else:
                source_entries.append((entry, None))

        if not source_entries:
            Actor.log.warning('No uploaded files or image URLs provided. Exiting.')
            return

        Actor.log.info(
            'Starting Photo Quality & Culling audit for %d input source(s) in mode=%s (concurrency=%d)',
            len(source_entries),
            config.mode,
            max_concurrency,
        )

        semaphore = asyncio.Semaphore(max_concurrency)
        headers = {
            'User-Agent': 'PhotoQualityCullingAPI/1.3 (+https://apify.com)',
            'Accept': 'image/*,application/zip,*/*;q=0.8',
        }
        thumbnails: dict[str, str] = {}

        async def _process_source(
            client: httpx.AsyncClient,
            src_url: str,
            prefetched_bytes: bytes | None,
        ) -> list[dict[str, Any]]:
            async with semaphore:
                label = _display_name_from_url(src_url)
                try:
                    raw_bytes = (
                        prefetched_bytes
                        if prefetched_bytes is not None
                        else await _download_bytes(client, src_url)
                    )

                    # Support .zip archives containing multiple photos
                    if _is_zip_payload(src_url, raw_bytes):
                        zip_images = await asyncio.to_thread(_extract_images_from_zip, raw_bytes, label)
                        if not zip_images:
                            return [_make_error_item(label, 'ZIP archive contained no supported image files.')]
                        batch_items: list[dict[str, Any]] = []
                        for img_label, img_data in zip_images:
                            try:
                                res = await asyncio.to_thread(analyze_image_bytes, img_data, img_label, config, True)
                                assert isinstance(res, tuple)
                                item, thumb_uri = res
                                if len(thumbnails) < 120:
                                    thumbnails[img_label] = thumb_uri
                                batch_items.append(item)
                            except Exception as exc:
                                batch_items.append(_make_error_item(img_label, str(exc)))
                        return batch_items

                    if len(raw_bytes) > MAX_SINGLE_IMAGE_BYTES:
                        raise ValueError(
                            f'Image exceeds maximum size limit ({MAX_SINGLE_IMAGE_BYTES // (1024 * 1024)} MB).'
                        )
                    res = await asyncio.to_thread(analyze_image_bytes, raw_bytes, label, config, True)
                    assert isinstance(res, tuple)
                    item, thumb_uri = res
                    if len(thumbnails) < 120:
                        thumbnails[label] = thumb_uri
                    return [item]
                except Exception as exc:
                    Actor.log.warning('Failed to process %s: %s', label, exc)
                    return [_make_error_item(label, str(exc))]

        async with httpx.AsyncClient(timeout=timeout_secs, headers=headers) as client:
            nested_results = await asyncio.gather(
                *[_process_source(client, url, raw_bytes) for url, raw_bytes in source_entries]
            )

        results: list[dict[str, Any]] = [item for group in nested_results for item in group]

        duplicate_groups = 0
        if config.detect_duplicates:
            duplicate_groups = annotate_duplicate_groups(results, threshold=config.duplicate_threshold)

        published_items: list[dict[str, Any]] = []
        keep_urls: list[str] = []
        review_urls: list[str] = []
        reject_urls: list[str] = []
        error_urls: list[str] = []
        best_in_dup_urls: list[str] = []
        scores: list[float] = []

        for item in results:
            if item['status'] == 'ok':
                charge_res = await Actor.charge(event_name=CHARGE_EVENT_NAME, count=1)
                if charge_res.event_charge_limit_reached and charge_res.charged_count == 0:
                    Actor.log.info('User spending limit reached after %d images. Stopping gracefully.', len(scores))
                    break
                await Actor.push_data(item)
                published_items.append(item)
                scores.append(float(item['overallScore']))

                if item['verdict'] == 'keep':
                    keep_urls.append(item['url'])
                elif item['verdict'] == 'review':
                    review_urls.append(item['url'])
                else:
                    reject_urls.append(item['url'])

                if item.get('duplicateGroupId') and item.get('isBestInGroup'):
                    best_in_dup_urls.append(item['url'])

                if charge_res.event_charge_limit_reached:
                    Actor.log.info('User spending limit reached after %d images. Stopping gracefully.', len(scores))
                    break
            else:
                error_urls.append(item['url'])
                if include_failed:
                    await Actor.push_data(item)
                    published_items.append(item)

        summary = {
            'mode': config.mode,
            'totalRequested': len(results),
            'analyzedCount': len(scores),
            'errorCount': len(error_urls),
            'keptCount': len(keep_urls),
            'reviewCount': len(review_urls),
            'rejectedCount': len(reject_urls),
            'duplicateGroupsCount': duplicate_groups,
            'averageOverallScore': round(sum(scores) / len(scores), 1) if scores else None,
            'keepUrls': keep_urls,
            'reviewUrls': review_urls,
            'rejectUrls': reject_urls,
            'bestInDuplicateGroupUrls': best_in_dup_urls,
            'errorUrls': error_urls,
            'reportKey': 'REPORT.html',
        }
        await Actor.set_value('SUMMARY', summary)

        report_html = build_html_report(
            published_items,
            summary,
            thumbnails=thumbnails,
            default_lang=report_language,
        )
        await Actor.set_value('REPORT.html', report_html, content_type='text/html; charset=utf-8')
        Actor.log.info(
            'Audit complete: analyzed=%d, keep=%d, review=%d, reject=%d. Visual report saved to "REPORT.html".',
            len(scores),
            len(keep_urls),
            len(review_urls),
            len(reject_urls),
        )

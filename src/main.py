"""Apify Actor entrypoint for Photo Quality, Blur, EXIF & Exposure Analyzer."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from apify import Actor

from .analyzer import AuditConfig, analyze_image_bytes, annotate_duplicate_groups
from .report import build_html_report
from .samples import generate_example_images

MAX_IMAGE_BYTES = 50 * 1024 * 1024  # 50 MB safety cap per image
CHARGE_EVENT_NAME = 'image-analyzed'


async def _download_image(client: httpx.AsyncClient, url: str) -> bytes:
    """Download an image with streaming size protection."""
    async with client.stream('GET', url, follow_redirects=True) as resp:
        resp.raise_for_status()
        content_length = resp.headers.get('content-length')
        if content_length and int(content_length) > MAX_IMAGE_BYTES:
            raise ValueError(f'Image exceeds maximum size limit ({MAX_IMAGE_BYTES // (1024 * 1024)} MB).')

        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.aiter_bytes():
            total += len(chunk)
            if total > MAX_IMAGE_BYTES:
                raise ValueError(f'Image exceeds maximum size limit ({MAX_IMAGE_BYTES // (1024 * 1024)} MB).')
            chunks.append(chunk)
        return b''.join(chunks)


def _make_error_item(url: str, error_msg: str) -> dict[str, Any]:
    return {
        'url': url,
        'status': 'error',
        'verdict': 'error',
        'overallScore': None,
        'issues': ['download_or_decode_error'],
        'recommendations': ['Verify that the image URL is publicly accessible and points to a valid JPEG/PNG/WebP/TIFF file.'],
        'width': None,
        'height': None,
        'megapixels': None,
        'aspectRatio': None,
        'orientation': None,
        'format': None,
        'fileSizeBytes': None,
        'sharpnessScore': None,
        'isBlurry': None,
        'laplacianVariance': None,
        'tenengradMean': None,
        'exposureScore': None,
        'exposureStatus': None,
        'brightnessMean': None,
        'contrastStd': None,
        'highlightClipPct': None,
        'shadowClipPct': None,
        'noiseLevel': None,
        'noiseScore': None,
        'colorScore': None,
        'compositionScore': None,
        'resolutionScore': None,
        'colorfulnessScore': None,
        'colorTemperature': None,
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

        raw_urls = actor_input.get('imageUrls')
        if not raw_urls:
            raw_urls = ['example']
        elif isinstance(raw_urls, str):
            raw_urls = [raw_urls]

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

        tasks_spec: list[tuple[str, bytes | None]] = []
        for entry in raw_urls:
            cleaned = str(entry).strip()
            if not cleaned:
                continue
            if cleaned.lower() == 'example':
                for sample_url, sample_bytes in generate_example_images():
                    tasks_spec.append((sample_url, sample_bytes))
            else:
                tasks_spec.append((cleaned, None))

        if not tasks_spec:
            Actor.log.warning('No valid image URLs provided. Exiting.')
            return

        Actor.log.info(
            'Starting Photo Quality & Culling audit for %d image(s) in mode=%s (concurrency=%d)',
            len(tasks_spec),
            config.mode,
            max_concurrency,
        )

        semaphore = asyncio.Semaphore(max_concurrency)
        headers = {
            'User-Agent': 'PhotoQualityCullingAPI/1.2 (+https://apify.com)',
            'Accept': 'image/*,*/*;q=0.8',
        }
        thumbnails: dict[str, str] = {}

        async def _process_one(
            client: httpx.AsyncClient,
            url: str,
            prefetched_bytes: bytes | None,
        ) -> dict[str, Any]:
            async with semaphore:
                try:
                    img_bytes = prefetched_bytes if prefetched_bytes is not None else await _download_image(client, url)
                    res = await asyncio.to_thread(analyze_image_bytes, img_bytes, url, config, True)
                    assert isinstance(res, tuple)
                    item, thumb_uri = res
                    # Cap embedded thumbnails at 120 images so REPORT.html stays fast in browser
                    if len(thumbnails) < 120:
                        thumbnails[url] = thumb_uri
                    return item
                except Exception as exc:
                    Actor.log.warning('Failed to process %s: %s', url, exc)
                    return _make_error_item(url, str(exc))

        async with httpx.AsyncClient(timeout=timeout_secs, headers=headers) as client:
            results = await asyncio.gather(
                *[_process_one(client, url, raw_bytes) for url, raw_bytes in tasks_spec]
            )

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
            'totalRequested': len(tasks_spec),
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

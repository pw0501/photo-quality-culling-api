"""Normalize image requests and rank only the delivered rows for each variant."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from apify import Actor

from .archives import open_archive

MAX_SOURCES = 1000


@dataclass(frozen=True)
class Source:
    url: str
    sku: str | None = None
    variant: str | None = None
    upload: bool = False
    sample: bytes | None = None


def _list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(s, str) for s in value):
        raise ValueError('Expected a list of image URL strings.')
    return [s.strip() for s in value if s.strip()]


def _product(row: dict) -> list[Source]:
    sku = str(row['sku'] if row.get('sku') is not None else '').strip()
    variant = str(row['variantId'] if row.get('variantId') is not None else '').strip() or None
    urls = _list(row.get('imageUrls') or row.get('imageUrl') or [])
    if not sku or not urls:
        raise ValueError('Each product needs a non-empty sku and imageUrls or imageUrl.')
    if any(len(v) > 256 or v.lstrip().startswith(tuple('=+-@＝＋－＠')) or
           any(ord(c) < 32 for c in v) for v in (sku, variant or '')):
        raise ValueError('Use short, plain text SKU and variant identifiers without formula prefixes.')
    return [Source(url, sku, variant) for url in urls]


def excel_products(raw: bytes) -> list[dict]:
    """Read plain values from the first worksheet, with bounded archive expansion."""
    from openpyxl import load_workbook

    if len(raw) > 5 * 1024 * 1024:
        raise ValueError('Workbook exceeds 5 MiB.')
    with open_archive(io.BytesIO(raw), max_entries=500) as archive:
        members = archive.infolist()
        if len(members) > 500 or sum(i.file_size for i in members) > 32 * 1024 * 1024:
            raise ValueError('Workbook exceeds 32 MiB expanded or 500 archive members.')
        if any(i.filename.lower().endswith('.bin') or i.filename.lower().startswith('xl/externallinks/') for i in members):
            raise ValueError('Use a macro-free .xlsx workbook.')
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(max_col=32)
        headers = [str(c.value or '').strip() for c in next(rows, ())]
        if not {'sku', 'imageUrl'}.issubset(headers):
            raise ValueError('The first worksheet needs sku and imageUrl headers.')
        fields = {key: headers.index(key) for key in ('sku', 'imageUrl', 'variantId') if key in headers}
        products = []
        for number, cells in enumerate(rows, start=2):
            if number > MAX_SOURCES + 1:
                raise ValueError('Workbook exceeds 1,000 data rows.')
            if not cells or all(c.value is None for c in cells):
                continue
            if any(cell.data_type in ('f', 'e') for cell in cells):
                raise ValueError(f'Use plain values in worksheet row {number}.')
            products.append({key: cells[i].value for key, i in fields.items()})
        if not products:
            raise ValueError('The first worksheet contains no product rows.')
        return products
    finally:
        book.close()


async def input_sources(data: dict) -> list[Source]:
    uploads = _list(data.get('uploadedFiles') or [])
    urls = _list(data.get('imageUrls') or [])
    sources = [Source(url, upload=True) for url in uploads]
    sources.extend(Source(url) for url in urls if url.lower() != 'example')
    products = data.get('products') or []
    if not isinstance(products, list) or not all(isinstance(row, dict) for row in products):
        raise ValueError('products must be a JSON array of objects.')
    for row in products:
        sources.extend(_product(row))

    table = (data.get('productCsv') or '').strip().lstrip('\ufeff')
    if table:
        delimiter = '\t' if '\t' in table.splitlines()[0] else ','
        reader = csv.DictReader(io.StringIO(table), delimiter=delimiter)
        if not {'sku', 'imageUrl'}.issubset(reader.fieldnames or []):
            raise ValueError('Paste CSV or TSV with headers sku,variantId,imageUrl.')
        for row in reader:
            sources.extend(_product(row))

    dataset_id = (data.get('datasetId') or '').strip()
    if dataset_id:
        dataset = await Actor.open_dataset(id=dataset_id)
        async for row in dataset.iterate_items(limit=MAX_SOURCES + 1):
            sources.extend(_product(dict(row)))
            if len(sources) > MAX_SOURCES:
                break

    if len(sources) > MAX_SOURCES:
        raise ValueError(f'Split your input into batches of at most {MAX_SOURCES} URLs.')
    if not sources:
        if any(url.lower() == 'example' for url in urls) and not (table or dataset_id):
            from .samples import generate_example_images
            return [Source(url, sample=raw) for url, raw in generate_example_images()]
        raise ValueError('Provide photos, product rows or image URLs. Use ["example"] for the demo.')
    for source in sources:
        if len(source.url) > 8192 or any(ord(c) < 32 for c in source.url):
            raise ValueError('Invalid source URL.')
        parsed = urlparse(source.url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None:
            raise ValueError('Expected HTTP or HTTPS image URLs.')
    return sources


def rank_products(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        if row.get('sku'):
            groups.setdefault((row['sku'], row['variantId']), []).append(row)
    picks = []
    for (sku, variant), items in groups.items():
        eligible = [i for i in items if i['verdict'] == 'keep' and i.get('sourceUrl')]
        eligible.sort(key=lambda i: (i['overallScore'], i['sharpnessScore']), reverse=True)
        for rank, item in enumerate(eligible, 1):
            item['productRank'] = rank
        picks.append({
            'sku': sku, 'variantId': variant,
            'suggestedMainUrl': eligible[0]['sourceUrl'] if eligible else None,
            'backupUrls': [i['sourceUrl'] for i in eligible[1:]],
            'reviewReasons': sorted({reason for i in items for reason in i['issues']}),
            'needsReview': not eligible,
        })
    return picks

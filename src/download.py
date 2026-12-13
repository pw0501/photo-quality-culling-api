"""Stream sources into temporary storage. Only Apify record uploads get run credentials."""
import asyncio
import os
import re
import shutil
import tempfile
import zipfile

import httpx

from .memory import release_cache

MIB = 1024 * 1024
RECORD = re.compile(r"https://api\.apify\.com/v2/key-value-stores/[a-zA-Z0-9]+/records/[^/?#\\]+")


def validate_upload_selection(data):
    stores = data.get('uploadStoreIds') or []
    if not isinstance(stores, list) or not all(isinstance(s, str) for s in stores):
        raise ValueError('Choose private upload stores from the storage picker.')
    if not stores:
        return  # Public or signed links and Actor-owned stores need no picker.
    uploads = data.get('uploadedFiles') or []
    if isinstance(uploads, str):
        uploads = [uploads]
    for url in [*uploads, data.get('productWorkbook')]:
        if url and RECORD.fullmatch(url):
            store = url.split('/')[5]
            if store not in stores:
                raise ValueError('Select the matching Private upload store / 請選取上載連結對應的私人儲存區')


def upload_headers(url, upload):
    token = os.environ.get("APIFY_TOKEN")
    if upload and token and RECORD.fullmatch(url):
        parsed = httpx.URL(url)
        if (parsed.host == "api.apify.com" and parsed.scheme == "https"
                and parsed.path.split("/")[-1] not in ("", ".", "..")
                and len(parsed.path.split("/")) == 6):
            return {"Authorization": f"Bearer {token}"}
    return {}


async def download(client, url, max_bytes=2048 * MIB, *, upload=False, workbook=False):
    """Caller owns the file. Bytes are returned only for the small workbook parser."""
    headers = upload_headers(url, upload)
    limit = max_bytes
    f = tempfile.TemporaryFile(mode="w+b")
    try:
        async with client.stream("GET", url, headers=headers, follow_redirects=False) as first:
            response = first
            if first.is_redirect:
                # Rebuild the request without credentials, including on same-host redirects.
                target = first.next_request
                if not target or target.url.scheme not in ("https", "http") or (headers and target.url.scheme != "https"):
                    raise ValueError("Invalid file redirect / 檔案轉址無效")
                response = await client.send(client.build_request("GET", target.url),
                                             stream=True, follow_redirects=True)
            try:
                response.raise_for_status()
                size = int(response.headers.get("content-length", 0))
                if size > limit:
                    raise ValueError(f"Download exceeds {limit // MIB} MiB / 下載超出上限，請分拆檔案")
                if size and size + 32 * MIB > shutil.disk_usage(tempfile.gettempdir()).free:
                    raise ValueError("Insufficient temporary disk space / 暫存空間不足，請分拆檔案")
                async for block in response.aiter_bytes(chunk_size=256 * 1024):
                    if f.tell() + len(block) > limit:
                        raise ValueError(f"Download exceeds {limit // MIB} MiB / 下載超出上限，請分拆檔案")
                    if f.tell() == 0 and not workbook and not block.startswith(b"PK"):
                        limit = min(limit, 50 * MIB)
                    f.write(block)
                    if f.tell() % (64 * MIB) == 0:
                        await asyncio.to_thread(release_cache, f)
            finally:
                if response is not first:
                    await response.aclose()
        if f.tell() >= 32 * MIB:
            await asyncio.to_thread(release_cache, f)
        f.seek(0)
        if workbook:
            result = f.read()
            f.close()
            return result
        return f
    except BaseException:
        f.close()
        raise


def describe_error(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return f"HTTP {code}: access denied. For Apify uploads, select Private upload stores (read only) / 請選取對應的私人上載儲存區"
        return f"HTTP {code}: file download failed / 下載失敗，請檢查來源"
    if isinstance(exc, httpx.TimeoutException):
        return "Download timed out / 下載逾時，請分拆檔案或調高逾時設定"
    if isinstance(exc, httpx.HTTPError):
        return "Network error / 網絡錯誤，請檢查下載來源"
    if isinstance(exc, zipfile.BadZipFile):
        return "Invalid ZIP or checksum / ZIP 損壞或校驗失敗"
    if isinstance(exc, OSError) and exc.errno == 28:
        return "Temporary disk full / 暫存空間不足，請分拆檔案"
    if isinstance(exc, ValueError) and str(exc).startswith(("Download exceeds", "ZIP ", "Image exceeds", "Insufficient temporary", "Product rows")):
        return str(exc)
    return "Cannot read file. Check format and encryption / 讀取失敗，請檢查格式及加密設定"

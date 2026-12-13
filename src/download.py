"""Stream sources into temporary storage. Only Apify record uploads get run credentials."""
import asyncio
import ipaddress
import socket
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
                and not any(c in parsed.path.split("/")[-1] for c in ("\\", "%", "?", "#"))
                and len(parsed.path.split("/")) == 6):
            return {"Authorization": f"Bearer {token}"}
    return {}


def public_client():
    # A pool keyed by numeric addresses must never reuse a socket across origins.
    # Direct transport also avoids client cookies, proxy settings and URL logging.
    return httpx.AsyncHTTPTransport(trust_env=False, limits=httpx.Limits(max_keepalive_connections=0))


class SourcePolicyError(ValueError):
    pass


async def resolve_public(url):
    host = url.raw_host.decode('ascii')
    port = url.port or (443 if url.scheme == 'https' else 80)
    if (url.scheme not in ('https', 'http') or not host or url.userinfo or '%' in host
            or (url.port is not None and url.port not in (80, 443))
            or len(str(url)) > 8192):
        raise SourcePolicyError()
    results = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(entry[4][0]) for entry in results]
    if not addresses:
        raise SourcePolicyError()
    for ip in addresses:
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or ip.is_link_local or ip.is_unspecified
                or ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo
                                        or ip not in ipaddress.ip_network('2000::/3'))):
            raise SourcePolicyError()
    return str(next((ip for ip in addresses if ip.version == 4), addresses[0]))


async def download(client, url, max_bytes=2048 * MIB, *, upload=False, workbook=False, timeout=30):
    """Pin each connection to a validated public IP while verifying the original TLS host."""
    headers = upload_headers(url, upload)
    target = httpx.URL(url)
    limit = min(max_bytes, 5 * MIB) if workbook else max_bytes
    f = tempfile.TemporaryFile(mode="w+b")
    try:
        for hop in range(6):
            address = await asyncio.wait_for(resolve_public(target), timeout)
            request = httpx.Request(
                'GET', target.copy_with(host=address),
                headers={'Host': target.netloc.decode('ascii'), 'Accept-Encoding': 'identity',
                         'User-Agent': 'PhotoQualityCullingAPI/1.6.1', **headers},
                extensions={'sni_hostname': target.raw_host.decode('ascii'),
                            'timeout': httpx.Timeout(timeout).as_dict()},
            )
            response = await client.handle_async_request(request)
            response.request = request
            try:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get('location')
                    if not location or hop == 5:
                        raise SourcePolicyError()
                    new = target.join(location)
                    if target.scheme == 'https' and new.scheme != 'https':
                        raise SourcePolicyError()
                    headers = {}
                    target = new
                    continue
                response.raise_for_status()
                if response.headers.get('content-encoding', 'identity').lower() != 'identity':
                    raise SourcePolicyError()
                size = int(response.headers.get("content-length", 0))
                if size > limit:
                    raise ValueError(f"Download exceeds {limit // MIB} MiB / 下載超出上限，請分拆檔案")
                if size and size + 32 * MIB > shutil.disk_usage(tempfile.gettempdir()).free:
                    raise ValueError("Insufficient temporary disk space / 暫存空間不足，請分拆檔案")
                async for block in response.aiter_bytes(chunk_size=256 * 1024):
                    if f.tell() == 0 and not workbook and not block.startswith(b"PK"):
                        limit = min(limit, 50 * MIB)
                    if f.tell() + len(block) > limit:
                        raise ValueError(f"Download exceeds {limit // MIB} MiB / 下載超出上限，請分拆檔案")
                    f.write(block)
                    if f.tell() % (64 * MIB) == 0:
                        await asyncio.to_thread(release_cache, f)
                break
            finally:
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
    if isinstance(exc, SourcePolicyError):
        return "Source blocked by download policy / 來源不符合下載安全要求"
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return f"HTTP {code}: access denied. For Apify uploads, select Private upload stores (read only) / 請選取對應的私人上載儲存區"
        return f"HTTP {code}: file download failed / 下載失敗，請檢查來源"
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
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

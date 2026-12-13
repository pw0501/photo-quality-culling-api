"""Shared bounds for image and workbook archives."""
import stat
import struct
import zipfile

MIB = 1024 * 1024


def open_archive(stream, *, max_entries=4096):
    # Bound metadata before ZipFile allocates its member index. Ordinary ZIP only.
    stream.seek(0, 2)
    end = stream.tell()
    stream.seek(max(0, end - 65557))
    tail = stream.read()
    offset = tail.rfind(b'PK\x05\x06')
    if offset < 0 or len(tail) - offset < 22:
        raise zipfile.BadZipFile()
    entries, directory = struct.unpack_from('<HI', tail, offset + 10)
    if entries > max_entries or directory > 4 * MIB or tail[max(0, offset-20):offset-16] == b'PK\x06\x07':
        raise ValueError('ZIP index too large or ZIP64 / ZIP 目錄過大或使用 ZIP64，請分拆')
    stream.seek(0)
    archive = zipfile.ZipFile(stream)
    try:
        infos = archive.infolist()
        if len(infos) != entries or len(infos) > max_entries:
            raise ValueError('ZIP directory count mismatch.')
        seen = set()
        for info in infos:
            name = info.orig_filename.replace('\\', '/')
            if (info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or stat.S_ISLNK(info.external_attr >> 16) or name.startswith('/')
                    or '..' in name.split('/') or ':' in name or len(name) > 1024
                    or name.lstrip().startswith(tuple('=+-@＝＋－＠'))
                    or any(ord(c) < 32 for c in name) or name in seen):
                raise ValueError('ZIP contains an unsafe, duplicate or unsupported entry.')
            seen.add(name)
        return archive
    except BaseException:
        archive.close()
        raise



"""Keep decoded rasters and temporary file cache bounded on Linux runners."""
import ctypes
import gc
import os
from pathlib import Path

MIB = 1024 * 1024


def resident_mib():
    try:
        return int(Path('/proc/self/statm').read_text().split()[1]) * os.sysconf('SC_PAGE_SIZE') // MIB
    except (OSError, ValueError, AttributeError, IndexError):
        return 0


def limit_mib():
    caps = [int(os.getenv('ACTOR_MEMORY_MBYTES') or 0)]
    for name in ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory/memory.limit_in_bytes'):
        try:
            caps.append(int(Path(name).read_text()) // MIB)
        except (OSError, ValueError):
            pass
    return min((c for c in caps if c > 0), default=0)


def trim():
    gc.collect()
    if os.name != 'posix':
        return
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError):
        pass


def guard_decode(pixels, progressive_pixels=0):
    # Include intermediate buffers and reserve space for NumPy analysis.
    cap = limit_mib()
    required = max(176, (pixels * 10 + progressive_pixels * 5) // MIB + 64)
    if cap and resident_mib() + required > cap:
        trim()
        if resident_mib() + required > cap:
            raise ValueError('Image exceeds safe decode budget / 請縮小圖片或增加記憶體')


def release_cache(f):
    try:
        f.flush()
        os.fdatasync(f.fileno())
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    except (AttributeError, OSError):
        pass


def discard_read_pages(stream, start):
    """Hint that complete pages already consumed from a temporary ZIP may be reclaimed."""
    end = stream.tell() // 4096 * 4096
    if end <= start:
        return start
    try:
        os.posix_fadvise(stream.fileno(), start, end - start, os.POSIX_FADV_DONTNEED)
    except (AttributeError, OSError):
        pass  # Windows, in-memory archives or filesystems without advisory eviction.
    return end

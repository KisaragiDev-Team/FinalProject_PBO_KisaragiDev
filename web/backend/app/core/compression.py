"""Zstandard decompression compatibility across Python versions.

Arch Linux production may run Python with the stdlib ``compression.zstd``
module.  Native Windows development uses Python 3.11/3.12, so the optional
``zstandard`` package provides the same streaming reader.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator

from .exceptions import ConfigurationError


@contextmanager
def open_zstd_reader(path: Path) -> Iterator[BinaryIO]:
    try:
        from compression import zstd as std_zstd  # type: ignore[import-not-found]
    except ImportError:
        std_zstd = None

    if std_zstd is not None:
        with std_zstd.ZstdFile(path, "rb") as handle:
            yield handle
        return

    try:
        import zstandard  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ConfigurationError(
            "dukungan zstd tidak tersedia: gunakan Python dengan compression.zstd "
            "atau pasang paket 'zstandard'"
        ) from exc

    with path.open("rb") as raw:
        decompressor = zstandard.ZstdDecompressor()
        with decompressor.stream_reader(raw) as reader:
            yield reader  # type: ignore[misc]

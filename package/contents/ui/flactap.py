# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Give each logical FLAC stream its own player and keep the elapsed audio time."""
import os
from typing import BinaryIO

from flacrate import _ogg_checksum_ok, _ogg_flac_format, frame_samples


class _LinkClock:
    def __init__(self, head: bytes, rate: int, max_block: int) -> None:
        self.rate = rate
        self.max_block = max_block
        self.serial = head[14:18]
        self.number = 0
        self.last = 0
        self.valid = True
        self.prefix: tuple[int, int] | None = None
        self.first: tuple[int, int] | None = None
        self.end: tuple[int, int] | None = None

    def observe(self, offset: int, size: int, head: bytes) -> None:
        # Only page headers are inspected on the ordinary streaming path.
        granule = int.from_bytes(head[6:14], "little", signed=True)
        number = int.from_bytes(head[18:22], "little")
        laces = head[27:27 + head[26]]
        packets = len(laces) - laces.count(255)
        if (head[14:18] != self.serial or number != (self.number + 1) % (1 << 32)
                or self.end is not None or granule < -1 or (granule == -1 and packets)):
            self.valid = False
        self.number = number
        if granule >= 0:
            if granule < self.last or (self.first and granule - self.last > packets * self.max_block):
                self.valid = False
            self.last = granule
        if not self.first:
            if granule == -1 and not head[5] & 1:
                self.prefix = (offset, size)
            elif granule > 0:
                self.first = (offset, size)
        if head[5] & 4:
            self.end = (offset, size)

    @staticmethod
    def _page(fd: int, where: tuple[int, int]) -> bytes:
        offset, size = where
        page = os.pread(fd, size, offset)
        return page if len(page) == size and _ogg_checksum_ok(page) else b""

    def samples(self, fd: int) -> int | None:
        if not self.valid or not self.first or not self.end or not self._page(fd, self.end):
            return None
        page = self._page(fd, self.first)
        if not page:
            return None
        # Broadcasters may start at an absolute timestamp. The granule dates
        # the last completed frame on this page; its first sample is earlier
        # by the durations of those frames. Read these headers just once.
        count = pending = 0
        data = 27 + page[26]
        try:
            if page[5] & 1:
                prefix = self._page(fd, self.prefix) if self.prefix else b""
                if not prefix:
                    return None
                pending = frame_samples(prefix[27 + prefix[26]:][:16])
                if not pending:
                    return None
            for lace in page[27:data]:
                if not pending and lace:
                    pending = frame_samples(page[data:data + min(lace, 16)])
                    if not pending:
                        return None
                if lace < 255:
                    count += pending
                    pending = 0
                data += lace
        except ValueError:
            return None
        origin = int.from_bytes(page[6:14], "little", signed=True) - count
        return self.last - origin if count and 0 <= origin <= self.last else None


class ChainReader:
    def __init__(self, ogg: bool) -> None:
        self.page: int | None = 0 if ogg else None
        self._clock: _LinkClock | None = None
        self._totals: dict[int, int] | None = {}
        self.elapsed_ms: int | None = None

    def _finish_clock(self, fd: int, clock: _LinkClock) -> None:
        if self._totals is None:
            return
        samples = clock.samples(fd)
        if samples is None:
            self._totals = None
            self.elapsed_ms = None
            return
        self._totals[clock.rate] = self._totals.get(clock.rate, 0) + samples
        self.elapsed_ms = round(sum(n * 1000 / hz for hz, n in self._totals.items()))

    def read(self, stream: BinaryIO) -> tuple[bytes, bool]:
        """Return available bytes and whether the next body must start here."""
        base = stream.tell()
        chunk = stream.read(65536)
        while self.page is not None and self.page < base + len(chunk):
            offset = self.page - base
            head = chunk[offset:offset + 282]  # fixed header + largest lacing table
            if len(head) < 282 and len(chunk) == 65536:
                head = os.pread(stream.fileno(), 282, self.page)
            if head[:5] != b"OggS\x00"[:len(head)]:
                self.page = None
                break
            header = 27 + head[26] if len(head) >= 27 else 27
            if len(head) < header:
                stream.seek(self.page)
                return chunk[:offset], False
            size = header + sum(head[27:header])
            boundary = self.page
            if head[5] == 2 and size == 79:
                if len(head) < 79:
                    stream.seek(boundary)
                    return chunk[:offset], False
                rate, max_block = _ogg_flac_format(head[:79])
                if rate and max_block:
                    previous = self._clock
                    self._clock = _LinkClock(head, rate, max_block)
                    self.page += size
                    if previous:
                        self._finish_clock(stream.fileno(), previous)
                        stream.seek(boundary)
                        return chunk[:offset], True
                    continue
            if self.page == 0 or head[5] & 2:
                # Other codecs keep the ordinary byte-for-byte tap.
                self.page = None
                break
            if self._clock and self._totals is not None:
                self._clock.observe(boundary, size, head)
            self.page += size
        return chunk, False

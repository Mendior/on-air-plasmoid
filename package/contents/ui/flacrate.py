# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Compressed audio bit rate of a local Ogg/FLAC relay."""

import os
import zlib

_BIT_REVERSE = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def _ogg_checksum(page: bytes) -> bytes:
    # Ogg uses the same CRC polynomial as zlib, with the bits fed MSB first
    # and an initial state of zero. The checksum's own four bytes count as zero.
    data = page[:22] + bytes(4) + page[26:]
    crc = zlib.crc32(data.translate(_BIT_REVERSE), 0xffffffff) ^ 0xffffffff
    return crc.to_bytes(4, "big").translate(_BIT_REVERSE)


def _ogg_checksum_ok(page: bytes) -> bool:
    return _ogg_checksum(page) == page[22:26]


def _ogg_flac_format(head: bytes) -> tuple[int, int]:
    # The first page of a mapped FLAC stream contains just STREAMINFO.
    if (len(head) != 79 or head[:6] != b"OggS\x00\x02"
            or head[6:14] != bytes(8) or head[18:22] != bytes(4)
            or head[26:35] != b"\x01\x33\x7fFLAC\x01\x00"
            or head[37:45] != b"fLaC\x00\x00\x00\x22" or not _ogg_checksum_ok(head)):
        return 0, 0
    return int.from_bytes(head[55:58], "big") >> 4, int.from_bytes(head[47:49], "big")


def frame_samples(head: bytes) -> int:
    """Number of PCM samples held by one FLAC audio frame."""
    # STREAMINFO and comments also occupy packets. RFC 9639 section 9.1.1
    # puts the block size in the audio frame, including a short final frame.
    if len(head) < 6 or head[:2] not in (b"\xff\xf8", b"\xff\xf9"):
        return 0
    code = head[2] >> 4
    if code == 1:
        return 192
    if 2 <= code <= 5:
        return 144 << code
    if code >= 8:
        return 1 << code
    if code not in (6, 7):
        raise ValueError("Invalid FLAC block size")
    first = head[4]
    digits = 1 if first < 128 else 8 - (first ^ 255).bit_length()
    size = code - 5
    field = head[4 + digits:4 + digits + size]
    if len(field) != size or (first >= 128 and not 2 <= digits <= 7):
        raise ValueError("Invalid FLAC frame number")
    return 1 + int.from_bytes(field, "big")


def _checked_page(blob: bytes, start: int) -> tuple[int, int] | None:
    """Find the first complete page with a valid Ogg CRC after an arbitrary seek."""
    pos = blob.find(b"OggS\x00", start)
    while 0 <= pos <= len(blob) - 27:
        data = pos + 27 + blob[pos + 26]
        end = data + sum(blob[pos + 27:data])
        if end <= len(blob) and _ogg_checksum_ok(blob[pos:end]):
            return pos, end
        pos = blob.find(b"OggS\x00", pos + 1)
    return None


_MAX_PAGE = 27 + 255 + 255 * 255
_FRAME_RATES = (0, 88200, 176400, 192000, 8000, 16000, 22050, 24000, 32000, 44100, 48000, 96000)


def _frame_rate_matches(blob: bytes, pos: int, size: int, rate: int) -> bool:
    # A remuxer may keep stale STREAMINFO while copying the new frames. The
    # page CRC covers these bytes. Code 0 inherits the stream rate.
    if size < 6 or blob[pos] != 255 or blob[pos + 1] & 0xfe != 0xf8:
        return False
    block, code = divmod(blob[pos + 2], 16)
    if code < 12:
        return code == 0 or _FRAME_RATES[code] == rate
    if code == 15:
        return False
    # Explicit Hz follow the UTF-8-coded frame/sample number and optional
    # block size. The final byte of the frame header is its CRC-8.
    first = blob[pos + 4]
    digits = 1 if first < 128 else 8 - (first ^ 255).bit_length()
    if first >= 128 and not 2 <= digits <= 7:
        return False
    offset = pos + 4 + digits + (1 if block == 6 else 2 if block == 7 else 0)
    end = offset + (1 if code == 12 else 2)
    if end >= pos + size:
        return False
    return int.from_bytes(blob[offset:end], "big") * {12: 1000, 13: 1, 14: 10}[code] == rate


def _chain_head(fd: int, high: int, serial: bytes) -> bytes:
    # In a chain the preceding streams end before this serial begins. Seek
    # by serial, then follow page boundaries through the final interval. Two
    # maximum-sized pages suffice to synchronize anywhere in a healthy file.
    low = 0
    while low <= high:
        near = high - low <= _MAX_PAGE
        mid = low if near else (low + high) // 2
        probe = os.pread(fd, 2 * _MAX_PAGE, mid)
        cursor = 0
        while (page := _checked_page(probe, cursor)) is not None:
            pos, end = page
            if mid + pos > high or (near and pos != cursor):
                return b""
            if probe[pos + 14:pos + 18] == serial:
                if probe[pos + 5] == 2:
                    return probe[pos:end]
                if near:
                    return b""
                high = mid
                break
            low = mid + end
            if not near:
                break
            cursor = end
        else:
            return b""
    return b""


def comment_packet(fd: int, start: int) -> bytes:
    """The comment block of the FLAC chain whose identification page is at
    start. Empty unless every page up to it is there and checks out, so a
    buffer that no longer holds that place names nothing."""
    head = os.pread(fd, 79, start)
    if not _ogg_flac_format(head)[0]:
        return b""
    # A cover makes this megabytes, added 255 bytes at a time: bytes would be
    # copied whole for every one of those.
    at, sequence, packet = start + len(head), 1, bytearray()
    while at - start < 4 * 1024 * 1024:  # a comment with a picture in it spans pages
        page = os.pread(fd, _MAX_PAGE, at)
        if (len(page) < 27 or page[:5] != b"OggS\x00" or page[14:18] != head[14:18]
                or int.from_bytes(page[18:22], "little") != sequence):
            break
        data = 27 + page[26]
        laces = page[27:data]
        end = data + sum(laces)
        if len(page) < end or not _ogg_checksum_ok(page[:end]):
            break
        for lace in laces:
            packet += page[data:data + lace]
            data += lace
            if lace < 255:
                # Metadata block type 4 is the comment. The block marked last,
                # or an audio frame, both with the top bit set, ends the search.
                if packet and packet[0] & 0x7f == 4:
                    return bytes(packet)
                if not packet or packet[0] & 0x80:
                    return b""
                packet.clear()
        at, sequence = at + end, sequence + 1
    return b""


def bitrate(fd: int, start: int, blob: bytes) -> int:
    """Measure encoded FLAC frames in the relay's already-read Ogg tail."""
    head = b""
    pos = 0
    if start:
        first = _checked_page(blob[:2 * _MAX_PAGE], 0)
        if first is None:
            return 0
        pos = first[0]
        serial = blob[pos + 14:pos + 18]
        head = os.pread(fd, 79, 0)
        if head[14:18] != serial:
            head = _chain_head(fd, start + pos, serial)
    rate, max_block = _ogg_flac_format(head)
    serial = head[14:18]
    sequence = None
    continued = False
    start_sample = last_sample = -1
    payload = start_bytes = last_bytes = 0
    while 0 <= pos < len(blob):
        remaining = len(blob) - pos
        if blob[pos:pos + 4] != b"OggS"[:min(remaining, 4)]:
            return 0
        # A following identification page invalidates the old chain's reading
        # immediately, even if the writer has not finished its new header yet.
        if blob[pos:pos + 6] == b"OggS\x00\x02":
            head = blob[pos:pos + 79]
            rate, max_block = _ogg_flac_format(head)
            serial = head[14:18]
            sequence = None
            start_sample = last_sample = -1
            payload = start_bytes = last_bytes = 0
        if remaining < 27:
            break
        flags = blob[pos + 5]
        number = int.from_bytes(blob[pos + 18:pos + 22], "little")
        if blob[pos + 4] != 0 or flags & ~7:
            return 0
        if (blob[pos + 14:pos + 18] != serial
                or (sequence is not None and (number != (sequence + 1) % (1 << 32)
                                              or bool(flags & 1) != continued))):
            # This may be the clipped end of a different chain. Only a
            # subsequent identification page can establish its format again.
            rate = 0
        data = pos + 27 + blob[pos + 26]
        laces = blob[pos + 27:data]
        size = sum(laces)
        end = data + size
        if end > len(blob):
            break  # the relay is still writing this page
        if rate == 0:
            pos = end
            continue
        if not _ogg_checksum_ok(blob[pos:end]):
            return 0
        sequence = number
        granule = int.from_bytes(blob[pos + 6:pos + 14], "little", signed=True)
        if granule != 0:
            packet_start = not flags & 1
            for lace in laces:
                if (packet_start and lace and (granule > 0 or blob[data:data + 2] in (b"\xff\xf8", b"\xff\xf9"))
                        and not _frame_rate_matches(blob, data, lace, rate)):
                    return 0
                packet_start = lace < 255
                data += lace
        completed = len(laces) - laces.count(255)
        continued = laces.endswith(b"\xff")
        payload += size
        pos = end
        if not completed:
            if granule != -1:
                return 0
            continue
        if granule < 0 or (last_sample >= 0 and not 0 <= granule - last_sample <= completed * max_block):
            return 0
        # A granule dates the last completed packet. The following laces,
        # including all 255-byte pieces of a partial frame, belong to the future.
        trailing = len(laces) - len(laces.rstrip(b"\xff"))
        last_bytes = payload - trailing * 255
        if start_sample == -1 or granule == 0:
            start_sample, start_bytes = granule, last_bytes
        last_sample = granule
    samples = last_sample - start_sample
    if not rate or samples < rate:
        return 0
    return round((last_bytes - start_bytes) * 8 * rate / (samples * 1000))

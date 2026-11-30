# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Replace one comment in a finished, single-stream Ogg Opus or Vorbis file."""

import base64
import struct
from pathlib import Path
from typing import BinaryIO

from flacbuffer import _pages
from flacrate import _ogg_checksum, _ogg_checksum_ok

_MAX_TAGS = 120 * 1024 * 1024  # RFC 7845 section 5.2 permits this reader bound.
_PICTURE = b"METADATA_BLOCK_PICTURE="


def _front_cover(packet: bytearray, start: int, end: int) -> bool:
    value = start + len(_PICTURE)
    if value > end or packet[start:value].upper() != _PICTURE:
        return False
    # The first big-endian word of the decoded FLAC picture block is its
    # type: 3 is the front; booklets, back covers and other pictures stay.
    head = base64.b64decode(packet[value : min(value + 8, end)], validate=True)
    if len(head) < 4:
        raise ValueError("short picture block")
    return head[:4] == b"\x00\x00\x00\x03"


def _comments(packet: bytearray, prefix: bytes, image: bytes) -> bytes:
    if not packet.startswith(prefix):
        raise ValueError("missing Ogg comment header")

    def size(offset: int) -> int:
        if offset + 4 > len(packet):
            raise ValueError("short comment header")
        return int.from_bytes(packet[offset : offset + 4], "little")

    count_at = len(prefix) + 4 + size(len(prefix))
    count = size(count_at)
    pos = count_at + 4
    fields = bytearray()
    retained = 0
    for _ in range(count):
        end = pos + 4 + size(pos)
        if end > len(packet):
            raise ValueError("short Ogg comment")
        if not _front_cover(packet, pos + 4, end):
            fields.extend(packet[pos:end])
            retained += 1
        pos = end
    if prefix == b"\x03vorbis" and (pos == len(packet) or not packet[pos] & 1):
        raise ValueError("missing Vorbis framing bit")
    if len(fields) + len(image) + len(packet) - pos + count_at + 8 > _MAX_TAGS:
        raise ValueError("cover does not fit the comment header")
    return bytes(
        packet[:count_at]
        + struct.pack("<I", retained + 1)
        + fields
        + struct.pack("<I", len(image))
        + image
        + packet[pos:]
    )


def _write_page(
    out: BinaryIO,
    header: bytes,
    flags: int,
    granule: bytes,
    seq: int,
    laces: bytes,
    data: bytes,
) -> None:
    page = (
        header[:5]
        + bytes([flags])
        + granule
        + header[14:18]
        + (seq & 0xFFFFFFFF).to_bytes(4, "little")
        + bytes(4)
        + bytes([len(laces)])
        + laces
        + data
    )
    out.write(page[:22] + _ogg_checksum(page) + page[26:])


def _write_tags(
    out: BinaryIO, header: bytes, seq: int, tags: bytes, tail_laces: bytes, tail: bytes
) -> int:
    # Keep the final laces of the source page together with the end of the
    # comment. Its granule still dates exactly the same completed packet.
    length = len(tags)
    laces = b"\xff" * (length // 255) + bytes([length % 255])
    room = 255 - len(tail_laces)
    offset = 0
    while len(laces) - offset > room:
        n = min(255, len(laces) - offset - room)
        end = offset + n
        _write_page(
            out,
            header,
            int(offset != 0),
            b"\xff" * 8,
            seq,
            laces[offset:end],
            tags[255 * offset : 255 * end],
        )
        seq += 1
        offset = end
    _write_page(
        out,
        header,
        (header[5] & 4) | int(offset != 0),
        header[6:14],
        seq,
        laces[offset:] + tail_laces,
        tags[255 * offset :] + tail,
    )
    return seq + 1


def save_cover(audio: Path, result: Path, jpeg: Path, width: int, height: int) -> None:
    """Stream all original packets and their timestamps into a sibling output."""
    if jpeg.stat().st_size > (_MAX_TAGS - 64) * 3 // 4:
        raise ValueError("cover is too large")
    image = jpeg.read_bytes()
    mime = b"image/jpeg"
    block = (
        struct.pack(">II", 3, len(mime))
        + mime
        + struct.pack(">IIIIII", 0, width, height, 24, 0, len(image))
        + image
    )
    picture = _PICTURE + base64.b64encode(block)
    with audio.open("rb") as source, result.open("wb") as out:
        serial = prefix = b""
        pending = bytearray()
        next_out = 0
        finished = continued = written = False
        for seq, (header, laces, payload) in enumerate(_pages(source)):
            flags = header[5]
            page = header + laces + payload
            if (
                not laces
                or finished
                or not _ogg_checksum_ok(page)
                or flags & ~7
                or int.from_bytes(header[18:22], "little") != seq & 0xFFFFFFFF
                or bool(flags & 1) != continued
            ):
                raise ValueError("invalid Ogg page sequence")
            continued = laces[-1] == 255
            finished = bool(flags & 4)
            if seq == 0:
                if (
                    flags != 2
                    or header[6:14] != bytes(8)
                    or continued
                    or len(laces) - laces.count(255) != 1
                ):
                    raise ValueError("invalid identification page")
                if (
                    len(payload) >= 19
                    and payload.startswith(b"OpusHead")
                    and 0 < payload[8] < 16
                ):
                    prefix = b"OpusTags"
                elif len(payload) == 30 and payload.startswith(
                    b"\x01vorbis" + bytes(4)
                ):
                    prefix = b"\x03vorbis"
                else:
                    raise ValueError("unknown Ogg codec")
                serial = header[14:18]
            elif header[14:18] != serial or flags & 2:
                raise ValueError("multiple Ogg streams")
            elif not written:
                stop = next(
                    (i + 1 for i, lace in enumerate(laces) if lace < 255), len(laces)
                )
                amount = sum(laces[:stop])
                if len(pending) + amount > _MAX_TAGS:
                    raise ValueError("oversized Ogg comment")
                pending.extend(payload[:amount])
                if laces[stop - 1] < 255:
                    tags = _comments(pending, prefix, picture)
                    next_out = _write_tags(
                        out, header, next_out, tags, laces[stop:], payload[amount:]
                    )
                    written = True
                continue
            if next_out == seq:
                out.write(page)
            else:
                _write_page(out, header, flags, header[6:14], next_out, laces, payload)
            next_out += 1
        if not finished or continued or not written:
            raise ValueError("incomplete Ogg stream")

# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Join a recorded FLAC chain into one stream that knows its length.

Usage: flacfinish.py [--cut-short] FILE

--cut-short is for a recording that was cut off, as a power cut leaves it:
the last frame, or page, stops in the middle and is left out.

An Ogg FLAC station starts a new stream at every track change and ffmpeg
copies them as they come: a five-minute recording was three streams, ffprobe
gave no length for it and some players stopped after the first. The frames
move into one stream without being encoded again. Only their headers change,
to count through the whole file. The original is replaced when the copy
decodes to the same audio, and stays as it was otherwise.
"""

import collections
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile

from flacrate import (
    _frame_rate_matches,
    _ogg_checksum,
    _ogg_checksum_ok,
    _ogg_flac_format,
    frame_samples,
)

# What the disk keeps free while the copy is made, as the time shift buffer does.
_SPARE = 500 * 1024 * 1024
_BITS = {1: 8, 2: 12, 4: 16, 5: 20, 6: 24, 7: 32}


class Refused(Exception):
    """The file stays as it is."""


def _table(bits, poly):
    top, mask = 1 << (bits - 1), (1 << bits) - 1
    table = []
    for byte in range(256):
        crc = byte << (bits - 8)
        for _ in range(8):
            crc = ((crc << 1) ^ poly if crc & top else crc << 1) & mask
        table.append(crc)
    return tuple(table)


_CRC8 = _table(8, 0x07)
_CRC16 = _table(16, 0x8005)


def _crc8(data):
    crc = 0
    for byte in data:
        crc = _CRC8[crc ^ byte]
    return crc


def _crc16(data):
    crc = 0
    for byte in data:
        crc = ((crc & 0xff) << 8) ^ _CRC16[(crc >> 8) ^ byte]
    return crc


def _times(a, b):
    """The product of two CRC-16 remainders."""
    product = 0
    while b:
        if b & 1:
            product ^= a
        a = (a << 1) ^ (0x18005 if a & 0x8000 else 0)
        b >>= 1
    return product


def _shifted(crc, length):
    """The CRC-16 after length more bytes of zeroes, without walking them."""
    factor = 0x100
    while length:
        if length & 1:
            crc = _times(crc, factor)
        factor = _times(factor, factor)
        length >>= 1
    return crc


def _number_length(first):
    """How many bytes the coded frame or sample number takes, from its first."""
    if first < 0x80:
        return 1
    length = 8 - (first ^ 0xff).bit_length()
    if not 2 <= length <= 7:
        raise Refused("bad frame number")
    return length


def _number(frame):
    length = _number_length(frame[4])
    if length == 1:
        return frame[4]
    value = frame[4] & (0x7f >> length)
    for byte in frame[5:4 + length]:
        if byte & 0xc0 != 0x80:
            raise Refused("bad frame number")
        value = value << 6 | byte & 0x3f
    return value


def _coded(value):
    """The number as a frame header spells it (RFC 9639, section 9.1.5)."""
    if value < 0x80:
        return bytes([value])
    length = 2
    while value >> (5 * length + 1):
        length += 1
    lead = (0xff << (8 - length)) & 0xff | value >> (6 * (length - 1))
    return bytes([lead] + [0x80 | (value >> (6 * i)) & 0x3f for i in reversed(range(length - 1))])


def _header_end(frame):
    """Where the header's CRC-8 ends."""
    block, rate = frame[2] >> 4, frame[2] & 15
    return 5 + _number_length(frame[4]) + {6: 1, 7: 2}.get(block, 0) + {12: 1, 13: 2, 14: 2}.get(rate, 0)


def renumbered(frame, sample):
    """The same frame, numbered by the place of its first sample. The audio is
    not touched; the closing CRC-16 is corrected by what the header changed."""
    end = _header_end(frame)
    old = frame[:end]
    head = bytearray(b"\xff\xf9" + frame[2:4] + _coded(sample) + frame[4 + _number_length(frame[4]):end - 1])
    head.append(_crc8(head))
    body = frame[end:-2]
    crc = int.from_bytes(frame[-2:], "big") ^ _shifted(_crc16(old) ^ _crc16(head), len(body))
    return bytes(head) + body + crc.to_bytes(2, "big")


def _only_zeros(head, source):
    """Whether nothing but zeros is left, as a power cut can leave an end."""
    while head:
        if head.count(0) != len(head):
            return False
        head = source.read(1 << 20)
    return True


def _ogg_pages(path, cut_short=False):
    """Every page of the file. One that is cut short or damaged ends the job,
    unless cut_short lets the file stop inside its last page."""
    with open(path, "rb") as source:
        while head := source.read(27):
            if len(head) < 27 or head[:5] != b"OggS\x00" or head[5] > 7:
                torn = len(head) < 27 and b"OggS\x00".startswith(head[:5])
                if cut_short and (torn or _only_zeros(head, source)):
                    return
                raise Refused("not an Ogg page")
            laces = source.read(head[26])
            body = source.read(sum(laces))
            page = head + laces + body
            if len(laces) != head[26] or len(body) != sum(laces) or not _ogg_checksum_ok(page):
                if cut_short and (len(page) < 27 + head[26] + sum(laces)
                                  or (page.endswith(bytes(16)) and _only_zeros(source.read(27), source))):
                    return
                raise Refused("damaged Ogg page")
            yield page, laces, body


def _ogg_frames(path, heads, infos, tail=None):
    """The audio frames of every chained stream in order. heads receives the
    first stream's header pages, infos every stream's STREAMINFO. A list for
    tail lets the file stop short, and is told whether it did."""
    serial = None
    sequence = 0
    headers = ended = False
    pieces = []
    for page, laces, body in _ogg_pages(path, tail is not None):
        flags = page[5]
        if flags & 2:
            if pieces or headers or flags != 2 or not _ogg_flac_format(page)[0]:
                raise Refused("not a chain of FLAC streams")
            serial, sequence, headers, ended = page[14:18], 0, True, False
            infos.append(page[45:79])
            if len(infos) == 1:
                heads.append(page)
            continue
        number = int.from_bytes(page[18:22], "little")
        if ended or page[14:18] != serial or number != sequence + 1 or bool(flags & 1) != bool(pieces):
            raise Refused("pages missing or mixed")
        sequence, ended = number, bool(flags & 4)
        if headers and len(infos) == 1:
            heads.append(page)
        offset = 0
        for index, lace in enumerate(laces):
            pieces.append(body[offset:offset + lace])
            offset += lace
            if lace == 255:
                continue
            packet = b"".join(pieces)
            pieces = []
            if not headers:
                yield packet
            elif packet and packet[0] & 0x80:  # the last metadata block
                headers = False
                if index != len(laces) - 1:
                    raise Refused("audio shares a header page")
    if tail is not None:
        tail[:] = [not ended or bool(pieces) or headers]
    elif pieces or headers:
        raise Refused("the file ends in the middle of a stream")


def _metadata(path):
    """The metadata blocks of a native FLAC file and where its frames begin."""
    blocks = []
    with open(path, "rb") as source:
        if source.read(4) != b"fLaC":
            raise Refused("not a FLAC file")
        while not blocks or not blocks[-1][0] & 0x80:
            head = source.read(4)
            length = int.from_bytes(head[1:], "big")
            body = source.read(length)
            if len(head) < 4 or len(body) < length:
                raise Refused("cut short in the metadata")
            blocks.append((head[0], body))
        start = source.tell()
    if blocks[0][0] & 0x7f or len(blocks[0][1]) != 34:
        raise Refused("no STREAMINFO")
    return blocks, start


def _native_spans(path, start):
    """Where each frame lies, as ffprobe splits them. They have to cover the
    file from the metadata to its end."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "packet=pos,size", "-of", "compact=p=0", path],
                         capture_output=True, text=True, check=True).stdout
    spans = []
    for line in out.splitlines():
        fields = dict(part.split("=", 1) for part in line.split("|") if "=" in part)
        pos, size = int(fields["pos"]), int(fields["size"])
        if pos != start:
            raise Refused("frames do not follow one another")
        spans.append((pos, size))
        start += size
    if start != os.path.getsize(path):
        raise Refused("bytes left after the last frame")
    return spans


def _frame_end(data):
    """Where the last whole frame in data ends, 0 when none does. Its closing
    CRC leaves no remainder, and the start of the next frame may follow it."""
    crc = end = 0
    for position, byte in enumerate(data, 1):
        crc = ((crc & 0xff) << 8) ^ _CRC16[(crc >> 8) ^ byte]
        if not crc and data[position:position + 2] in (b"", b"\xff", b"\xff\xf8", b"\xff\xf9"):
            end = position
    return end


def _native_frames(path, spans):
    with open(path, "rb") as source:
        for pos, size in spans:
            source.seek(pos)
            yield source.read(size)


def _fields(info):
    """Rate, channels, bits and total samples of a STREAMINFO block."""
    packed = int.from_bytes(info[10:18], "big")
    return packed >> 44, (packed >> 41 & 7) + 1, (packed >> 36 & 31) + 1, packed & (1 << 36) - 1


Survey = collections.namedtuple("Survey", "total smallest largest numbered")


def _survey(frames, info):
    """Count the samples and see whether the headers already number them
    through the whole file. smallest leaves out the last frame, as
    STREAMINFO does."""
    rate, channels, bits, _ = _fields(info)
    total = count = largest = 0
    smallest = first = previous = strategy = None
    numbered = True
    for frame in frames:
        samples = frame_samples(frame)
        end = _header_end(frame) if samples else 0
        if not samples or len(frame) < end + 2 or _crc8(frame[:end - 1]) != frame[end - 1]:
            raise Refused("not a FLAC frame")
        assignment, size = frame[3] >> 4, frame[3] >> 1 & 7
        if (not _frame_rate_matches(frame, 0, len(frame), rate) or assignment > 10
                or (assignment + 1 if assignment < 8 else 2) != channels
                or (size and _BITS.get(size) != bits)):
            raise Refused("the format changes")
        if previous is not None:
            smallest = previous if smallest is None else min(smallest, previous)
        if strategy is None:
            strategy, first = frame[1], samples
        # A fixed-size stream counts frames, which only works while none but
        # the last is shorter than the rest.
        expected = total if strategy == 0xf9 else count
        if frame[1] != strategy or _number(frame) != expected or (strategy == 0xf8 and previous not in (None, first)):
            numbered = False
        previous = samples
        total += samples
        count += 1
        largest = max(largest, samples)
    if not count or total >= 1 << 36:
        raise Refused("no audio to count")
    return Survey(total, smallest, largest, numbered)


def _streaminfo(info, survey, renumber):
    new = bytearray(info)
    if renumber:
        if survey.smallest is not None:
            new[0:2] = max(16, survey.smallest).to_bytes(2, "big")
        new[2:4] = max(16, survey.largest).to_bytes(2, "big")
        new[4:10] = bytes(6)  # frame sizes: unknown
        new[18:34] = bytes(16)  # the checksum covered the first stream only
    packed = int.from_bytes(new[10:18], "big") >> 36 << 36 | survey.total
    new[10:18] = packed.to_bytes(8, "big")
    return bytes(new)


class _Pager:
    """Lay packets into the pages of one stream."""

    def __init__(self, out, serial, sequence):
        self.out, self.serial, self.sequence = out, serial, sequence
        self.laces, self.data = bytearray(), bytearray()
        self.granule, self.continued = -1, 0

    def add(self, packet, granule):
        if len(self.data) >= 4096:
            self._page()
        for start in range(0, len(packet) + 1, 255):
            if len(self.laces) == 255:
                self._page(carry=bool(start))
            piece = packet[start:start + 255]
            self.laces.append(len(piece))
            self.data += piece
        self.granule = granule

    def _page(self, carry=False, last=False):
        page = bytearray(b"OggS\x00")
        page.append(self.continued | (4 if last else 0))
        page += self.granule.to_bytes(8, "little", signed=True) + self.serial
        page += self.sequence.to_bytes(4, "little") + bytes(4)
        page.append(len(self.laces))
        page += self.laces + self.data
        page[22:26] = _ogg_checksum(bytes(page))
        self.out.write(page)
        self.sequence += 1
        self.laces.clear()
        self.data.clear()
        self.granule, self.continued = -1, int(carry)

    def close(self):
        self._page(last=True)


def _write_ogg(out, heads, info, frames, renumber):
    first = bytearray(heads[0])
    first[45:79] = info
    first[22:26] = _ogg_checksum(bytes(first))
    out.write(first)
    for page in heads[1:]:
        out.write(page)
    pager = _Pager(out, bytes(first[14:18]), len(heads))
    end = 0
    for frame in frames:
        moved = renumbered(frame, end) if renumber else frame
        end += frame_samples(frame)
        pager.add(moved, end)
    pager.close()


def _write_native(out, blocks, info, frames, renumber):
    out.write(b"fLaC")
    for index, (kind, body) in enumerate(blocks):
        if index == 0:
            body = info
        elif renumber and kind & 0x7f == 3:
            # A seek table points at byte offsets, which longer numbers move.
            kind, body = kind & 0x80 | 1, bytes(len(body))
        out.write(bytes([kind]) + len(body).to_bytes(3, "big") + body)
    end = 0
    for frame in frames:
        out.write(renumbered(frame, end) if renumber else frame)
        end += frame_samples(frame)


def _decoded(path):
    """Digest and length of the audio a player gets from the file."""
    with subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:a:0",
                           "-c:a", "pcm_s32le", "-f", "s32le", "-"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        pipe = process.stdout
        if pipe is None:
            raise Refused("no audio to read")
        digest, size = hashlib.sha256(), 0
        while chunk := pipe.read(1 << 20):
            digest.update(chunk)
            size += len(chunk)
    if process.returncode:
        raise Refused("does not decode")
    return digest.digest(), size


def finish(path, cut_short=False):
    """True when the file was replaced, False when it needed nothing."""
    path = os.path.abspath(path)
    before = os.stat(path)
    with open(path, "rb") as source:
        magic = source.read(79)
    heads, infos, blocks = [], [], []
    cut = False
    if magic[:4] == b"OggS" and _ogg_flac_format(magic)[0]:
        native = False
        tail = [] if cut_short else None

        def frames():
            heads.clear()
            infos.clear()
            return _ogg_frames(path, heads, infos, tail)

        survey = _survey(frames(), magic[45:79])
        if len({_fields(info)[:3] for info in infos}) != 1:
            raise Refused("the format changes")
        info = infos[0]
        renumber = not survey.numbered
        cut = bool(tail and tail[0])
        if len(infos) == 1 and not renumber and not cut:
            return False
    elif magic[:4] == b"fLaC":
        native = True
        blocks, start = _metadata(path)
        spans = _native_spans(path, start)
        if cut_short and spans:
            pos, size = spans[-1]
            with open(path, "rb") as source:
                source.seek(pos)
                end = _frame_end(source.read(size))
            if end != size:
                spans[-1:] = [(pos, end)] if end else []
                cut = True
        info = blocks[0][1]

        def frames():
            return _native_frames(path, spans)

        survey = _survey(frames(), info)
        renumber = not survey.numbered
        if not renumber and not cut and _fields(info)[3] == survey.total:
            return False
    else:
        return False

    folder = os.path.dirname(path)
    if shutil.disk_usage(folder).free < before.st_size + _SPARE:
        raise Refused("not enough free disk space")
    handle, copy = tempfile.mkstemp(prefix=".onair-flac-", suffix=".part", dir=folder)
    try:
        with os.fdopen(handle, "wb") as out:
            new_info = _streaminfo(info, survey, renumber or len(infos) > 1 or cut)
            if native:
                _write_native(out, blocks, new_info, frames(), renumber)
            else:
                _write_ogg(out, heads[:], new_info, frames(), renumber)
            out.flush()
            os.fsync(out.fileno())
        audio = _decoded(path)
        if audio[1] != survey.total * _fields(info)[1] * 4 or _decoded(copy) != audio:
            raise Refused("the copy does not decode to the same audio")
        now = os.stat(path)
        if (now.st_ino, now.st_size, now.st_mtime_ns) != (before.st_ino, before.st_size, before.st_mtime_ns):
            raise Refused("the file was changed meanwhile")
        os.chmod(copy, before.st_mode & 0o7777)
        os.utime(copy, ns=(before.st_atime_ns, before.st_mtime_ns))
        os.replace(copy, path)
    finally:
        if os.path.exists(copy):
            os.unlink(copy)
    return True


def main(argv):
    def stop(signum, frame):
        raise SystemExit(1)

    for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(number, stop)
    try:
        finish(argv[-1], cut_short=argv[1] == "--cut-short")
    except (Refused, OSError, subprocess.SubprocessError, KeyError, ValueError) as reason:
        print(f"flacfinish: left {argv[-1]} as it was: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

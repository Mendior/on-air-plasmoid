# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Keep each broadcast Ogg/FLAC chain's identification page and audio together."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import BinaryIO
from urllib.parse import urljoin, urlsplit

from flacrate import _ogg_checksum, _ogg_checksum_ok, _ogg_flac_format, frame_samples

# A station can answer its saved address with a redirect to another port of
# the same server every time. Radio Club 80's FLAC door is HTTPS on 8052 and
# sends every listener on to plain HTTP on 8050: from here, 216 ms away, the
# first audio byte came after 1.09 s through the door and after 0.44 s when
# the second address was asked directly (three round trips saved). Such a
# target is noted and tried first on the next start. Anything else about a
# redirect (another host, another path, a query that may hold a session) is
# followed as before and never noted.
SHORTCUT_DAYS = 30
SHORTCUT_NOTES = 64
# A noted port that has gone dark must not cost more than this before the
# saved address is asked again.
SHORTCUT_WAIT = 4.0
# The exit code of a direct try that sent nothing in that time (timeout's own).
SILENT = 124


def plain_twin(saved: str, target: str) -> bool:
    """Whether target is the saved station on another port or scheme of the same host."""
    try:
        a, b = urlsplit(saved), urlsplit(target)
        doors = (a.scheme, a.port), (b.scheme, b.port)
    except ValueError:
        return False
    if a.scheme not in ("http", "https") or b.scheme not in ("http", "https"):
        return False
    if any((u.username, u.password, u.query, u.fragment) != (None, None, "", "") for u in (a, b)):
        return False
    return bool(a.hostname) and a.hostname == b.hostname and a.path == b.path and doors[0] != doors[1]


def _shortcut_file() -> str:
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(cache, "onair", "stream-shortcuts.json")


def _stored() -> dict[str, list]:
    try:
        with open(_shortcut_file(), encoding="utf-8") as source:
            notes = json.load(source)
    except (OSError, ValueError):
        return {}
    if not isinstance(notes, dict):
        return {}
    return {saved: note for saved, note in notes.items()
            if isinstance(note, list) and len(note) == 2 and isinstance(note[0], str)
            and isinstance(note[1], int) and not isinstance(note[1], bool)}


def _notes() -> dict[str, list]:
    """The notes of the last thirty days: saved address -> [direct address or "", when]."""
    now = time.time()
    return {saved: note for saved, note in _stored().items() if 0 <= now - note[1] < SHORTCUT_DAYS * 86400}


def _shortcut(saved: str) -> str:
    target = _notes().get(saved, [""])[0]
    return target if plain_twin(saved, target) else ""


def _remember(saved: str, target: str | None) -> None:
    """Note the direct address of a station, forget it with None, or with "" stop looking for one."""
    notes = _notes()
    if target is None:
        if notes.pop(saved, None) is None:
            return
    else:
        notes[saved] = [target, int(time.time())]
        for oldest in sorted(notes, key=lambda key: notes[key][1])[:-SHORTCUT_NOTES]:
            del notes[oldest]
    path = _shortcut_file()
    staging = f"{path}.{os.getpid()}"
    # A note that cannot be written only costs the redirect again next time.
    with suppress(OSError):
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with os.fdopen(os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
            json.dump(notes, out)
        os.replace(staging, path)


def _saved_address(curl: list[str]) -> str:
    """The one address in the writer's curl config, or "" when it holds anything else."""
    try:
        with open(curl[curl.index("-K") + 1], encoding="utf-8") as config:
            text = config.read(8192)
    except (ValueError, IndexError, OSError):
        return ""
    found = re.fullmatch(r'url = "((?:[^"\\]|\\.)*)"\s*', text)
    return re.sub(r"\\(.)", r"\1", found[1]) if found else ""


def _direct_command(curl: list[str]) -> list[str]:
    """The same curl reading its address from standard input, with one bounded try."""
    at = curl.index("-K")
    # Other users can read a command line. The address stays out of it, as in the config file.
    return [*curl[:at + 1], "-", *curl[at + 2:], "--connect-timeout", "3", "--retry", "0"]


def _pages(stream: BinaryIO) -> Iterator[tuple[bytes, bytes, bytes]]:
    while header := stream.read(27):
        if len(header) != 27 or header[:5] != b"OggS\x00":
            raise ValueError("Incomplete Ogg page header")
        laces = stream.read(header[26])
        payload = stream.read(sum(laces))
        if len(laces) != header[26] or len(payload) != sum(laces):
            raise ValueError("Incomplete Ogg page")
        yield header, laces, payload


def _capture_pages(source: BinaryIO, window: int, continuous: bool, rate: int) -> Iterator[tuple[bytes, bool]]:
    elapsed = 0.0
    samples = 0
    next_number = 1
    sequence_offset = clock_offset = 0
    packet_head = b""
    for header, laces, data in _pages(source):
        page = header + laces + data
        if not _ogg_checksum_ok(page):
            raise ValueError("Invalid Ogg checksum")
        if header[5] & 2:
            elapsed += samples / rate
            rate, _ = _ogg_flac_format(page)
            if not rate:
                raise ValueError("Expected a FLAC identification page")
            samples = 0
            packet_head = b""
            next_number = sequence_offset = clock_offset = 0
        number = int.from_bytes(header[18:22], "little")
        flags = header[5]
        granule = int.from_bytes(header[6:14], "little", signed=True)
        if not samples and number != ((next_number + sequence_offset) & 0xffffffff):
            # Icecast can send the original headers and then jump directly
            # into a song. Discard any tail of a packet we never received.
            sequence_offset = number - next_number
            if flags & 1:
                first = next((i + 1 for i, size in enumerate(laces) if size < 255), len(laces))
                if first == len(laces):
                    continue
                data = data[sum(laces[:first]):]
                laces = laces[first:]
                packet_head = b""
                flags &= ~1
        first_audio = not samples
        limit = round((window - elapsed) * rate)
        offset = cut = cut_samples = 0
        for index, lace in enumerate(laces):
            needed = 16 - len(packet_head)
            if needed:
                packet_head += data[offset:offset + min(needed, lace)]
            offset += lace
            if lace < 255:
                samples += frame_samples(packet_head)
                packet_head = b""
                if not cut and samples >= limit:
                    cut = index + 1
                    cut_samples = samples
        if first_audio and samples and sequence_offset:
            clock_offset = max(0, granule - samples)
        stamp = granule
        if granule >= 0:
            stamp = samples if continuous else granule - clock_offset
        next_number = (number - sequence_offset + 1) & 0xffffffff
        if cut or stamp != granule or sequence_offset:
            updated = bytearray(header)
            if cut:
                stamp -= samples - cut_samples
                laces = laces[:cut]
                data = data[:sum(laces)]
                flags |= 4  # end of the last complete audio packet
            updated[5] = flags
            updated[26] = len(laces)
            updated[18:22] = ((number - sequence_offset) & 0xffffffff).to_bytes(4, "little")
            updated[6:14] = stamp.to_bytes(8, "little", signed=True)
            page = bytes(updated) + laces + data
            page = page[:22] + _ogg_checksum(page) + page[26:]
        yield page, samples > 0
        if cut:
            break


def _remux(reader: socket.socket, head: bytes, options: list[str]) -> int:
    with subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
                           "-i", "pipe:0", *options], stdin=subprocess.PIPE) as muxer:
        if muxer.stdin is None:
            raise OSError("Cannot open FFmpeg input")
        with muxer.stdin as sink:
            sink.write(head)
            sink.flush()
            with subprocess.Popen(["cat"], stdin=reader.fileno(), stdout=sink) as tail:
                sink.close()
                try:
                    return muxer.wait()
                finally:
                    tail.terminate()


def _append_page(target: BinaryIO, page: bytes) -> None:
    written = target.write(page)
    if written != len(page):
        # A full disk can accept only the first bytes of a page.
        target.truncate(target.tell() - written)
        raise OSError("Incomplete write to the FLAC buffer")


def _note_song(output: str, start: int) -> None:
    """Where the newest song's chain starts in the buffer, for the title reader."""
    note = output + ".head"
    try:
        with open(note + ".tmp", "w", encoding="ascii") as out:
            out.write(str(start))
        os.replace(note + ".tmp", note)
    except OSError:
        # A place left from the previous song would name that song.
        with suppress(OSError):
            os.unlink(note)


def _shortcut_head(reader: socket.socket) -> bytes:
    """Read the whole identification page within one connection deadline."""
    deadline = time.monotonic() + SHORTCUT_WAIT
    head = b""
    while len(head) < 79:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        reader.settimeout(remaining)
        part = reader.recv(79 - len(head))
        if not part:
            break
        head += part
    return head


def _capture(window: str, output: str, filters: list[str], command: list[str], direct: str = "") -> tuple[int, bool]:
    reader, writer = socket.socketpair()
    with reader, writer, subprocess.Popen(command, stdout=writer.fileno(),
                                          stdin=subprocess.PIPE if direct else None) as curl:
        writer.close()
        try:
            if direct and curl.stdin:
                with curl.stdin as config:
                    config.write(('url = "%s"\n' % direct.replace("\\", "\\\\").replace('"', '\\"')).encode())
            try:
                head = (
                    _shortcut_head(reader)
                    if direct
                    else reader.recv(79, socket.MSG_WAITALL)
                )
            except TimeoutError:
                return SILENT, True
            reader.settimeout(None)
            if not head:
                return curl.wait() or 1, True
            rate, _ = _ogg_flac_format(head)
            if not rate and direct:
                # Whatever answers there now is not the station that was noted.
                return 1, True
            lossy = head[28:36] == b"OpusHead" or head[28:35] == b"\x01vorbis"
            # The shell's check before the start allowed for a compressed stream, and
            # says here when FLAC does not fit (TimeshiftLogic.buildBufferCommands).
            if not lossy and os.environ.get("ONAIR_NO_FLAC_ROOM"):
                with suppress(OSError):
                    os.write(sys.stdout.fileno(), b"__TS_NOSPACE__\n")
                return 1, False
            # FFmpeg holds each page back until the next one is done. Its one-second
            # pages put a station's first audio two seconds behind the broadcast,
            # and 100 ms pages still left a live station 0.1 s short after a stall.
            short = ["-page_duration", "20000"] if lossy else []
            if not rate:
                return _remux(reader, head, [*filters, "-c", "copy", *short, "-flush_packets", "1",
                                            "-t", window, "-y", output]), False
            with reader.makefile("rb") as source, open(output, "wb", buffering=0) as target:
                _append_page(target, head)
                _note_song(output, 0)
                heard = False
                announced_chains = False
                try:
                    for page, has_audio in _capture_pages(source, int(window), bool(filters), rate):
                        _append_page(target, page)
                        if page[5] & 2:
                            _note_song(output, target.tell() - len(page))
                        heard |= has_audio
                        if not announced_chains and page[5] & 2:
                            # A paused player may never have reached this chain on its socket.
                            announced_chains = True
                            with suppress(OSError):
                                os.write(sys.stdout.fileno(), b"__TS_FLAC_CHAINS__\n")
                finally:
                    if not heard:
                        # A zero-length exit tells the widget to try its direct input.
                        target.truncate(0)
            return 0, False
        finally:
            # A full capture may leave the station silent with its socket open.
            curl.terminate()


def _listener_limit(headers: BinaryIO, moved: Callable[[str], None] | None = None) -> bool:
    # Read each header block's status line, and where a first redirect leads.
    # Discard long fields in pieces so an arbitrarily long broadcast or a
    # redirect cannot fill a header log.
    start_of_block = start_of_line = True
    full = False
    block = 0
    target = ""
    while piece := headers.readline(256):
        if start_of_line:
            if start_of_block and piece.startswith(b"HTTP/"):
                block += 1
                parts = piece.lower().split(None, 2)
                full = (piece.endswith(b"\n") and len(parts) == 3 and parts[1] == b"403"
                        and parts[2].strip() == b"too many clients connected")
                status = parts[1] if len(parts) > 1 else b""
                # One redirect answered by 200 is a door. A longer chain is not noted.
                if block == 2 and moved and target and status == b"200":
                    moved(target)
                if block == 2 or status not in (b"301", b"302", b"303", b"307", b"308"):
                    moved = None
            elif block == 1 and moved and piece[:9].lower() == b"location:" and piece.endswith(b"\n"):
                target = piece[9:].strip().decode("ascii", "replace")
            start_of_block = piece in (b"\r\n", b"\n")
        start_of_line = piece.endswith(b"\n")
    return full


def _attempt(window: str, output: str, filters: list[str], curl: list[str], direct: str,
             moved: Callable[[str], None] | None) -> tuple[int, bool, bool]:
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, "rb") as headers, os.fdopen(write_fd, "wb") as sink, ThreadPoolExecutor(1) as pool:
        busy = pool.submit(_listener_limit, headers, moved)
        # Curl's body and response headers stay on separate pipes.
        # The parent FD path also works when a wrapper starts curl.
        command = [*curl, "--no-buffer", "--dump-header", f"/proc/{os.getpid()}/fd/{sink.fileno()}"]
        try:
            rc, empty = _capture(window, output, filters, command, direct)
        finally:
            sink.close()
        return rc, empty, busy.result()


def _write(args: list[str]) -> int:
    window, output, *options = args
    split = options.index("curl")
    filters, curl = options[:split], options[split:]
    saved = _saved_address(curl)
    direct = _shortcut(saved) if saved else ""
    if direct:
        rc, empty, full = _attempt(window, output, filters, _direct_command(curl), direct, None)
        if not empty:
            return rc
        if not (rc == 22 and full):
            # A full station is still the right station. A port that refuses
            # or answers with an error has moved, and the next redirect says
            # where to. One that stays silent may only be slow, and learning
            # it again would cost the same wait at every other start.
            _remember(saved, None if rc in (7, 22) else "")

    def moved(location: str) -> None:
        target = urljoin(saved, location)
        if plain_twin(saved, target) and _notes().get(saved, [None])[0] != "":
            _remember(saved, target)

    for delay in (0, 1, 3):
        if delay:
            time.sleep(delay)
        rc, empty, full = _attempt(window, output, filters, curl, "", moved if saved else None)
        if not (empty and rc == 22 and full):
            if empty:
                # Not a byte, or a refusal: nothing the widget should hold against the stream.
                with suppress(OSError):
                    os.write(sys.stdout.fileno(), b"__TS_NO_ANSWER__\n")
            return rc
    with suppress(OSError):
        os.write(sys.stdout.fileno(), b"__TS_STATION_BUSY__\n")
    return 22


if __name__ == "__main__":
    try:
        sys.exit(_write(sys.argv[1:]))
    except (OSError, ValueError) as error:
        sys.exit(str(error))

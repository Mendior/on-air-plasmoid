# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Save the next matching broadcast between two in-stream MP3 title changes."""

import contextlib
import ctypes
import errno
import fcntl
import http.client
import io
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import ssl
import struct
import sys
import tempfile
import time
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urljoin, urlsplit

from directorysources import _public_url
from streamkind import _mp3_frame

MAX_BYTES = 64 * 1024 * 1024
AGENT = "OnAir (KDE Plasma radio)"
TITLE = re.compile(rb"(?:^|;)\s*StreamTitle=", re.I)


def _key(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold())
    text = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", text))


def _title(metadata: bytes) -> str | None:
    fields = metadata.rstrip(b"\0")
    match = TITLE.search(fields)
    if not match:
        return None
    value = fields[match.end():]
    if value.startswith(b"'"):
        raw, terminator, _ = value[1:].partition(b"';")
        if not terminator:
            raw = raw.removesuffix(b"'")
    else:
        raw = value.partition(b";")[0]
    try:
        return raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace").strip()


def _matches(name: str, query: str, artist: str, title: str) -> bool:
    parts = re.split(r"\s+[-–—]\s+", name, maxsplit=1)
    if len(parts) != 2 or not all(parts):
        return False
    performer, track = map(_key, parts)
    if artist and title:
        if _key(query) == _key(artist):
            return performer == _key(artist)
        return (performer, track) == (_key(artist), _key(title))
    return _key(query) in (performer, track)


def _frames(file: BinaryIO) -> tuple[int, int] | None:
    """Discard partial edge frames and reject a broken MPEG audio sequence."""
    size = file.tell()
    file.seek(0)
    head = file.read(8192)
    for at in range(len(head)):
        first = _mp3_frame(head, at)
        if not first:
            continue
        second = _mp3_frame(head, at + first[0])
        if second and first[1] == second[1] and _mp3_frame(head, at + first[0] + second[0]):
            break
    else:
        return None
    start = at
    shape = first[1]
    file.seek(at)
    while at + 4 <= size:
        header = _mp3_frame(file.read(4), 0)
        if not header or header[1] != shape:
            return None
        if at + header[0] > size:
            break
        file.seek(header[0] - 4, os.SEEK_CUR)
        at += header[0]
    return start, at


def _publish(file: BinaryIO, folder: Path, title: str) -> dict:
    span = _frames(file)
    if not span:
        return {"result": "unsupported"}
    start, end = span
    file.truncate(end)
    file.seek(start)
    folder.mkdir(parents=True, exist_ok=True)
    clean = "".join(c if c.isprintable() and c not in '/\\:*?"<>|' else " " for c in title)
    # Leave space for the extension and duplicate suffix even in a UTF-8 filename.
    base = " ".join(clean.split()).encode()[:180].decode(errors="ignore").strip(". ") or "Radio"
    with tempfile.TemporaryDirectory(dir=folder, prefix=".onair-song-") as staging:
        ready = Path(staging) / "audio.part"
        # The staging folder is private. The song itself takes the session's
        # umask, like the recordings FFmpeg writes beside it.
        with os.fdopen(os.open(ready, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666), "wb") as output:
            shutil.copyfileobj(file, output)
        for number in range(1, 1001):
            name = (base if number == 1 else f"{base} ({number})") + ".mp3"
            try:
                _publish_as(ready, folder / name)
            except FileExistsError:
                continue
            return {"result": "saved", "name": name}
    return {"result": "interrupted"}


def _publish_as(ready: Path, destination: Path) -> None:
    """Atomically publish on Linux, including volumes without hard links."""
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is not None:
        # AT_FDCWD, RENAME_NOREPLACE. Both names are on the selected music volume.
        if rename(-100, os.fsencode(ready), -100, os.fsencode(destination), 1) == 0:
            return
        code = ctypes.get_errno()
        if code not in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
            raise OSError(code, os.strerror(code))
    os.link(ready, destination)


def capture(source: BinaryIO, interval: int, query: str, folder: Path,
            artist: str = "", title: str = "") -> dict:
    """Wait through the initial track and publish only after a subsequent end marker."""
    if not 0 < interval <= 65536 or not _key(query):
        return {"result": "unsupported"}
    previous = None
    recording = False
    with tempfile.TemporaryFile(mode="w+b") as audio:
        while True:
            block = source.read(interval)
            if len(block) != interval:
                break
            length = source.read(1)
            if not length:
                break
            size = length[0] * 16
            metadata = source.read(size) if size else b""
            if len(metadata) != size:
                break
            if recording:
                if audio.tell() + len(block) > MAX_BYTES:
                    break
                audio.write(block)
            current = _title(metadata)
            if current is None or (previous is not None and _key(previous) == _key(current)):
                continue
            if recording and previous is not None:
                if os.environ.get("ONAIR_CAPTURE"):
                    # Both boundaries are in hand. A late stop must receive the
                    # publication result even if it arrives just after rename.
                    signal.signal(signal.SIGIO, signal.SIG_IGN)
                return _publish(audio, folder, previous)
            recording = previous is not None and _matches(current, query, artist, title)
            previous = current
    return {"result": "interrupted"}


class _RadioResponse(http.client.HTTPResponse):
    """Older SHOUTcast stations use an ICY success line before ordinary headers."""

    def _read_status(self) -> tuple[str, int, str]:
        source = self.fp
        if isinstance(source, io.BufferedReader) and source.peek(1)[:1] == b"I":
            if source.readline(128).rstrip(b"\r\n").upper() == b"ICY 200 OK":
                return "HTTP/1.0", 200, "OK"
            raise http.client.BadStatusLine("Invalid ICY status")
        # HTTPResponse's status-line hook is absent from its public type stub.
        return super()._read_status()  # pyright: ignore[reportAttributeAccessIssue]


@contextlib.contextmanager
def _open(url: str, headers: dict[str, str]) -> Iterator[http.client.HTTPResponse]:
    """Connect to the checked public address on each hop, retaining TLS host checks."""
    for _ in range(6):
        if not _public_url(url):
            raise ValueError("address")
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        tls = parsed.scheme == "https"
        port = parsed.port or (443 if tls else 80)
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        sock = None
        for family, kind, proto, _, addr in addresses:
            ip = ipaddress.ip_address(addr[0])
            if not ip.is_global or ip.is_multicast:
                continue
            candidate = socket.socket(family, kind, proto)
            try:
                candidate.settimeout(8)
                candidate.connect(addr)
            except OSError:
                candidate.close()
                continue
            sock = candidate
            break
        if sock is None:
            raise OSError("unreachable")
        with sock, contextlib.closing(http.client.HTTPConnection(host, port, timeout=8)) as conn:
            if "Icy-MetaData" in headers:
                conn.response_class = _RadioResponse
            conn.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host) if tls else sock
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            conn.request("GET", path, headers={"User-Agent": AGENT, **headers})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.getheader("Location") or "")
                    continue
                if response.status != 200:
                    raise OSError("unavailable")
                yield response
                return
    raise ValueError("redirects")


def record(station_id: str, query: str, folder: Path, artist: str, title: str) -> dict:
    """Check the broadcaster's current directory policy before opening a stream."""
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", station_id):
        return {"result": "unsupported"}
    with _open(f"https://api.tuneping.com/v1/stations/{station_id}/now-playing", {}) as source:
        row = json.loads(source.read(32769))
    station = row.get("station") if isinstance(row, dict) else None
    if (not isinstance(station, dict) or station.get("id") != station_id
            or station.get("recordability") != "recordable" or station.get("is_hls") is not False
            or str(station.get("codec")).upper() != "MP3"):
        return {"result": "unsupported"}
    with _open(station.get("stream_url", ""), {"Icy-MetaData": "1"}) as stream:
        interval = stream.getheader("icy-metaint", "")
        if not interval or not interval.isdecimal():
            return {"result": "unsupported"}
        return capture(stream, int(interval), query, folder, artist, title)


class _Expired(Exception):
    """The time allowed for a user-requested match has passed."""


def _expire(signum: int, frame: object) -> None:
    raise _Expired


class _Cancelled(Exception):
    """The listener stopped a recording that was still waiting for its end."""


def _address(key: str) -> str:
    if not re.fullmatch(r"[0-9_]{3,80}", key):
        raise ValueError("invalid recording id")
    return f"\0onair.capture.{os.getuid()}.{key}"


def _cancel(key: str) -> None:
    """A cancellation can reach Plasma before the new Python job has started."""
    address = _address(key)
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
        for _ in range(100):
            try:
                sender.sendto(b"stop", address)
                return
            except ConnectionRefusedError:
                time.sleep(.05)


@contextlib.contextmanager
def _waiting(key: str) -> Iterator[None]:
    """Let an explicit cancellation interrupt a blocked read without polling."""
    if not key:
        yield
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as control:
        def requested(_signum, _frame):
            cred_size = struct.calcsize("3i")
            while True:
                try:
                    data, ancillary, _, _ = control.recvmsg(4, socket.CMSG_SPACE(cred_size))
                except BlockingIOError:
                    return
                for level, kind, credentials in ancillary:
                    if (data == b"stop" and level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS
                            and struct.unpack("3i", credentials)[1] == os.getuid()):
                        raise _Cancelled

        previous = signal.signal(signal.SIGIO, requested)
        try:
            control.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
            fcntl.fcntl(control, fcntl.F_SETOWN, os.getpid())
            fcntl.fcntl(control, fcntl.F_SETFL, os.O_ASYNC | os.O_NONBLOCK)
            control.bind(_address(key))
            yield
        finally:
            fcntl.fcntl(control, fcntl.F_SETFL, os.O_NONBLOCK)
            signal.signal(signal.SIGIO, previous)


def main(args: list[str]) -> int:
    """Return a short result to the widget without printing station addresses."""
    if len(args) == 2 and args[0] == "cancel":
        _cancel(args[1])
        return 0
    if len(args) != 5:
        return 2
    signal.signal(signal.SIGALRM, _expire)
    signal.alarm(3600)
    try:
        with _waiting(os.environ.get("ONAIR_CAPTURE", "")):
            result = record(args[0], args[1], Path(args[2]), args[3], args[4])
    except _Cancelled:
        result = {"result": "cancelled"}
    except _Expired:
        result = {"result": "expired"}
    except (OSError, ValueError, http.client.HTTPException):
        result = {"result": "interrupted"}
    finally:
        signal.alarm(0)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

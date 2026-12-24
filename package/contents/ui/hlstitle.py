# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The name of the song an HLS station plays, from the station's own playlist.

iHeart writes title and artist on each segment's line. SomaFM, Mellow Rock and
RTL carry an ID3 tag at the start of a segment: in the timed metadata stream of
MPEG-TS, in an emsg box of fMP4, or in front of packed audio. The player hands
the widget none of it. Opened as stationplaylist opens a broadcaster's list: no
redirects, capped reads, one connection at a time.
"""
import re
import urllib.parse
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from stationplaylist import _NoRedirect

_LIST_LIMIT = 65536
_SEGMENT_LIMIT = 131072
_AGENT = "VLC/3.0.20 LibVLC/3.0.20"
_ATTRIBUTE = re.compile(r'(?<![\w-])([A-Za-z][\w-]*)="((?:[^"\\]|\\.)*)"')
_PLACEHOLDERS = {"", "-", "--", "unknown", "n/a", "none", "null"}


def title(address: str) -> str | None:
    """The line reader.py prints: the name, __ICY_CLEAR__ for an advertising
    block or a placeholder, "" when neither the playlist nor the segment being
    heard says.

    None when the address answers with something else than an HLS playlist. The
    ICY road then asks as it always has.
    """
    try:
        text = _playlist(address)
    except HTTPError as error:
        # A redirect may lead to a stream that names its songs over ICY.
        return None if 300 <= error.code < 400 else ""
    except (HTTPException, OSError, ValueError):
        return ""
    # A plain .m3u of a radio stream has neither, and its one entry never ends.
    if text is None or ("#EXT-X-STREAM-INF" not in text and "#EXT-X-TARGETDURATION" not in text):
        return None
    try:
        return _named(address, text)
    except (HTTPException, OSError, ValueError):
        return ""


def _named(address: str, text: str) -> str:
    variant = _variant(text)
    if variant:
        address = urllib.parse.urljoin(address, variant)
        text = _playlist(address) or ""
    info, segment, span = _heard(text)
    fields = {key.lower(): re.sub(r"\\(.)", r"\1", value) for key, value in _ATTRIBUTE.findall(info)}
    if "title" in fields:
        # iHeart's advertising blocks: "Spot Block End", no artist, song_spot="T".
        if fields.get("artist") == "" or 'song_spot="T"' in fields.get("url", ""):
            return "__ICY_CLEAR__"
        return _line(fields.get("artist", ""), fields["title"])
    if not segment:
        return ""
    return _line(*_tag(urllib.parse.urljoin(address, segment), span))


def _line(artist: str, song: str) -> str:
    artist, song = _clean(artist), _clean(song)
    if not song or len(song) > 512 or len(artist) > 256:
        return ""
    if song.lower().startswith("spot block") or song.lower() in _PLACEHOLDERS:
        return "__ICY_CLEAR__"
    return f"{song}\t" if artist.lower() in _PLACEHOLDERS else f"{artist} - {song}\t"


def _clean(text: str) -> str:
    # Control and format characters, bidi overrides among them, become spaces.
    return " ".join("".join(ch if ch.isprintable() else " " for ch in text).split())


def _open(address: str, headers: dict[str, str]):
    # A playlist is the station's own text, and it may name a file on this machine.
    if urllib.parse.urlsplit(address).scheme not in {"http", "https"}:
        raise ValueError("not a web address")
    request = Request(address, headers={"User-Agent": _AGENT, **headers})
    return build_opener(_NoRedirect).open(request, timeout=5)


def _playlist(address: str) -> str | None:
    with _open(address, {}) as reply:
        raw = reply.read(10)
        if not raw.removeprefix(b"\xef\xbb\xbf").startswith(b"#EXTM3U"):
            return None
        raw += reply.read(_LIST_LIMIT + 1 - len(raw))
    if len(raw) > _LIST_LIMIT:
        raise ValueError("playlist too large")
    return raw.decode("utf-8-sig", "replace")


def _variant(text: str) -> str:
    """The first stream a master playlist lists, "" for a media playlist."""
    lines = iter(text.splitlines())
    for line in lines:
        if line.startswith("#EXT-X-STREAM-INF:"):
            return next((uri.strip() for uri in lines if uri.strip() and not uri.startswith("#")), "")
    return ""


def _heard(text: str) -> tuple[str, str, str]:
    """The segment being heard: its EXTINF line, its address and the bytes to ask for.

    A player joins a live list three segments from its end and stays that far
    behind. The newest segment names a song up to thirty seconds early.
    """
    info = span = ""
    segments: list[tuple[str, str, str]] = []
    ends: dict[str, int] = {}
    for line in map(str.strip, text.splitlines()):
        if line.startswith("#EXTINF:"):
            info = line[8:]
        elif line.startswith("#EXT-X-BYTERANGE:"):
            span = line[17:]
        elif line and not line.startswith("#"):
            start, length = 0, _SEGMENT_LIMIT
            if span:
                size, _, offset = span.partition("@")
                start = int(offset) if offset else ends.get(line, 0)
                ends[line] = start + int(size)
                length = min(int(size), _SEGMENT_LIMIT)
            segments.append((info, line, f"bytes={start}-{start + length - 1}"))
            info = span = ""
    return segments[-3:][0] if segments else ("", "", "")


def _tag(address: str, span: str) -> tuple[str, str]:
    """Artist and title of the first ID3 tag that names one, at the segment's
    start. Reading stops as soon as it is whole."""
    with _open(address, {"Range": span}) as reply:
        # A server that ignores Range sends the file from its first byte.
        if reply.status != 206 and not span.startswith("bytes=0-"):
            return "", ""
        data = bytearray()
        while len(data) < _SEGMENT_LIMIT:
            part = reply.read(min(16384, _SEGMENT_LIMIT - len(data)))
            if not part:
                break
            data += part
            for stream in _streams(bytes(data)):
                at = stream.find(b"ID3")
                while at >= 0:
                    frames = _frames(stream, at)
                    if "TIT2" in frames:
                        return _text(frames.get("TPE1", b"")), _text(frames["TIT2"])
                    at = stream.find(b"ID3", at + 3)
    return "", ""


def _streams(data: bytes) -> list[bytes]:
    """Each PID's payload of an MPEG-TS segment, so a tag split across packets
    reads whole. Anything else is searched as it is."""
    if data[:1] != b"G" or data[188:189] != b"G":
        return [data]
    streams: dict[int, bytearray] = {}
    for at in range(0, len(data) - 187, 188):
        packet = data[at:at + 188]
        if packet[0] != 0x47:
            break
        if not packet[3] & 0x10:  # no payload
            continue
        start = 5 + packet[4] if packet[3] & 0x20 else 4
        streams.setdefault((packet[1] & 0x1F) << 8 | packet[2], bytearray()).extend(packet[start:])
    return [bytes(stream) for stream in streams.values()]


def _syncsafe(raw: bytes) -> int:
    return raw[0] << 21 | raw[1] << 14 | raw[2] << 7 | raw[3]


def _frames(data: bytes, start: int) -> dict[str, bytes]:
    """The frames of a whole ID3v2.3 or v2.4 tag at start, {} for anything else."""
    head = data[start:start + 10]
    if len(head) < 10 or head[3] not in (3, 4) or head[4] != 0 or any(byte & 0x80 for byte in head[6:]):
        return {}
    version, size = head[3], _syncsafe(head[6:])
    if start + 10 + size > len(data):
        return {}
    body = data[start + 10:start + 10 + size]
    if head[5] & 0x40 and size >= 4:  # an extended header
        body = body[_syncsafe(body[:4]) if version == 4 else int.from_bytes(body[:4], "big") + 4:]
    frames: dict[str, bytes] = {}
    at = 0
    while at + 10 <= len(body) and body[at]:
        raw = body[at + 4:at + 8]
        length = _syncsafe(raw) if version == 4 else int.from_bytes(raw, "big")
        frames.setdefault(body[at:at + 4].decode("latin-1"), body[at + 10:at + 10 + length])
        at += 10 + length
    return frames


def _text(data: bytes) -> str:
    """A text frame's first value."""
    if not data:
        return ""
    if data[0] in (1, 2):
        value = data[1:].decode("utf-16" if data[0] == 1 else "utf-16-be", "ignore")
    else:
        value = _decode(data[1:])
    return value.split("\0", 1)[0]


def _decode(raw: bytes) -> str:
    """Encoding 0 claims Latin-1, but stations write what they like there, so it
    is read as an ICY title is: UTF-8, then Windows-1252, then Latin-1."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1252")
        except UnicodeDecodeError:
            return raw.decode("latin-1")

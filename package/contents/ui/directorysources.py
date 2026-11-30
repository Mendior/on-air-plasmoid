# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Read public station listings without contacting the streams they describe."""

import io
import ipaddress
import json
import re
import socket
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from urllib.parse import urlsplit

FEEDS = {
    "iprd": "https://iprd-org.github.io/iprd/site_data/metadata/catalog.json",
    "icecast": "https://dir.xiph.org/yp.xml",
    "laut": "https://api.laut.fm/station_names",
}

_PLACEHOLDER_NAMES = {
    "-", "default stream", "icecast", "icecast2", "instreamer", "mb recaster",
    "mb studio", "my station name", "no name", "online radio", "orban opticodec-pc encoder",
    "radio", "radioboss stream", "radiocaster stream", "server 1", "stream", "testserver 1",
    "this is my server name", "unnamed", "unspecified name", "web radio", "онлайн радио",
}
_VIDEO_EXTENSIONS = (".avi", ".mkv", ".mov", ".nsv", ".webm", ".mpg", ".mpeg", ".htm", ".html")
_ICE_FORMAT = {
    "audio/aac": "AAC", "audio/aacp": "AAC+", "application/aacp": "AAC+",
    "audio/mpeg": "MP3", "audio/mp3": "MP3", "application/mp3": "MP3", "mp3": "MP3",
    "audio/flac": "FLAC", "audio/opus": "OPUS", "audio/vorbis": "VORBIS",
    "ogg vorbis": "VORBIS", "audio/ogg": "OGG", "application/ogg": "OGG",
}
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


def _text(value: object, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text[:limit] if text.isprintable() and "<" not in text and ">" not in text else ""


def _public_url(value: object) -> str:
    if (not isinstance(value, str) or not 0 < len(value) <= 2048
            or not value.isprintable() or re.search(r"[\s\\]", value)):
        return ""
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username is not None or parsed.port == 0):
            return ""
        host = parsed.hostname.rstrip(".").lower().encode("idna").decode()
        if "%" in host:
            return ""
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            try:
                # Qt and libc also recognise shortened, octal and hex IPv4 literals.
                address = ipaddress.IPv4Address(socket.inet_aton(host))
            except OSError:
                labels = host.split(".")
                if (len(labels) < 2 or len(host) > 253 or labels[-1].isdigit()
                        or labels[-1] in {"local", "localhost", "internal", "lan", "localdomain"}
                        or host.endswith(".home.arpa")
                        or not all(_DNS_LABEL.fullmatch(label) for label in labels)):
                    return ""
                return value
        if isinstance(address, ipaddress.IPv6Address):
            if address.ipv4_mapped:
                address = address.ipv4_mapped
            elif int(address) < (1 << 32):
                address = ipaddress.IPv4Address(int(address))
        return value if address.is_global and not address.is_multicast else ""
    except (UnicodeError, ValueError):
        return ""


def _row(name: object, url: object) -> dict | None:
    name, url = _text(name), _public_url(url)
    if not name or name.casefold() in _PLACEHOLDER_NAMES or not url:
        return None
    if urlsplit(url).path.lower().endswith(_VIDEO_EXTENSIONS):
        return None
    return {"name": name, "url": url, "country": "", "countrycode": "",
            "language": "", "tags": "", "codec": "", "bitrate": 0}


def _iprd(data: bytes) -> Iterator[dict]:
    match json.loads(data):
        case {"stations": list(stations)}:
            pass
        case _:
            raise ValueError("Missing IPRD station list")
    for station in stations:
        if not isinstance(station, dict) or not isinstance(station.get("streams"), list):
            continue
        for stream in station["streams"]:
            if not isinstance(stream, dict) or not (row := _row(station.get("name"), stream.get("url"))):
                continue
            row["country"] = _text(station.get("country"))
            country = re.fullmatch(r"streams/([a-z]{2})/[^/]+\.m3u", _text(station.get("source")))
            if country:
                row["countrycode"] = country[1].upper()
            genres = station.get("genres")
            if isinstance(genres, list):
                row["tags"] = ",".join(filter(None, (_text(g, 64) for g in genres[:16])))[:256]
            row["favicon"] = _public_url(station.get("logo"))
            # IPRD derives language from the country code, homepage from the logo
            # host and bitrate from filename guesses. None describes the broadcast.
            path = urlsplit(row["url"]).path.lower()
            for codec in ("flac", "mp3", "aac", "opus", "ogg", "wav"):
                if path.endswith("." + codec):
                    row["codec"] = codec.upper()
                    break
            yield row


def _icecast(data: bytes) -> Iterator[dict]:
    if b"<!DOCTYPE" in data or b"\x00" in data:
        raise ValueError("Unsupported Icecast XML")
    try:
        events = ET.iterparse(io.BytesIO(data), events=("start", "end"))
        _, root = next(events)
        if root.tag != "directory":
            raise ValueError("Missing Icecast directory")
        for event, entry in events:
            if event != "end" or entry.tag != "entry":
                continue
            media = (entry.findtext("server_type") or "").strip('"').lower()
            kind = media.split(";", 1)[0].strip()
            row = _row(entry.findtext("server_name"), entry.findtext("listen_url"))
            if row and "theora" not in media and (kind in _ICE_FORMAT or kind.startswith("audio/")):
                row["codec"] = _ICE_FORMAT.get(kind, "")
                if row["codec"] == "OGG":
                    for codec in ("opus", "vorbis", "flac"):
                        if codec in media:
                            row["codec"] = codec.upper()
                            break
                bitrate = entry.findtext("bitrate") or ""
                if re.fullmatch(r"[1-9][0-9]{0,7}", bitrate):
                    rate = int(bitrate)
                    if rate <= 32768:
                        row["bitrate"] = rate
                    elif rate % 1000 == 0 and rate <= 32768000:
                        # Some encoders announce bits/s; the YP field normally uses kb/s.
                        row["bitrate"] = rate // 1000
                row["tags"] = _text(entry.findtext("genre"), 256)
                yield row
            entry.clear()
    except ET.ParseError as err:
        raise ValueError("Invalid Icecast XML") from err


def parse(source: str, data: bytes) -> Iterator[dict]:
    """Yield searchable rows. A malformed catalogue raises ValueError."""
    if source == "iprd":
        yield from _iprd(data)
    elif source == "icecast":
        yield from _icecast(data)
    elif source == "laut":
        names = json.loads(data)
        if not isinstance(names, list):
            raise ValueError("Missing laut.fm station names")
        for name in names:
            if not isinstance(name, str) or not re.fullmatch(r"(?=.*[a-z0-9])[a-z0-9_-]{1,63}", name):
                continue
            if row := _row(name, f"https://stream.laut.fm/{name}"):
                row["homepage"] = f"https://laut.fm/{name}"
                yield row
    else:
        raise ValueError("Unknown station directory")

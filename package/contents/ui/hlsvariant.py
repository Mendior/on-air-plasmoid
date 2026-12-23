# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Hand the HLS writer the best quality a station offers, then become the writer.

FFmpeg plays the first quality a master playlist lists, often the lowest, and
downloads all the others beside it (CBC lists 48 kb/s first and 192 kb/s
further down). The writer's list names the station; here the best variant is
named in its place and the writer takes over this same process, with the
station's config still open on fd 3, so Stop finds it as before. Whatever
cannot be settled in a few seconds leaves the list as it came.

Usage: hlsvariant.py ffmpeg ARGS... < list
"""
import os
import re
import shlex
import signal
import sys
import tempfile
import urllib.parse
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener

LIMIT = 65536
SECONDS = 4.0
TRIES = 3
ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')
PICTURE = re.compile(r"\b(?:avc|hvc|hev|dvh|vp0?[89]|av01)")


class _Late(BaseException):
    """The time for choosing is up; no reader's own error handling may swallow it."""


def _late(_signum: int, _frame: object) -> None:
    raise _Late


def _web(address: str) -> bool:
    return (len(address) <= 4096 and not any(ord(c) <= 32 or ord(c) == 127 for c in address)
            and urllib.parse.urlsplit(address).scheme in {"http", "https"})


class _WebOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if _web(newurl) else None


def _fetch(address: str) -> tuple[str, str]:
    """The start of a playlist, and the address it was served from."""
    # FFmpeg's own name: a server can turn a stranger away.
    request = Request(address, headers={"User-Agent": "Lavf", "Accept-Encoding": "identity"})
    with build_opener(_WebOnly).open(request, timeout=SECONDS) as reply:
        return reply.read(LIMIT).decode("utf-8-sig", "replace"), reply.geturl()


def variants(playlist: str, base: str) -> list[str]:
    """A master playlist's variants, best BANDWIDTH first; [] when FFmpeg should choose."""
    lines = [line.strip() for line in playlist.split("\n")]
    if lines[0] != "#EXTM3U":
        return []
    apart: dict[str, set[str]] = {}
    found: list[tuple[int, dict[str, str], str]] = []
    pending = None
    for line in lines[1:]:
        if line.startswith(("#EXT-X-STREAM-INF:", "#EXT-X-MEDIA:")):
            attributes = {key: value.strip('"') for key, value in ATTRIBUTE.findall(line.split(":", 1)[1])}
            if line.startswith("#EXT-X-STREAM-INF:"):
                pending = attributes
            elif attributes.get("TYPE") == "AUDIO" and attributes.get("URI"):
                apart.setdefault(attributes.get("GROUP-ID", ""), set()).add(attributes["URI"])
        elif pending is not None and line and not line.startswith("#"):
            rate = pending.get("BANDWIDTH", "")
            found.append((int(rate) if rate.isdecimal() and len(rate) < 12 else 0, pending, line))
            pending = None
    # One variant leaves nothing to choose, and audio kept in a rendition of its
    # own is FFmpeg's to join to its variant.
    if len(found) < 2 or max(rate for rate, _, _ in found) == 0:
        return []
    # Among pictures the largest is not the best sound, only the most to download.
    if any("RESOLUTION" in attributes or PICTURE.search(attributes.get("CODECS", "")) for _, attributes, _ in found):
        return []
    ranked = sorted(found, key=lambda row: -row[0])
    attributes, address = ranked[0][1], ranked[0][2]
    group = apart.get(attributes.get("AUDIO", ""), set())
    if group and address not in group:
        return []
    return [url for url in (urllib.parse.urljoin(base, address) for _, _, address in ranked) if _web(url)]


def choose(config: str) -> str:
    """The writer's list with the best variant named in it, or as it came."""
    named = re.search(r"(?m)^file (.*)$", config)
    if not named:
        return config
    for candidate in variants(*_fetch(shlex.split(named[1])[0]))[:TRIES]:
        try:
            body, _ = _fetch(candidate)
        except (HTTPException, OSError, ValueError):
            continue
        # A dead variant, or one that asks for the master's cookie, is passed over.
        if body.startswith("#EXTM3U") and "#EXTINF" in body:
            quoted = "'" + candidate.replace("'", "'\\''") + "'"
            return config[:named.start(1)] + quoted + config[named.end(1):]
    return config


def main() -> None:
    config = sys.stdin.buffer.read()
    chosen = config
    signal.signal(signal.SIGALRM, _late)
    signal.setitimer(signal.ITIMER_REAL, SECONDS)
    try:
        chosen = choose(config.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
    except (_Late, HTTPException, OSError, ValueError):
        pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    # A file, not a pipe: a pipe this size can fill before anything reads it.
    with tempfile.TemporaryFile() as listing:
        listing.write(chosen)
        listing.flush()
        listing.seek(0)
        os.dup2(listing.fileno(), 0)
    # Python ignores these two; the writer is to find them as a shell leaves them.
    for number in (signal.SIGPIPE, signal.SIGXFSZ):
        signal.signal(number, signal.SIG_DFL)
    os.execvp(sys.argv[1], sys.argv[1:])  # noqa: S606 - the writer command the widget built


if __name__ == "__main__":
    main()

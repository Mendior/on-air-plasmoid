# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Find the broadcaster's clock for the audio in a time-shift buffer."""
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, build_opener

from stationplaylist import _NoRedirect

BASE = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/"
MANIFEST = "playlist-256000.m3u8"
PREFIX = 8192
OPENING = re.compile(r"^\[hls @ (0x[0-9a-f]+)\] Opening '" + re.escape(BASE)
                     + r"([0-9]{1,9}/seg256000-([0-9]{1,12})\.ts)' for reading$")


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return min(remaining, 2.0)


def _fetch(name: str, deadline: float, *, segment: bool = False) -> bytes:
    headers = {"Accept-Encoding": "identity"}
    if segment:
        headers["Range"] = f"bytes=0-{PREFIX - 1}"
    req = Request(BASE + name, headers=headers)
    with build_opener(_NoRedirect).open(req, timeout=_remaining(deadline)) as reply:
        if segment:
            if reply.status != 206 or not re.fullmatch(r"bytes 0-8191/[0-9]+", reply.headers.get("Content-Range", "")):
                raise ValueError("missing segment prefix")
            return reply.read(PREFIX)
        if reply.status != 200:
            raise ValueError("missing media playlist")
        raw = reply.read(16385)
        if len(raw) > 16384:
            raise ValueError("oversize media playlist")
        return raw


def _segments(deadline: float, *, live_opening: bool = False) -> list[tuple[str, float, float]]:
    lines = _fetch(MANIFEST, deadline).decode("utf-8").splitlines()
    if not lines or lines[0] != "#EXTM3U":
        raise ValueError("missing HLS header")
    if live_opening and any(line.startswith(("#EXT-X-ENDLIST", "#EXT-X-GAP", "#EXT-X-START",
                                             "#EXT-X-PLAYLIST-TYPE")) for line in lines):
        raise ValueError("not a continuous live window")
    clock = None
    duration = None
    rows: list[tuple[str, float, float]] = []
    for line in lines[1:]:
        if line.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            date = datetime.fromisoformat(line.split(":", 1)[1])
            if date.tzinfo is None:
                raise ValueError("missing broadcaster timezone")
            clock = date.timestamp()
        elif line.startswith("#EXTINF:"):
            duration = float(line[8:].split(",", 1)[0])
            if not 0 < duration <= 30:
                raise ValueError("invalid segment duration")
        elif line.startswith(("#EXT-X-KEY", "#EXT-X-BYTERANGE", "#EXT-X-MAP", "#EXT-X-DISCONTINUITY")):
            raise ValueError("unsupported timeline")
        elif line and not line.startswith("#"):
            if (clock is None or duration is None or len(rows) >= 8
                    or not re.fullmatch(r"[0-9]{1,9}/seg256000-[0-9]{1,12}\.ts", line)):
                raise ValueError("unconfirmed segment")
            end = clock + duration
            if rows and abs(rows[-1][2] - clock) > 0.001:
                raise ValueError("programme clock jumped")
            rows.append((line, clock, end))
            clock, duration = end, None
    if not rows or duration is not None:
        raise ValueError("incomplete media playlist")
    return rows


def _opening(raw: bytes, container: str, deadline: float) -> tuple[str, ...]:
    # NUT and MPEG-TS can carry ADTS headers. Hash only the coded AAC
    # packets on both sides. A single silent or repeated opening is ambiguous.
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "pipe", "-f", container,
         "-probesize", "8192", "-analyzeduration", "1", "-i", "pipe:0", "-map", "0:a:0",
         "-frames:a", "4", "-c:a", "copy", "-bsf:a", "aac_adtstoasc", "-f", "framehash", "pipe:1"],
        input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False, timeout=_remaining(deadline),
    )
    if proc.returncode != 0 or b"#codec_id 0: aac\n" not in proc.stdout:
        return ()
    packets = re.findall(rb"^0,\s*-?\d+,\s*-?\d+,\s*\d+,\s*\d+,\s*([0-9a-f]{64})(?:,|$)",
                         proc.stdout, flags=re.MULTILINE)
    return tuple(p.decode("ascii") for p in packets) if len(packets) == 4 else ()


def _buffer_packets(path: str, deadline: float) -> tuple[str, ...]:
    match = re.fullmatch(r"buffer-[0-9]+\.(mka|nut)", os.path.basename(path))
    if not match:
        return ()
    container = "nut" if match[1] == "nut" else "matroska"
    last_size = 0
    while time.monotonic() < deadline:
        try:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as src:
                if not stat.S_ISREG(os.fstat(src.fileno()).st_mode):
                    return ()
                head = src.read(65536)
        except FileNotFoundError:
            head = b""
        if len(head) > last_size:
            last_size = len(head)
            packets = _opening(head, container, deadline)
            if packets:
                return packets
        time.sleep(0.08)
    return ()


def _player_parent() -> int | None:
    pid = os.getppid()
    for _ in range(4):
        proc = Path("/proc") / str(pid)
        if pid <= 1 or proc.stat().st_uid != os.getuid():
            return None
        if os.path.basename(os.readlink(proc / "exe")) in {"plasmashell", "plasmoidviewer"}:
            return pid
        # The command name can contain whitespace and parentheses.
        pid = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])
    return None


def _native_origin(opened: str, segments: list[tuple[str, float, float]]) -> float | None:
    if not re.fullmatch(r"[0-9]{13}", opened):
        return None
    start = int(opened)
    age = time.time() - start / 1000
    if not 0 <= age <= 5:
        return None
    try:
        pid = _player_parent()
        if not pid:
            return None
        # Wait for the whole opening window so a second decoder in the same
        # process cannot be hidden just because the first one answered quickly.
        if age < 2:
            time.sleep(2 - age)
        result = subprocess.run(
            ["journalctl", "--user", "-b", f"_PID={pid}", f"--since=@{start / 1000:.3f}",
             f"--until=@{(start + 2000) / 1000:.3f}", "--no-pager", "-o", "json",
             "--output-fields=MESSAGE", "--lines=9", "--grep=" + OPENING.pattern],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=0.65, check=False,
        )
        lines = result.stdout.splitlines()
        if result.returncode or len(lines) != 4 or len(result.stdout) > 16384:
            return None
        # --grep with --lines returns the latest entry first.
        entries = sorted((int(row["__REALTIME_TIMESTAMP"]), row["MESSAGE"])
                         for row in map(json.loads, lines))
        if (entries[0][0] < start * 1000 or entries[-1][0] > (start + 2000) * 1000
                or len({stamp for stamp, _ in entries}) != 4):
            return None
        seen = [m.groups() for _, message in entries if (m := OPENING.fullmatch(message))]
        if len(seen) != 4 or len({ctx for ctx, _, _ in seen}) != 1:
            return None
        names = [name for name, _, _ in segments]
        if len(names) != len(set(names)):
            return None
        places = [names.index(name) for _, name, _ in seen]
        seq = [int(num) for _, _, num in seen]
        # Qt probes one pair, then starts the audible decoder three segments back.
        for values in (places, seq):
            first = values[0]
            if values != [first, first + 1, first - 3, first - 2]:
                return None
        return segments[places[2]][1]
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.TimeoutExpired):
        return None


def playlist_window(opened: str = "") -> tuple[float, ...] | None:
    """Return the verified native origin, or the full media playlist window."""
    try:
        segments = _segments(time.monotonic() + 6.5)
        if opened:
            origin = _native_origin(opened, segments)
            if origin is not None:
                return origin, origin
        return segments[0][1], segments[-1][2], max(end - start for _, start, end in segments)
    except (OSError, HTTPException, ValueError, OverflowError):
        return None


def preview_offset() -> int:
    """Position of the opening audio packet in Qt's live HLS window."""
    try:
        rows = _segments(time.monotonic() + 2, live_opening=True)
        # FFmpeg opens the third segment from the end. Qt can wait out the
        # preceding segments in silence, even with its audio buffer full.
        ids = [int(name.rsplit("-", 1)[1][:-3]) for name, _, _ in rows]
        if len(rows) > 3 and ids == list(range(ids[0], ids[0] + len(ids))):
            return round((rows[-3][1] - rows[0][1]) * 1000)
    except (OSError, HTTPException, ValueError, OverflowError):
        pass
    return 0


def buffer_origin(buffer_path: str) -> float | None:
    """Return the PDT of the unique segment that supplied the buffer's opening."""
    deadline = time.monotonic() + 6.5
    try:
        opening = _buffer_packets(buffer_path, time.monotonic() + 1.0)
        if len(set(opening)) < 2:
            return None
        matches = []
        for name, start, _ in _segments(deadline):
            packets = _opening(_fetch(name, deadline, segment=True), "mpegts", deadline)
            if not packets:
                return None  # an unreadable opening could also match
            if packets == opening:
                matches.append(start)
        return matches[0] if len(matches) == 1 else None
    except (OSError, HTTPException, ValueError, OverflowError, subprocess.TimeoutExpired):
        return None


def _timeout(_signum: int, _frame: object) -> None:
    raise TimeoutError


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, _timeout)
    signal.setitimer(signal.ITIMER_REAL, 7.0)
    window = None
    if sys.argv[1:] == ["--preview-offset"]:
        offset = preview_offset()
        if offset > 0:
            print(offset)
    elif len(sys.argv) == 1:
        window = playlist_window()
    elif len(sys.argv) == 3 and sys.argv[1] == "--native":
        window = playlist_window(sys.argv[2])
    elif len(sys.argv) == 2:
        origin = buffer_origin(sys.argv[1])
        if origin is not None:
            window = (origin, origin)
    if window:
        print(" ".join(f"{value:.6f}" for value in window))

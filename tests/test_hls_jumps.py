# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Record a station whose clock starts over at an ad break, with the engine's own commands."""

import functools
import http.server
import itertools
import os
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_hls_capture import RUNNER, _commands, _shell

pytestmark = pytest.mark.slow

# Eight segments of one second: all within the reader's thirty-second burst,
# so a recording takes as long as ffmpeg needs for it and no longer.
SEGMENTS = 8


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def air(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, str]]:
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg", "ffprobe", "timeout")):
        pytest.skip("the capture needs Qt, FFmpeg and GNU timeout")
    folder = tmp_path_factory.mktemp("air")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(folder)))
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield folder, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def _hashes(path: Path, *how: str) -> list[str]:
    """One line for every packet of audio in the file, in order."""
    out = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
                                   "-c", "copy", *how, "-f", "framemd5", "-"], text=True, timeout=30)
    # The sixth field; a packet read from a TS carries more behind it.
    return [line.split(",")[5].strip() for line in out.splitlines() if not line.startswith("#")]


def _station(folder: Path, name: str, jumps: dict[int, int], codec: str = "aac",
             seconds: int = SEGMENTS) -> list[str]:
    """A playlist whose timestamps jump before the given segments, and the packets it sends.

    Encoded in one go and cut by the second, as a station does it; only the
    stamps are moved.
    """
    where = folder / name
    where.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"sine=duration={seconds}",
                    "-c:a", codec, "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts",
                    str(where / "c%d.ts")], check=True, timeout=30)
    at = 100.0
    rows = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:2", "#EXT-X-MEDIA-SEQUENCE:0"]
    sent: list[str] = []
    for index, chunk in enumerate(sorted(where.glob("c*.ts"), key=lambda path: int(path.stem[1:]))):
        at += jumps.get(index, 0)
        segment = where / f"s{index}.ts"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-copyts", "-i", str(chunk), "-c", "copy",
                        "-muxdelay", "0", "-output_ts_offset", str(at), "-f", "mpegts", str(segment)],
                       check=True, timeout=30)
        # Matroska takes AAC without the header every packet has in a TS.
        sent += _hashes(segment, *(("-bsf:a", "aac_adtstoasc") if codec == "aac" else ()))
        if index in jumps:
            rows.append("#EXT-X-DISCONTINUITY")
        rows += ["#EXTINF:1.0,", segment.name]
    rows.append("#EXT-X-ENDLIST")
    (where / "live.m3u8").write_text("\n".join(rows) + "\n")
    return sent


def _record(tmp_path: Path, url: str, seconds: int = 60) -> tuple[str, Path]:
    """The reply of a recording that ends by itself, and the file it made."""
    tmp_path.mkdir(exist_ok=True)
    cmds = _commands(tmp_path, url, "original", seconds, True)
    _shell(cmds["write"])
    # A reader that sleeps a jump out would hold the pipe open for hours.
    with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE, text=True,
                          start_new_session=True) as capture:
        try:
            reply = capture.communicate(timeout=20)[0]
        except subprocess.TimeoutExpired:
            os.killpg(capture.pid, signal.SIGKILL)
            pytest.fail("the capture was still running twenty seconds after a station of eight ended")
    return reply, Path(cmds["out"])


def _times(path: Path) -> list[float]:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                                   "packet=pts_time", "-of", "csv=p=0", str(path)], text=True, timeout=30)
    return [float(line.split(",")[0]) for line in out.split()]


def _length(path: Path) -> float:
    """Seconds between the first packet and the end of the last, holes included."""
    stamps = _times(path)
    return stamps[-1] - stamps[0] + (stamps[-1] - stamps[-2])


def _holes(path: Path) -> list[float]:
    """Steps between packets that no audio fills, forwards or back."""
    stamps = _times(path)
    return [round(b - a, 2) for a, b in itertools.pairwise(stamps) if abs(b - a) > 0.2]


JUMPS = {
    "ahead": {3: 30},
    "far ahead": {3: 27 * 3600},
    "back": {3: -30},
    "twice": {3: 30, 5: -45},
    "after the first segment": {1: 30},
}


@pytest.mark.parametrize("name", JUMPS)
def test_a_jump_in_the_stations_clock_does_not_end_the_recording(
    tmp_path: Path, air: tuple[Path, str], name: str
) -> None:
    folder, base = air
    station = "jump-" + name.replace(" ", "-")
    sent = _station(folder, station, JUMPS[name])
    reply, out = _record(tmp_path, f"{base}/{station}/live.m3u8")
    assert "rc=0 bytes=" in reply, reply
    assert _hashes(out) == sent, f"{len(_hashes(out))} packets of the {len(sent)} the station sent"
    assert _holes(out) == []
    # A clock left standing shows as a file that ends where the jump was.
    assert _length(out) == pytest.approx(SEGMENTS, abs=0.5)
    header = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                      "-of", "csv=p=0", str(out)], text=True, timeout=30)
    assert float(header) == pytest.approx(SEGMENTS, abs=0.5)


@pytest.mark.parametrize("name", ["ahead", "back"])
def test_the_limit_of_a_recording_counts_what_was_heard_across_a_jump(
    tmp_path: Path, air: tuple[Path, str], name: str
) -> None:
    folder, base = air
    station = "limit-" + name
    _station(folder, station, JUMPS[name])
    started = time.monotonic()
    reply, out = _record(tmp_path, f"{base}/{station}/live.m3u8", seconds=5)
    assert "__REC_DONE__ rc=0 " in reply, reply
    assert time.monotonic() - started < 10
    assert _length(out) == pytest.approx(5, abs=0.5)
    assert _holes(out) == []


@pytest.mark.parametrize("seconds", [60, 5])
def test_a_codec_ffmpeg_cannot_time_is_recorded_across_a_jump(
    tmp_path: Path, air: tuple[Path, str], seconds: int
) -> None:
    # FFmpeg does not know how long an AC-3 frame lasts before decoding one:
    # after the jump every packet carries the same stamp, and the reader's own
    # limit is never reached.
    folder, base = air
    station = f"ac3-{seconds}"
    sent = _station(folder, station, {3: 30}, codec="ac3")
    reply, out = _record(tmp_path, f"{base}/{station}/live.m3u8", seconds=seconds)
    assert _holes(out) == []
    if seconds == 60:
        assert "rc=0 bytes=" in reply, reply
        assert _hashes(out) == sent
        assert _length(out) == pytest.approx(SEGMENTS, abs=0.5)
    else:
        assert "__REC_FULL__" in reply, reply
        assert _length(out) == pytest.approx(seconds, abs=2)


def test_the_clock_of_a_recording_keeps_time_after_a_jump(tmp_path: Path, air: tuple[Path, str]) -> None:
    # 1024 samples at 44.1 kHz are not a whole number of the station's ticks,
    # and stepping by the rounded number lost 1.4 s in an hour.
    folder, base = air
    _station(folder, "clock", {1: 30}, seconds=24)
    reply, out = _record(tmp_path, f"{base}/clock/live.m3u8")
    assert "rc=0 bytes=" in reply, reply
    stamps = _times(out)
    assert stamps[-1] - stamps[0] == pytest.approx((len(stamps) - 1) * 1024 / 44100, abs=0.004)


def test_a_station_without_a_jump_is_recorded_as_it_is(tmp_path: Path, air: tuple[Path, str]) -> None:
    folder, base = air
    sent = _station(folder, "plain", {})
    reply, out = _record(tmp_path, f"{base}/plain/live.m3u8")
    assert "rc=0 bytes=" in reply and "__REC_FULL__" not in reply, reply
    assert _hashes(out) == sent
    assert _holes(out) == []


def test_a_recording_that_reaches_its_limit_is_not_called_full(tmp_path: Path, air: tuple[Path, str]) -> None:
    # The mark is for the limit the reader could not see, not for every limit.
    folder, base = air
    _station(folder, "plain-limit", {})
    reply, out = _record(tmp_path, f"{base}/plain-limit/live.m3u8", seconds=5)
    assert "__REC_DONE__ rc=0 " in reply and "__REC_FULL__" not in reply, reply
    assert _length(out) == pytest.approx(5, abs=0.5)

# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the buffer writers for two Ogg stations with discontinuous timestamps."""

import http.server
import json
import os
import re
import select
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
STATION = "http://secure.live-streams.nl/flac.ogg"
needs_writer = pytest.mark.skipif(
    not Path(RUNNER).is_file() or not all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "curl")),
    reason="the writer needs Qt, FFmpeg and curl",
)


def _run(*args: str) -> str:
    return subprocess.run(args, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=30, check=True).stdout


def _packets(path: Path) -> tuple[int, float]:
    result = _run("ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                  "packet=pts_time,duration_time", "-of", "json", str(path))
    packets = [(float(p["pts_time"]), float(p["duration_time"])) for p in json.loads(result)["packets"] if "duration_time" in p]
    return len(packets), max(abs(b - a - duration) for (a, duration), (b, _) in pairwise(packets))


@pytest.fixture(scope="module")
def original(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two FLAC block sizes prevent packet count from standing in for elapsed samples."""
    if not Path(RUNNER).is_file() or not all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "curl")):
        pytest.skip("the writer needs Qt, FFmpeg and curl")
    folder = tmp_path_factory.mktemp("intense")
    for size in (512, 2048):
        _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=2", "-c:a", "flac",
             "-frame_size", str(size), str(folder / f"block-{size}.flac"))
    playlist = folder / "blocks.txt"
    # The first FLAC header advertises the maximum block size for the stream.
    # An announced ten seconds for two seconds of samples puts an eight-second gap at the join.
    playlist.write_text("file block-2048.flac\nduration 10\nfile block-512.flac\n", encoding="utf-8")
    path = folder / "station.ogg"
    _run("ffmpeg", "-v", "error", "-f", "concat", "-i", str(playlist), "-c:a", "copy",
         "-page_duration", "100000", str(path))
    count, gap = _packets(path)
    assert count > 12 and gap == pytest.approx(8, abs=0.01)
    return path


def _commands(tmp_path: Path, url: str, output: Path, window: int = 60, once: bool = False) -> tuple[str, str]:
    options = {"url": url, "dirPath": str(tmp_path), "cfgPath": str(tmp_path / "stream.cfg"), "outPath": str(output),
               "pidPath": str(tmp_path / "writer.pid"), "needKiB": 1, "windowSec": window, "seq": 1, "once": once}
    harness = tmp_path / "tst_clock.qml"
    harness.write_text(f'''import QtQuick
import QtTest
import "{UI}/TimeshiftLogic.js" as TS
TestCase {{
    name: "IntenseClock"
    function test_writer() {{
        const o = {json.dumps(options)}
        console.log("WRITER " + JSON.stringify([TS.buildBufferCommands(o).run,
                    TS.buildStopCommand(o.pidPath, o.outPath, o.cfgPath, o.seq)]))
    }}
}}''', encoding="utf-8")
    result = _run(RUNNER, "-input", str(harness))
    command = re.search(r'WRITER (\[.*\])', result)
    assert command is not None, result
    writer, stop = json.loads(command.group(1))
    return writer, stop


def _write_buffer(tmp_path: Path, original: Path, url: str, suffix: str, window: int = 60) -> Path:
    output = tmp_path / f"buffer.{suffix}"
    (tmp_path / "stream.cfg").write_text('url = "' + original.as_uri() + '"', encoding="utf-8")
    writer, _ = _commands(tmp_path, url, output, window)
    assert "__TS_EXIT__ rc=0" in _run("sh", "-c", writer)
    return output


def _ogg_pages(path: Path) -> list[bytes]:
    data = path.read_bytes()
    pages = []
    pos = 0
    while pos < len(data):
        assert data[pos:pos + 5] == b"OggS\x00"
        segments = data[pos + 26]
        length = sum(data[pos + 27:pos + 27 + segments])
        end = pos + 27 + segments + length
        pages.append(data[pos:end])
        pos = end
    assert pos == len(data)
    return pages


def _chains(path: Path) -> list[bytes]:
    pages = _ogg_pages(path)
    starts = [i for i, page in enumerate(pages) if page[5] & 2]
    return [b"".join(pages[begin:end]) for begin, end in pairwise([*starts, len(pages)])]


@needs_writer
@pytest.mark.parametrize("url", ["https://example.test/radio", STATION])
def test_flac_chains_keep_their_own_format_and_frames(tmp_path: Path, url: str) -> None:
    """An announcer and the following music can use different lossless formats."""
    originals = []
    for rate, fmt in ((44100, "s16"), (96000, "s32")):
        part = tmp_path / f"{rate}.ogg"
        _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=733:sample_rate={rate}:duration=2",
             "-ac", "2", "-c:a", "flac", "-sample_fmt", fmt, str(part))
        originals.append(part)
    joined = tmp_path / "broadcast.ogg"
    joined.write_bytes(b"".join(p.read_bytes() for p in originals))
    parts = _chains(_write_buffer(tmp_path, joined, url, "ogg"))
    assert len(parts) == 2, "The next Ogg/FLAC format needs its own identification page"
    for part, original in zip(parts, originals, strict=True):
        saved = tmp_path / f"captured-{original.name}"
        saved.write_bytes(part)
        for field in ("sample_rate", "bits_per_raw_sample"):
            args = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", f"stream={field}", "-of", "csv=p=0"]
            assert _run(*args, str(saved)) == _run(*args, str(original))
        args = ["ffmpeg", "-v", "error", "-xerror", "-i"]
        checksums = [_run(*args, str(p), "-c:a", "pcm_s32le", "-f", "hash", "-hash", "sha256", "-")
                     for p in (original, saved)]
        assert checksums[0] == checksums[1]


def test_writer_reports_multiple_flac_chains_once_without_a_relay_client(tmp_path: Path, original: Path) -> None:
    first = original.read_bytes()
    others = []
    for size in (512, 2048):
        file = tmp_path / f"next-{size}.ogg"
        _run("ffmpeg", "-v", "error", "-i", str(original.parent / f"block-{size}.flac"), "-c:a", "copy", str(file))
        others.append(file.read_bytes())
    output = tmp_path / "buffer.ogg"
    cmd, stop = _commands(tmp_path, "https://example.test/live", output)
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(4)
        (tmp_path / "stream.cfg").write_text(f'url = "http://127.0.0.1:{server.getsockname()[1]}/"')
        with subprocess.Popen(["sh", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as capture:
            try:
                assert capture.stdout is not None
                conn, _ = server.accept()
                with conn:
                    conn.recv(4096)
                    conn.sendall(b"HTTP/1.0 200 OK\r\n\r\n" + first + others[0][:78])
                    until = time.monotonic() + 2
                    while not (output.exists() and output.stat().st_size >= len(first)) and time.monotonic() < until:
                        time.sleep(0.01)
                    assert output.read_bytes() == first
                    assert not select.select([capture.stdout], [], [], 0)[0], "The next header is incomplete"
                    conn.sendall(others[0][78:79])
                    assert select.select([capture.stdout], [], [], 2)[0], "The writer never announced the second chain"
                    assert capture.stdout.readline() == b"__TS_FLAC_CHAINS__\n"
                    assert output.read_bytes() == first + others[0][:79]
                    conn.sendall(others[0][79:] + others[1])
                rest, _ = capture.communicate(timeout=3)
                assert b"__TS_FLAC_CHAINS__" not in rest
                assert b"__TS_EXIT__ rc=0" in rest
                assert output.read_bytes() == first + b"".join(others)
            finally:
                if capture.poll() is None:
                    _run("sh", "-c", stop)


@pytest.mark.parametrize("source", ["single", "damaged", "native"])
def test_writer_only_reports_a_valid_second_ogg_flac_header(tmp_path: Path, original: Path, source: str) -> None:
    data = original.read_bytes()
    if source == "damaged":
        header = bytearray(data[:79])
        header[22] ^= 1
        data += header
    elif source == "native":
        data = (original.parent / "block-2048.flac").read_bytes()
    station = tmp_path / "station"
    station.write_bytes(data)
    (tmp_path / "stream.cfg").write_text(f'url = "{station.as_uri()}"')
    cmd, _ = _commands(tmp_path, "https://example.test/live", tmp_path / "buffer.ogg")
    stdout = _run("sh", "-c", cmd)
    assert "__TS_FLAC_CHAINS__" not in stdout
    assert "__TS_EXIT__" in stdout


def test_writer_only_reports_a_chain_after_its_last_header_byte_reaches_disk(tmp_path: Path, original: Path) -> None:
    first = original.read_bytes()
    station = tmp_path / "two.ogg"
    station.write_bytes(first + first[:79])
    (tmp_path / "stream.cfg").write_text(f'url = "{station.as_uri()}"')
    output = tmp_path / "buffer.ogg"
    cmd, _ = _commands(tmp_path, "https://example.test/live", output)
    stdout = _run("prlimit", f"--fsize={len(first) + 78}", "--", "sh", "-c", cmd)
    assert "__TS_FLAC_CHAINS__" not in stdout
    assert output.read_bytes() == first


@contextmanager
def _limited_station(replies: list[tuple[int, str]], body: bytes) -> Iterator[tuple[str, list[float]]]:
    calls: list[float] = []

    class Station(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            code, reason = replies[min(len(calls), len(replies) - 1)]
            calls.append(time.monotonic())
            self.send_response(code, reason)
            # A header from a previous hop is not this response's status.
            self.send_header("X-Previous", "HTTP/1.1 403 Too many clients connected")
            if code == 200:
                self.send_header("X-Padding", "p" * 68000)
            self.end_headers()
            if code == 200:
                self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Station) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/live", calls
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize(("replies", "calls_expected", "busy"), [
    ([(403, "Too many clients connected"), (200, "OK")], 2, False),
    ([(403, "Too many clients connected"), (403, "Too many clients connected"), (200, "OK")], 3, False),
    ([(403, "Too many clients connected")], 3, True),
    ([(403, "Forbidden")], 1, False),
    ([(404, "Too many clients connected")], 1, False),
    ([(403, "Too many clients connected"), (403, "Forbidden")], 2, False),
])
def test_ogg_writer_recovers_only_from_an_explicit_listener_limit(
    tmp_path: Path, original: Path, replies: list[tuple[int, str]], calls_expected: int, busy: bool,
) -> None:
    output = tmp_path / "buffer.ogg"
    body = original.read_bytes()
    with _limited_station(replies, body) as (url, calls):
        (tmp_path / "stream.cfg").write_text(f'url = "{url}"')
        cmd, _ = _commands(tmp_path, url, output)
        answer = _run("sh", "-c", cmd)
    assert len(calls) == calls_expected
    assert answer.splitlines().count("__TS_STATION_BUSY__") == int(busy)
    if replies[-1][0] == 200:
        assert "__TS_EXIT__ rc=0" in answer
        assert output.read_bytes() == body
    else:
        assert "bytes=0" in answer
    for delay, (prior, later) in zip((1, 3), pairwise(calls), strict=False):
        assert later - prior >= delay - 0.05


def test_stop_during_listener_limit_cancels_the_retry(tmp_path: Path, original: Path) -> None:
    output = tmp_path / "buffer.ogg"
    with _limited_station([(403, "Too many clients connected"), (200, "OK")], original.read_bytes()) as (url, calls):
        (tmp_path / "stream.cfg").write_text(f'url = "{url}"')
        cmd, stop = _commands(tmp_path, url, output)
        with subprocess.Popen(["sh", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as writer:
            until = time.monotonic() + 3
            while not calls and time.monotonic() < until:
                time.sleep(0.01)
            assert len(calls) == 1
            _run("sh", "-c", stop)
            writer.communicate(timeout=2)
        time.sleep(1.1)
        assert len(calls) == 1
        assert not output.exists()


@pytest.mark.parametrize(("code", "reason"), [(503, "Service Unavailable"), (404, "Not Found")])
def test_the_first_writer_asks_a_refusing_station_once(tmp_path: Path, original: Path, code: int, reason: str) -> None:
    # curl asked again after every two seconds of a 503 and the tap held the
    # player all the while: sixty requests and two minutes before the direct road.
    output = tmp_path / "buffer.ogg"
    with _limited_station([(code, reason)], original.read_bytes()) as (url, calls):
        (tmp_path / "stream.cfg").write_text(f'url = "{url}"')
        cmd, stop = _commands(tmp_path, url, output, once=True)
        with subprocess.Popen(["sh", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as writer:
            try:
                answer, _ = writer.communicate(timeout=6)
            except subprocess.TimeoutExpired:
                _run("sh", "-c", stop)
                answer, _ = writer.communicate(timeout=5)
    assert len(calls) == 1
    assert answer.splitlines().count("__TS_NO_ANSWER__") == 1
    assert "bytes=0" in answer


@needs_writer
def test_the_vorbis_mounts_first_writer_asks_a_refusing_station_once(tmp_path: Path, original: Path) -> None:
    output = tmp_path / "buffer.ogg"
    with _limited_station([(503, "Service Unavailable")], original.read_bytes()) as (url, calls):
        (tmp_path / "stream.cfg").write_text(f'url = "{url}"')
        cmd, stop = _commands(tmp_path, "https://ogg.theradio.cc/", output, once=True)
        with subprocess.Popen(["sh", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as writer:
            try:
                answer, _ = writer.communicate(timeout=6)
            except subprocess.TimeoutExpired:
                _run("sh", "-c", stop)
                answer, _ = writer.communicate(timeout=5)
    assert len(calls) == 1
    assert "bytes=0" in answer


@needs_writer
def test_flac_window_counts_samples_across_two_clocks(tmp_path: Path) -> None:
    intro, music = tmp_path / "intro.ogg", tmp_path / "music.ogg"
    for path, rate, seconds in ((intro, 44100, 3), (music, 96000, 62)):
        _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=sample_rate={rate}:duration={seconds}",
             "-c:a", "flac", "-frame_size", "512", str(path))
    joined = tmp_path / "broadcast.ogg"
    joined.write_bytes(intro.read_bytes() + music.read_bytes())
    parts = _chains(_write_buffer(tmp_path, joined, "https://example.test/stream", "ogg"))
    assert parts[0] == intro.read_bytes()
    clip = tmp_path / "last.ogg"
    clip.write_bytes(parts[1])
    args = ["ffmpeg", "-v", "error", "-xerror", "-i"]
    original, captured = [subprocess.check_output([*args, p, "-f", "s16le", "-"], timeout=5) for p in (music, clip)]
    # Keep the whole frame containing the 60th second, then close the file.
    assert 57 * 96000 <= len(captured) // 2 < 57 * 96000 + 512
    assert captured == original[:len(captured)]


def test_non_ogg_flac_in_an_ogg_buffer_still_remuxes(tmp_path: Path, original: Path) -> None:
    native = original.parent / "block-2048.flac"
    saved = _write_buffer(tmp_path, native, "https://example.test/live.ogg", "ogg")
    assert saved.read_bytes().startswith(b"OggS")
    assert _run("ffmpeg", "-v", "error", "-i", str(native), "-f", "hash", "-") == _run(
        "ffmpeg", "-v", "error", "-xerror", "-i", str(saved), "-f", "hash", "-")


@pytest.mark.parametrize("extra", [b"", b"OggS\x00"])
def test_station_ending_before_its_first_flac_frame_reports_zero_audio(
    tmp_path: Path, original: Path, extra: bytes,
) -> None:
    source = tmp_path / "lost.ogg"
    source.write_bytes(b"".join(_ogg_pages(original)[:2]) + extra)
    (tmp_path / "stream.cfg").write_text('url = "' + source.as_uri() + '"')
    out = tmp_path / "buffer.ogg"
    writer, _ = _commands(tmp_path, "https://example.test/live", out)
    assert "bytes=0" in _run("sh", "-c", writer)


def test_mid_song_entry_keeps_the_station_clock_after_the_join(tmp_path: Path, original: Path) -> None:
    # Icecast repeats the two header pages, then joins the song in progress.
    pages = _ogg_pages(original)
    joined = tmp_path / "joined.ogg"
    joined.write_bytes(b"".join([*pages[:2], *pages[6:]]))
    output = _write_buffer(tmp_path, joined, "https://example.test/live", "ogg")
    saved = _ogg_pages(output)
    assert saved[:2] == pages[:2]
    assert all(int.from_bytes(page[18:22], "little") == i for i, page in enumerate(saved))
    before = int.from_bytes(pages[5][6:14], "little")
    assert int.from_bytes(saved[2][6:14], "little") == int.from_bytes(pages[6][6:14], "little") - before
    assert _packets(output)[1] == pytest.approx(8, abs=0.01)


def test_flac_publishes_fragmented_header_before_station_sends_audio(tmp_path: Path, original: Path) -> None:
    output = tmp_path / "buffer.ogg"
    cfg = tmp_path / "stream.cfg"
    writer, stop = _commands(tmp_path, "https://example.test/live", output)
    head = original.read_bytes()[:79]
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(4)
        cfg.write_text(f'url = "http://127.0.0.1:{server.getsockname()[1]}/"')
        with subprocess.Popen(["sh", "-c", writer], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as capture:
            try:
                conn, _ = server.accept()
                with conn:
                    conn.sendall(b"HTTP/1.0 200 OK\r\n\r\n" + head[:15])
                    time.sleep(0.05)
                    conn.sendall(head[15:])
                    deadline = time.monotonic() + 1
                    while not (output.exists() and output.stat().st_size) and time.monotonic() < deadline:
                        time.sleep(0.01)
                    assert output.read_bytes() == head
                    _run("sh", "-c", stop)
                    stdout, _ = capture.communicate(timeout=2)
                    assert b"__TS_EXIT__" in stdout
                    assert not output.exists() and not cfg.exists()
            finally:
                if capture.poll() is None:
                    _run("sh", "-c", stop)


@pytest.mark.slow
@pytest.mark.parametrize(("url", "suffix", "continuous"), [
    (STATION, "ogg", True), (STATION.replace("http:", "https:"), "ogg", True),
    (STATION + "?other=1", "ogg", False), (STATION.replace("secure.", "other."), "ogg", False),
    (STATION.replace(".nl/", ".nl:9000/"), "ogg", False), (STATION + "#other", "ogg", False),
    (STATION.replace("flac.ogg", "other.ogg"), "ogg", False), (STATION, "mka", False),
])
def test_the_single_file_writer_preserves_the_music_and_corrects_the_intense_join(
    tmp_path: Path, original: Path, url: str, suffix: str, continuous: bool,
) -> None:
    """Run the QML writer with a local stream carrying a known gap and compare its decoded samples."""
    output = _write_buffer(tmp_path, original, url, suffix)
    written, remaining_gap = _packets(output)
    assert written == _packets(original)[0]
    assert remaining_gap == pytest.approx(0 if continuous else 8, abs=0.01)
    decoded = [_run("ffmpeg", "-v", "error", "-xerror", "-i", str(p), "-map", "0:a:0", "-f", "hash", "-hash", "sha256", "-")
               for p in (original, output)]
    assert decoded[0] == decoded[1]


@pytest.fixture(scope="module")
def vorbis_gap(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not Path(RUNNER).is_file() or not all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "curl")):
        pytest.skip("the writer needs Qt, FFmpeg and curl")
    folder = tmp_path_factory.mktemp("vorbis")
    tone = folder / "tone.ogg"
    station = folder / "station.ogg"
    # Repeated transients make the encoder use short and long blocks.
    signal = r"aevalsrc=sin(2*PI*330*t)*0.1+lt(mod(t\,0.25)\,0.02)*sin(2*PI*2200*t)*0.7:s=44100:d=64"
    _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", signal,
         "-c:a", "libvorbis", str(tone))
    _run("ffmpeg", "-v", "error", "-i", str(tone), "-c:a", "copy", "-bsf:a",
         r"setts=ts=PTS+gte(N\,20)*7.36/TB", "-page_duration", "100000", str(station))
    assert _packets(station)[1] == pytest.approx(7.36, abs=0.001)
    return station


@pytest.mark.parametrize(("window", "url"), [(90, "https://ogg.theradio.cc"), (60, "https://ogg.theradio.cc/")])
def test_the_vorbis_buffer_keeps_all_audio_inside_its_window(
    tmp_path: Path, vorbis_gap: Path, window: int, url: str,
) -> None:
    """A 7.36 s clock jump must not silence the join or spend a 60 s buffer early."""
    output = _write_buffer(tmp_path, vorbis_gap, url, "ogg", window)
    _, gap = _packets(output)
    assert gap < 0.000002, "The Vorbis page adds a pause to contiguous samples"
    source, captured = [subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", f, "-map", "0:a:0", "-f", "f32le", "-"], timeout=30,
    ) for f in (vorbis_gap, output)]
    if window == 60:
        # A stream copy closes at the last whole Vorbis packet.
        assert len(captured) / (44100 * 4) == pytest.approx(60, abs=1024 / 44100)
    else:
        assert len(captured) == len(source)
    assert captured == source[:len(captured)]


def test_stop_ends_the_vorbis_writer_while_the_station_is_silent(tmp_path: Path, vorbis_gap: Path) -> None:
    output = tmp_path / "buffer.ogg"
    cfg = tmp_path / "stream.cfg"
    writer, stop = _commands(tmp_path, "https://ogg.theradio.cc/", output)
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(5)
        cfg.write_text(f'url = "http://127.0.0.1:{server.getsockname()[1]}/"')
        with subprocess.Popen(["sh", "-c", writer], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as capture:
            conn, _ = server.accept()
            with conn:
                conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: audio/ogg\r\n\r\n" + vorbis_gap.read_bytes()[:32768])
                deadline = time.monotonic() + 3
                while not (output.exists() and output.stat().st_size) and time.monotonic() < deadline:
                    time.sleep(0.02)
                assert output.exists() and output.stat().st_size
                _run("sh", "-c", stop)
                stdout, _ = capture.communicate(timeout=2)
    assert b"__TS_EXIT__" in stdout
    assert not cfg.exists() and not output.exists() and not (tmp_path / "writer.pid").exists()


def _fill_window_and_hold_connection(tmp_path: Path, station: str, body: bytes) -> Path:
    output = tmp_path / "buffer.ogg"
    cfg = tmp_path / "stream.cfg"
    writer, _ = _commands(tmp_path, station, output, 60)
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(5)
        cfg.write_text(f'url = "http://127.0.0.1:{server.getsockname()[1]}/"')
        with subprocess.Popen(["sh", "-c", writer], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as capture:
            conn, _ = server.accept()
            with conn:
                conn.settimeout(2)
                conn.recv(4096)
                # Supply more than one window but keep the live connection open.
                conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: audio/ogg\r\n\r\n" + body)
                try:
                    stdout, _ = capture.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    pytest.fail("The full buffer is still waiting for the station to send more data")
                assert conn.recv(1) == b""
    assert b"__TS_EXIT__ rc=0" in stdout
    assert not cfg.exists() and not (tmp_path / "writer.pid").exists()
    return output


def test_a_full_vorbis_window_releases_the_reader_while_the_station_is_silent(tmp_path: Path, vorbis_gap: Path) -> None:
    output = _fill_window_and_hold_connection(tmp_path, "https://ogg.theradio.cc/", vorbis_gap.read_bytes()[:-1024])
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", output, "-f", "f32le", "-"], timeout=10)
    assert len(pcm) / (44100 * 4) == pytest.approx(60, abs=1024 / 44100)


@needs_writer
@pytest.mark.parametrize("container", ["ogg", "flac"])
def test_full_flac_window_closes_a_silent_station(tmp_path: Path, container: str) -> None:
    source = tmp_path / f"source.{container}"
    _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", "62", "-c:a", "flac", str(source))
    output = _fill_window_and_hold_connection(tmp_path, "https://example.test/live", source.read_bytes())
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", output, "-f", "s16le", "-"], timeout=5)
    assert 60 * 44100 <= len(pcm) // 2 < 60 * 44100 + 4608


def _audio_seconds(data: bytes) -> float:
    """How much audio the whole pages of a Vorbis or Opus buffer hold."""
    rate = 48_000 if b"OpusHead" in data[:64] else 44_100
    pos = latest = 0
    while pos + 27 <= len(data) and pos + 27 + data[pos + 26] <= len(data):
        end = pos + 27 + data[pos + 26] + sum(data[pos + 27:pos + 27 + data[pos + 26]])
        if end > len(data):
            break
        latest = max(latest, int.from_bytes(data[pos + 6:pos + 14], "little", signed=True))
        pos = end
    return latest / rate


@needs_writer
@pytest.mark.parametrize(("codec", "url"), [
    ("libopus", "https://example.test/live"),
    ("libvorbis", "https://example.test/live"),
    ("libvorbis", "https://ogg.theradio.cc/"),
])
def test_the_first_half_second_of_vorbis_or_opus_is_in_the_buffer_as_it_arrives(
    tmp_path: Path, codec: str, url: str,
) -> None:
    """One-second pages, each held until the next, put a station's first audio
    two seconds behind the broadcast. 100 ms pages still held a tenth back."""
    source = tmp_path / "station.ogg"
    _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=0.7", "-c:a", codec,
         "-page_duration", "100000", str(source))
    output = tmp_path / "buffer.ogg"
    cfg = tmp_path / "stream.cfg"
    writer, stop = _commands(tmp_path, url, output)
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(5)
        cfg.write_text(f'url = "http://127.0.0.1:{server.getsockname()[1]}/"')
        with subprocess.Popen(["sh", "-c", writer], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as capture:
            try:
                conn, _ = server.accept()
                with conn:
                    conn.recv(4096)
                    conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: audio/ogg\r\n\r\n" + source.read_bytes())
                    deadline = time.monotonic() + 1.5
                    held = 0.0
                    while held < 0.62 and time.monotonic() < deadline:
                        time.sleep(0.02)
                        held = _audio_seconds(output.read_bytes()) if output.exists() else 0.0
                    assert held >= 0.62, f"{held:.2f} s of 0.7 s reached the buffer while the station held on"
            finally:
                _run("sh", "-c", stop)
                capture.communicate(timeout=5)


@needs_writer
@pytest.mark.parametrize(("name", "codec", "written"), [
    ("station.ogg", "flac", False), ("station.flac", "flac", False),
    ("station.ogg", "libvorbis", True), ("station.ogg", "libopus", True),
])
def test_only_flac_asks_the_writer_for_eight_mib_a_minute(tmp_path: Path, name: str, codec: str, written: bool) -> None:
    """The shell's check before the start allows for a compressed stream. A
    window of a billion seconds is more than any disk holds as FLAC."""
    source = tmp_path / name
    _run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", codec, str(source))
    output = tmp_path / "buffer.ogg"
    (tmp_path / "stream.cfg").write_text(f'url = "{source.as_uri()}"')
    writer, _ = _commands(tmp_path, "https://example.test/live", output, window=10**9)
    answer = _run("sh", "-c", writer)
    assert ("__TS_NOSPACE__" in answer) is not written
    assert output.exists() is written

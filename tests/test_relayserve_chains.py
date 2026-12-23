# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""One HTTP player per logical stream in a chained FLAC broadcast."""
import http.client
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest
import test_relayserve
from test_relayserve import Tap, _flac_audio


def _audio(rate: int, channels: int, sample: str, tone: int, duration: str = "6") -> bytes:
    if not shutil.which("ffmpeg"):
        pytest.skip("FLAC encoding and PCM verification require FFmpeg")
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f={tone}:r={rate}:d={duration}",
        "-ac", str(channels), "-c:a", "flac", "-sample_fmt", sample, "-f", "ogg", "pipe:1",
    ], timeout=20)


def _pcm(body: bytes) -> bytes:
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s32le", "pipe:1"
    ], input=body, timeout=20)


def _headers(reply: BinaryIO, status: int = 200) -> None:
    assert f" {status} ".encode() in reply.readline()
    while reply.readline().strip():
        pass


def _connect(tap: Tap, target: str) -> socket.socket:
    port = int(tap.port_file.read_text())
    sock = socket.create_connection(("127.0.0.1", port), timeout=3)
    sock.sendall(f"GET {target} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
    return sock


@pytest.mark.parametrize(("rate", "channels", "sample"), [
    (96000, 2, "s16"), (44100, 1, "s16"), (44100, 2, "s32"),
])
def test_changed_pcm_format_starts_a_new_complete_http_body(
        tmp_path: Path, rate: int, channels: int, sample: str) -> None:
    old = _audio(44100, 2, "s16", 300)
    new = _audio(rate, channels, sample, 1200)
    path = tmp_path / "buffer.ogg"
    path.write_bytes(old + new)
    tap = Tap(tmp_path)
    marker = tmp_path / "serve.port.next"
    try:
        with tap.sock.makefile("rb") as first:
            _headers(first)
            part = first.read(len(old))
            assert part == old
            assert first.read(1) == b"", "new-format bytes reached the old decoder"
            assert marker.read_text() == "[General]\nchain=1\nelapsedMs=6000\n"
            assert _pcm(part) == _pcm(old)
        for wrong in ("/", "/?chain=2"):
            with _connect(tap, wrong) as refused, refused.makefile("rb") as reply:
                _headers(reply, 404)
                assert reply.read() == b""
                assert marker.read_text() == "[General]\nchain=1\nelapsedMs=6000\n"
        with _connect(tap, "/?chain=1") as second, second.makefile("rb") as body:
            _headers(body)
            header = body.read(79)
            assert header == new[:79]
            part = header + body.read(len(new) - len(header))
            assert part == new
            assert _pcm(part) == _pcm(new)
            assert not marker.exists()
            with path.open("ab") as writer:
                writer.write(old)
            assert body.read(1) == b""
        assert marker.read_text() == "[General]\nchain=2\nelapsedMs=12000\n"
        path.unlink()
        assert tap.proc.wait(timeout=3) == 0
        assert not marker.exists()
    finally:
        tap.close()


def test_same_format_flac_chains_get_separate_decoders(tmp_path: Path) -> None:
    first, second = (_audio(96000, 2, "s32", tone) for tone in (440, 1200))
    (tmp_path / "buffer.ogg").write_bytes(first + second + first)
    tap = Tap(tmp_path, version="1.1")
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read(len(first)) == first
            assert response.read(1) == b"", "second chain reached the still-open decoder"
        conn = http.client.HTTPConnection("127.0.0.1", int(tap.port_file.read_text()), timeout=3)
        try:
            conn.request("GET", "/?chain=1")
            with conn.getresponse() as response:
                assert _pcm(response.read()) == _pcm(second)
        finally:
            conn.close()
    finally:
        tap.close()


def test_marker_counts_only_samples_after_joining_a_running_broadcast(tmp_path: Path) -> None:
    old = _flac_audio(16000, 5, offset=3600, bits=8)
    new = _audio(44100, 2, "s32", 1200)
    (tmp_path / "buffer.ogg").write_bytes(old + new)
    tap = Tap(tmp_path, version="1.1")
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read() == old
        assert (tmp_path / "serve.port.next").read_text() == "[General]\nchain=1\nelapsedMs=5000\n"
    finally:
        tap.close()


def test_missing_end_granule_does_not_invent_elapsed_time(tmp_path: Path) -> None:
    old, new = _audio(44100, 2, "s16", 300), _audio(96000, 2, "s16", 1200)
    end = old.rindex(b"OggS\x00\x04")
    (tmp_path / "buffer.ogg").write_bytes(old[:end] + new + old)
    tap = Tap(tmp_path, version="1.1")
    marker = tmp_path / "serve.port.next"
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read() == old[:end]
        assert marker.read_text() == "[General]\nchain=1\n"
        with _connect(tap, "/?chain=1") as conn, conn.makefile("rb") as body:
            _headers(body)
            assert body.read() == new
        assert marker.read_text() == "[General]\nchain=2\n"
    finally:
        tap.close()


def test_elapsed_time_keeps_fractional_milliseconds_across_mixed_rates(tmp_path: Path) -> None:
    first, second = (_audio(rate, 2, "s16", 440, "1.333333") for rate in (48000, 96000))
    (tmp_path / "buffer.ogg").write_bytes(first + second + first + second)
    tap = Tap(tmp_path, version="1.1")
    marker = tmp_path / "serve.port.next"
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read() == first
        assert "elapsedMs=1333\n" in marker.read_text()
        for chain, expected, elapsed in ((1, second, 2667), (2, first, 4000)):
            with _connect(tap, f"/?chain={chain}") as sock, sock.makefile("rb") as body:
                _headers(body)
                assert body.read() == expected
            assert f"elapsedMs={elapsed}\n" in marker.read_text()
    finally:
        tap.close()


def test_partial_new_identification_is_held_until_its_format_is_known(tmp_path: Path) -> None:
    old, new = _audio(44100, 2, "s16", 300), _audio(96000, 2, "s16", 1200)
    path = tmp_path / "buffer.ogg"
    path.write_bytes(old + new[:42])
    tap = Tap(tmp_path)
    try:
        with tap.sock.makefile("rb") as first:
            _headers(first)
            assert first.read(len(old)) == old
            # An already leaked partial new header would be returned ahead of EOF.
            with path.open("ab") as writer:
                writer.write(new[42:])
            assert first.read(1) == b""
        with _connect(tap, "/?chain=1") as sock, sock.makefile("rb") as body:
            _headers(body)
            assert body.read(len(new)) == new
    finally:
        tap.close()


@pytest.mark.parametrize("hls", [True, False], ids=["hls", "ordinary"])
def test_an_ordinary_tap_still_has_one_client(tmp_path: Path, hls: bool) -> None:
    (tmp_path / "buffer.ogg").write_bytes(b"x" * 600_000)
    tap = Tap(tmp_path, hls=hls)
    try:
        tap.first_body_byte_after(2.0)
        with pytest.raises(ConnectionRefusedError), _connect(tap, "/"):
            pytest.fail("a second player connected to a single-client byte tap")
    finally:
        tap.close()


def test_a_parked_flac_player_keeps_its_audio_until_the_next_format(tmp_path: Path) -> None:
    old, new = _flac_audio(192000, 6), _audio(44100, 2, "s16", 1200)
    (tmp_path / "buffer.ogg").write_bytes(old + new)
    tap = Tap(tmp_path)
    try:
        with tap.sock.makefile("rb") as first:
            _headers(first)
            assert first.read(100) == old[:100]
            time.sleep(1.2)  # let the send block on several MiB of unread audio
            assert first.read() == old[100:]
        with _connect(tap, "/?chain=1") as sock, sock.makefile("rb") as body:
            _headers(body)
            assert body.read(len(new)) == new
    finally:
        tap.close()


def test_http_11_ends_each_flac_body_with_a_complete_chunk(tmp_path: Path) -> None:
    old, new = _audio(44100, 2, "s16", 300), _audio(96000, 2, "s16", 1200)
    (tmp_path / "buffer.ogg").write_bytes(old + new + old)
    tap = Tap(tmp_path, version="1.1")
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.chunked, "an unknown-length raw EOF is an I/O error to FFmpeg"
            assert response.read() == old  # raises IncompleteRead if the final chunk is absent
        port = int(tap.port_file.read_text())
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            conn.request("GET", "/?chain=1")
            with conn.getresponse() as next_response:
                assert next_response.chunked
                assert next_response.read() == new
        finally:
            conn.close()
    finally:
        tap.close()


def test_ffmpeg_decodes_the_entire_http_body_without_a_premature_end(tmp_path: Path) -> None:
    old, new = _audio(44100, 2, "s16", 300), _audio(96000, 2, "s16", 1200)
    (tmp_path / "buffer.ogg").write_bytes(old + new + old)
    tap = Tap(tmp_path, version="1.1")
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read() == old
        url = f"http://127.0.0.1:{tap.port_file.read_text().strip()}/?chain=1"
        decoded = subprocess.run(["ffmpeg", "-v", "error", "-i", url, "-f", "s32le", "pipe:1"],
                                 capture_output=True, timeout=10, check=True)
        assert decoded.stderr == b""
        assert decoded.stdout == _pcm(new)
    finally:
        tap.close()


def test_the_last_flac_body_finishes_after_the_writer_exits(tmp_path: Path) -> None:
    first, second = (_audio(rate, 2, "s16", 440) for rate in (44100, 96000))
    path, writer = tmp_path / "buffer.ogg", tmp_path / "writer active.cfg"
    path.write_bytes(first)
    writer.touch()
    tap = Tap(tmp_path, version="1.1", writer=writer)
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read(len(first)) == first
            time.sleep(0.15)  # the first EOS is present, but the capture continues
            with path.open("ab") as output:
                output.write(second[:8192])
            assert response.read() == b""
        conn = http.client.HTTPConnection("127.0.0.1", int(tap.port_file.read_text()), timeout=2)
        try:
            conn.request("GET", "/?chain=1")
            with conn.getresponse() as response:
                assert response.read(8192) == second[:8192]
                with path.open("ab") as output:
                    output.write(second[8192:])
                writer.unlink()
                assert response.read() == second[8192:]  # includes the terminal HTTP chunk
            assert tap.proc.wait(timeout=2) == 0
        finally:
            conn.close()
    finally:
        tap.close()


def test_a_write_after_the_empty_read_is_still_delivered(tmp_path: Path, monkeypatch) -> None:
    data = _audio(44100, 2, "s16", 440)
    cut = data.rindex(b"OggS\x00\x04")
    path, writer = tmp_path / "buffer.ogg", tmp_path / "writer.cfg"
    path.write_bytes(data[:cut])
    writer.touch()
    tail = tmp_path / "last-page"
    tail.write_bytes(data[cut:])
    # Complete the real capture precisely between the relay's empty read and
    # its observation of the writer exit, independently of OS scheduling.
    program = test_relayserve.TAP
    wrapper = tmp_path / "final_write.py"
    wrapper.write_text(f"""import os, runpy, sys
from pathlib import Path
original = os.path.exists
def exists(path):
    if path == sys.argv[4] and original(path):
        with open(sys.argv[1], "ab") as output:
            output.write(Path({str(tail)!r}).read_bytes())
        os.unlink(path)
    return original(path)
os.path.exists = exists
sys.path.insert(0, {str(program.parent)!r})
runpy.run_path({str(program)!r}, run_name="__main__")
""")
    monkeypatch.setattr(test_relayserve, "TAP", wrapper)
    tap = Tap(tmp_path, version="1.1", writer=writer)
    try:
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read() == data
        assert not writer.exists()
        assert tap.proc.wait(timeout=2) == 0
    finally:
        tap.close()


# A player on pause reads nothing. A connection closed with sound still queued
# is kept by the kernel for some minutes and then dropped with it: a FLAC song
# paused near its end came back without its last seconds. These clients never
# read until told to, which leaves most of a song queued at the tap's end.

def _until(true: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not true():
        assert time.monotonic() < deadline, "waited %.0f s" % timeout
        time.sleep(0.05)


def _sockets(tap: Tap) -> int:
    """How many sockets the tap holds open: its listener and its players."""
    held = 0
    for fd in Path("/proc/%d/fd" % tap.proc.pid).iterdir():
        try:
            held += os.readlink(fd).startswith("socket:")
        except OSError:
            pass
    return held


def _queued(tap: Tap) -> int:
    """Bytes the player has yet to acknowledge, from the kernel's table."""
    ends = (":%04X" % tap.sock.getpeername()[1], ":%04X" % tap.sock.getsockname()[1])
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1].endswith(ends[0]) and fields[2].endswith(ends[1]):
            return int(fields[4].split(":")[0], 16)
    return 0


def _paused_at_the_end_of_a_song(tmp_path: Path) -> tuple[Tap, bytes, bytes]:
    old, new = _flac_audio(44100, 4), _flac_audio(44100, 1)
    (tmp_path / "buffer.ogg").write_bytes(old + new)
    tap = Tap(tmp_path)
    _until((tmp_path / "serve.port.next").exists)
    time.sleep(1.0)  # a connection closed at the boundary is gone by now
    return tap, old, new


def test_a_song_is_not_closed_before_the_player_has_all_of_it(tmp_path: Path) -> None:
    tap, old, new = _paused_at_the_end_of_a_song(tmp_path)
    try:
        assert _queued(tap), "the player's window took the whole song"
        assert _sockets(tap) == 2, "the tap let go of a song with %d bytes still on their way" % _queued(tap)
        with tap.sock.makefile("rb") as first:
            _headers(first)
            assert first.read() == old
        _until(lambda: _sockets(tap) == 1)  # heard out, so closed
        with _connect(tap, "/?chain=1") as second, second.makefile("rb") as body:
            _headers(body)
            assert body.read(len(new)) == new
    finally:
        tap.close()


def test_the_next_song_need_not_wait_for_the_last_to_be_heard(tmp_path: Path) -> None:
    tap, _old, new = _paused_at_the_end_of_a_song(tmp_path)
    try:
        with _connect(tap, "/?chain=1") as second, second.makefile("rb") as body:
            _headers(body)
            assert body.read(len(new)) == new
            assert _sockets(tap) == 2, "the tap kept a player that has moved on"
    finally:
        tap.close()


@pytest.mark.parametrize("gone", ["player", "buffer"])
def test_a_song_is_let_go_when_its_player_or_buffer_is_gone(tmp_path: Path, gone: str) -> None:
    tap, _old, _new = _paused_at_the_end_of_a_song(tmp_path)
    try:
        assert _sockets(tap) == 2
        if gone == "player":
            tap.sock.close()  # with sound unread, so the kernel answers with a reset
            _until(lambda: _sockets(tap) == 1)
        else:
            tap.buf.unlink()
            assert tap.proc.wait(timeout=3) == 0
    finally:
        tap.close()


def _paused_when_the_writer_ended(tmp_path: Path, version: str = "1.0") -> tuple[Tap, bytes]:
    song = _flac_audio(44100, 4)
    path, writer = tmp_path / "buffer.ogg", tmp_path / "writer.cfg"
    path.write_bytes(song)
    writer.touch()
    tap = Tap(tmp_path, version=version, writer=writer)
    _until(lambda: _queued(tap) > 0)
    writer.unlink()
    time.sleep(1.0)  # the tap has read to the end by now
    return tap, song


@pytest.mark.parametrize("version", ["1.0", "1.1"])
def test_the_last_song_is_held_until_the_player_has_it(tmp_path: Path, version: str) -> None:
    tap, song = _paused_when_the_writer_ended(tmp_path, version)
    try:
        assert tap.proc.poll() is None, "the tap left with %d bytes still on their way" % _queued(tap)
        with http.client.HTTPResponse(tap.sock) as response:
            response.begin()
            assert response.read() == song
        assert tap.proc.wait(timeout=3) == 0
    finally:
        tap.close()


@pytest.mark.parametrize("gone", ["player", "buffer"])
def test_the_tap_does_not_outlive_its_player_or_buffer(tmp_path: Path, gone: str) -> None:
    tap, _song = _paused_when_the_writer_ended(tmp_path)
    try:
        assert tap.proc.poll() is None
        if gone == "player":
            tap.sock.close()
        else:
            tap.buf.unlink()
        assert tap.proc.wait(timeout=3) == 0
    finally:
        tap.close()

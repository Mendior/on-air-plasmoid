# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The relay tap's contract, exercised for real — subprocess, socket, file.

No network: the "station" is a temp file written at a controlled pace,
which is all the tap ever sees anyway. The head-start behaviour these
tests pin was measured against a live 1 Mbps FLAC station first (a
modelled player starved once without the lead, never with it); the
bounds here are loose enough for a busy CI runner and tight enough that
losing the lead, or the release-at-enough-bytes gate, fails loudly.
"""

import os
import random
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TAP = ROOT / "package" / "contents" / "ui" / "relayserve.py"

_SRC = TAP.read_text(encoding="utf-8")
_LB = re.search(r"^LEAD_BYTES = (\d+) \* 1024", _SRC, re.MULTILINE)
_LS = re.search(r"^LEAD_SEC = ([\d.]+)", _SRC, re.MULTILINE)
assert _LB and _LS, "relayserve.py no longer declares LEAD_BYTES / LEAD_SEC the way this test reads them"
LEAD_BYTES = int(_LB.group(1)) * 1024
LEAD_SEC = float(_LS.group(1))


class Tap:
    """One tap run: process, port, connected socket, past the headers."""

    def __init__(self, tmp: Path, hls: bool = False, version: str = "1.0", writer: Path | None = None):
        self.buf = tmp / "buffer.ogg"
        self.port_file = tmp / "serve.port"
        self.proc = subprocess.Popen(
            [sys.executable, str(TAP), str(self.buf), str(self.port_file)] + (["hls"] if hls else [])
            + (["--writer-config", str(writer)] if writer else []),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if self.port_file.exists() and self.port_file.stat().st_size > 0:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("the tap never wrote its port file")
        self.sock = socket.create_connection(
            ("127.0.0.1", int(self.port_file.read_text())), timeout=10)
        self.sock.sendall(f"GET / HTTP/{version}\r\nHost: localhost\r\n\r\n".encode())

    def first_body_byte_after(self, timeout: float) -> float:
        """Seconds from now until a byte PAST the headers arrives."""
        self.sock.settimeout(timeout)
        t0 = time.monotonic()
        got = b""
        while True:
            part = self.sock.recv(65536)
            assert part, "relay closed before its first body byte"
            got += part
            head_end = got.find(b"\r\n\r\n")
            if head_end >= 0 and len(got) > head_end + 4:
                return time.monotonic() - t0

    def close(self):
        try:
            self.sock.close()
        finally:
            self.proc.terminate()
            self.proc.wait(timeout=5)


def test_a_buffer_already_holding_the_lead_streams_at_once(tmp_path):
    tmp_path.joinpath("buffer.ogg").write_bytes(b"x" * (LEAD_BYTES + 4096))
    tap = Tap(tmp_path)
    try:
        waited = tap.first_body_byte_after(5.0)
        # The byte gate must release without waiting out the clock —
        # this is the road every real station takes, because Icecast's
        # own connect burst usually covers the lead in under a second.
        assert waited < LEAD_SEC, (
            f"a buffer already past LEAD_BYTES still sat out the clock "
            f"({waited:.2f}s) — the early-release half of the gate is gone")
    finally:
        tap.close()


def _flac_audio(rate, seconds, offset=0, bits=16):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
    # Independent stereo samples at 16 significant bits give about 6 Mbit/s
    # of FLAC. The transport is 24-bit, 192 kHz stereo as on the live station.
    rng = random.Random(42)
    samples = rate * 2 * seconds
    pcm = bytearray(samples * 3)
    if bits == 16:
        pcm[1::3] = rng.randbytes(samples)
    pcm[2::3] = rng.randbytes(samples)
    return subprocess.check_output([
        ffmpeg, "-v", "error", "-f", "s24le", "-ar", str(rate), "-ac", "2",
        "-i", "pipe:0", "-c:a", "flac", "-frame_size", "4096",
        "-output_ts_offset", str(offset), "-f", "ogg", "pipe:1",
    ], input=pcm)


@pytest.mark.parametrize("offset", [0, 3600])
def test_a_fast_flac_stream_waits_for_playable_seconds(tmp_path, offset):
    data = _flac_audio(192000, 3, offset)
    assert len(data) > 2_000_000
    buf = tmp_path / "buffer.ogg"
    buf.write_bytes(data[:LEAD_BYTES])
    tap = Tap(tmp_path)
    try:
        with tap.sock.makefile("rb", buffering=0) as reply:
            while reply.readline().strip():
                pass
        tap.sock.settimeout(0.3)
        with pytest.raises(TimeoutError):
            tap.sock.recv(1)
        # Two seconds of this constant-rate FLAC is too little: the
        # player still paused during a single 1.2 s delivery gap.
        middle = len(data) * 71 // 100
        with buf.open("ab") as writer:
            writer.write(data[LEAD_BYTES:middle])
        with pytest.raises(TimeoutError):
            tap.sock.recv(1)
        with buf.open("ab") as writer:
            writer.write(data[middle:])
        tap.sock.settimeout(1)
        with tap.sock.makefile("rb") as body:
            assert body.read(len(data)) == data
    finally:
        tap.close()


@pytest.mark.parametrize(("rate", "bits"), [(44100, 16), (192000, 8)])
def test_other_flac_rates_still_start_at_the_existing_byte_limit(tmp_path, rate, bits):
    data = _flac_audio(rate, 5, bits=bits)
    assert len(data) > LEAD_BYTES
    (tmp_path / "buffer.ogg").write_bytes(data[:LEAD_BYTES])
    tap = Tap(tmp_path)
    try:
        assert tap.first_body_byte_after(2) < 1.1
    finally:
        tap.close()


def test_a_subsecond_flac_buffer_gets_time_to_cover_a_delivery_gap(tmp_path):
    data = _flac_audio(144000, 3)
    assert 4_500_000 < len(data) * 8 / 3 < 5_500_000
    buf = tmp_path / "buffer.ogg"
    buf.write_bytes(data[:LEAD_BYTES])
    tap = Tap(tmp_path)
    try:
        with tap.sock.makefile("rb", buffering=0) as reply:
            while reply.readline().strip():
                pass
        tap.sock.settimeout(0.25)
        with pytest.raises(TimeoutError):
            tap.sock.recv(1)
        with buf.open("ab") as writer:
            writer.write(data[LEAD_BYTES:len(data) * 2 // 3])
        tap.sock.settimeout(0.5)
        assert tap.sock.recv(4) == b"OggS"
    finally:
        tap.close()


def test_a_late_midrate_flac_does_not_pay_the_extra_wait(tmp_path):
    data = _flac_audio(144000, 3)
    tap = Tap(tmp_path)
    try:
        time.sleep(2.1)
        tap.buf.write_bytes(data[:LEAD_BYTES])
        assert tap.first_body_byte_after(1) < 0.4
    finally:
        tap.close()


@pytest.mark.parametrize("offset", [0, 3600])
def test_a_full_flac_burst_plays_without_waiting_for_more_bytes(tmp_path, offset):
    data = _flac_audio(16000, 8, offset, bits=8)
    assert len(data) < LEAD_BYTES
    (tmp_path / "buffer.ogg").write_bytes(data)
    tap = Tap(tmp_path)
    try:
        assert tap.first_body_byte_after(6.0) < 1.1
    finally:
        tap.close()


def test_a_flac_timestamp_jump_cannot_substitute_for_unreceived_audio(tmp_path):
    data = bytearray(_flac_audio(16000, 2, bits=8))
    offset = 0
    while offset < len(data):
        segments = data[offset + 26]
        body = offset + 27 + segments
        if int.from_bytes(data[offset + 6:offset + 14], "little"):
            data[offset + 6:offset + 14] = (16000 * (3600 + offset)).to_bytes(8, "little")
        offset = body + sum(data[offset + 27:body])
    (tmp_path / "buffer.ogg").write_bytes(data)
    tap = Tap(tmp_path)
    try:
        assert 1.1 <= tap.first_body_byte_after(6.5) < 6.2
    finally:
        tap.close()


def test_one_late_flac_page_is_too_little_to_start_playback(tmp_path):
    data = _flac_audio(16000, 7, bits=8)
    offset = 0
    pages = []
    while offset < len(data):
        table_end = offset + 27 + data[offset + 26]
        offset = table_end + sum(data[offset + 27:table_end])
        pages.append(offset)
    # The first audio page covers 1.024 s. Delivered alone, it looks
    # like a thin stream under the wall clock, as on ČRo D-dur.
    buf = tmp_path / "buffer.ogg"
    buf.write_bytes(data[:pages[2]])
    tap = Tap(tmp_path)
    try:
        with tap.sock.makefile("rb", buffering=0) as reply:
            while reply.readline().strip():
                pass
        tap.sock.settimeout(1.9)
        with pytest.raises(TimeoutError):
            tap.sock.recv(1)
        with buf.open("ab") as writer:
            writer.write(data[pages[2]:pages[4]])
        tap.sock.settimeout(0.8)
        assert tap.sock.recv(4) == b"OggS"
    finally:
        tap.close()


def test_a_fast_flac_capture_that_stops_growing_has_a_bounded_start(tmp_path):
    (tmp_path / "buffer.ogg").write_bytes(_flac_audio(192000, 2)[:LEAD_BYTES])
    tap = Tap(tmp_path)
    try:
        assert 1.2 < tap.first_body_byte_after(2.5) < 2.3
    finally:
        tap.close()


def test_a_slow_start_has_spent_its_extra_flac_wait(tmp_path):
    data = _flac_audio(192000, 2)
    tap = Tap(tmp_path)
    try:
        time.sleep(3.2)
        tap.buf.write_bytes(data[:LEAD_BYTES])
        assert tap.first_body_byte_after(0.8) < 0.6
    finally:
        tap.close()


def test_a_long_run_of_empty_flac_pages_keeps_the_original_byte_start(tmp_path):
    data = _flac_audio(192000, 2)
    pages = bytearray(data[:79])
    serial = data[14:18]
    seq = 1
    for _ in range(4096):
        # Each empty page has the same stream serial and the next sequence
        # number, but supplies no audio position for measuring the lead.
        pages += b"OggS\x00\x00" + bytes(8) + serial + seq.to_bytes(4, "little") + bytes(5)
        seq += 1
    offset = 79
    while len(pages) < LEAD_BYTES:
        head_end = offset + 27 + data[offset + 26]
        end = head_end + sum(data[offset + 27:head_end])
        pages += data[offset:offset + 18] + seq.to_bytes(4, "little") + data[offset + 22:end]
        offset = end
        seq += 1
    (tmp_path / "buffer.ogg").write_bytes(pages[:LEAD_BYTES])
    tap = Tap(tmp_path)
    try:
        assert tap.first_body_byte_after(0.65) < 0.5
    finally:
        tap.close()


@pytest.fixture(scope="module")
def vorbis_pages():
    """Five seconds of encoded audio, split at actual Ogg page boundaries."""
    if not shutil.which("ffmpeg"):
        pytest.skip("this fixture needs the relay writer's ffmpeg")
    data = subprocess.check_output([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=5",
        "-c:a", "libvorbis", "-f", "ogg", "pipe:1"])
    pages = []
    while data:
        assert data.startswith(b"OggS")
        table_end = 27 + data[26]
        end = table_end + sum(data[27:table_end])
        pages.append(data[:end])
        data = data[end:]
    return pages


def test_a_vorbis_burst_with_seconds_of_audio_needs_no_second_wait(tmp_path, vorbis_pages):
    tmp_path.joinpath("buffer.ogg").write_bytes(b"".join(vorbis_pages))
    tap = Tap(tmp_path)
    try:
        waited = tap.first_body_byte_after(5.0)
        assert waited < 1.1, f"five seconds of playable Vorbis waited an extra {waited:.2f}s"
    finally:
        tap.close()


def test_the_last_byte_of_a_growing_vorbis_page_completes_the_lead(tmp_path, vorbis_pages):
    # The third audio page makes the span two seconds. Its whole header
    # is already visible while its final packet is still being written.
    data = b"".join(vorbis_pages[:5])
    buf = tmp_path / "buffer.ogg"
    buf.write_bytes(data[:-1])
    tap = Tap(tmp_path)
    try:
        with tap.sock.makefile("rb", buffering=0) as reply:
            while reply.readline().strip():
                pass
        tap.sock.settimeout(0.3)
        with pytest.raises(TimeoutError):
            tap.sock.recv(1)
        with buf.open("ab") as writer:
            writer.write(data[-1:])
        tap.sock.settimeout(0.8)
        with tap.sock.makefile("rb") as body:
            assert body.read(len(data)) == data
    finally:
        tap.close()


@pytest.mark.parametrize("case", ["offset", "other-chain", "missing-page", "other-codec"])
def test_a_false_vorbis_lead_keeps_the_normal_start(tmp_path, vorbis_pages, case):
    head, setup, first, second, third = vorbis_pages[:5]
    if case == "offset":   # the first audio page starts well into a broadcast
        data = head + setup + first[:6] + (10_000_000).to_bytes(8, "little") + first[14:]
    elif case == "other-chain":
        foreign = bytes(octet ^ 255 for octet in third[14:18])
        data = head + setup + first + second + third[:14] + foreign + third[18:]
    elif case == "missing-page":
        data = head + setup + first + third
    else:                  # Ogg positions for another codec need its own clock
        data = head.replace(b"\x01vorbis", b"\x7fFLAC\x01\x00") + setup + first + second + third
    tmp_path.joinpath("buffer.ogg").write_bytes(data)
    tap = Tap(tmp_path)
    try:
        assert tap.first_body_byte_after(4.0) >= 1.1
    finally:
        tap.close()


def test_switching_station_does_not_reuse_the_old_vorbis_lead(tmp_path, vorbis_pages):
    old = tmp_path / "old"
    new = tmp_path / "new"
    old.mkdir()
    new.mkdir()
    (old / "buffer.ogg").write_bytes(b"".join(vorbis_pages))
    tap = Tap(old)
    try:
        assert tap.first_body_byte_after(3.0) < 1.1
        tap.buf.unlink()
        (new / "buffer.ogg").write_bytes(b"".join(vorbis_pages[:3]))
        next_tap = Tap(new)
        try:
            assert next_tap.first_body_byte_after(3.0) >= 1.1
            assert tap.proc.wait(timeout=2.0) == 0
        finally:
            next_tap.close()
    finally:
        tap.close()


def test_a_thin_stream_pays_the_clock_and_no_more(tmp_path):
    buf = tmp_path.joinpath("buffer.ogg")
    buf.write_bytes(b"")
    tap = Tap(tmp_path)
    try:
        # A genuinely THIN writer — roughly a 128 kbps stream's 16 KB/s.
        # The rate is what decides now, not the clock alone: a stream
        # this slow never starved, so it must still leave on the short
        # clock, while a fat one waits for its byte target (2026-08-11).
        t0 = time.monotonic()
        deadline = t0 + LEAD_SEC + 3.0
        first = None

        def feed():
            with open(buf, "ab") as f:
                f.write(b"y" * 1600)
                f.flush()

        tap.sock.settimeout(0.1)
        got = b""
        while time.monotonic() < deadline and first is None:
            feed()
            try:
                got += tap.sock.recv(65536)
            except TimeoutError:
                pass
            head_end = got.find(b"\r\n\r\n")
            if head_end >= 0 and len(got) > head_end + 4:
                first = time.monotonic() - t0
        assert first is not None, "no body byte ever arrived"
        # The whole point of the cap: a stream that cannot fill the byte
        # target must not be held longer than the clock. Floor is loose —
        # the process was already mid-wait when we started timing.
        assert first <= LEAD_SEC + 1.5, (
            f"a thin stream waited {first:.2f}s — the clock cap is not honoured")
    finally:
        tap.close()


def test_a_body_that_never_began_closes_within_seconds(tmp_path):
    """A writer dead at birth leaves a zero-byte file (a container ffmpeg
    refuses to mux, issue #11) - and the tap used to hold the player on
    200-OK headers with no bytes for the full 900 s idle cap: silence
    with a playing icon. An empty body now closes in ~10 s so the player
    gets an honest end of stream and the engine's recovery can wake.
    """
    buf = tmp_path.joinpath("buffer.ogg")   # the Tap fixture's own name
    buf.write_bytes(b"")
    tap = Tap(tmp_path)
    try:
        t0 = time.monotonic()
        tap.sock.settimeout(30.0)
        got = b""
        while time.monotonic() - t0 < 25.0:
            try:
                part = tap.sock.recv(65536)
            except TimeoutError:
                break
            if part == b"":
                break                      # honest close
            got += part
        took = time.monotonic() - t0
        head_end = got.find(b"\r\n\r\n")
        body = got[head_end + 4:] if head_end >= 0 else b""
        assert body == b"", "bytes appeared from a file nobody wrote"
        assert took < 20.0, (
            f"the tap held an empty body open for {took:.0f}s - the player "
            "sits in silence exactly that long")
    finally:
        tap.close()


def test_the_vanished_buffer_ends_the_tap(tmp_path):
    tmp_path.joinpath("buffer.ogg").write_bytes(b"x" * (LEAD_BYTES + 4096))
    tap = Tap(tmp_path)
    try:
        tap.first_body_byte_after(5.0)
        os.unlink(tap.buf)
        # The stop road only reaps by deleting the buffer — the tap has
        # to notice on its own and leave, or every torn-down arm would
        # strand a process until its 15-minute idle cap.
        try:
            tap.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pytest.fail("the tap outlived its deleted buffer")
    finally:
        tap.close()


@pytest.mark.parametrize("disarm", [False, True])
@pytest.mark.parametrize("hls", [True, False], ids=["hls", "ogg"])
def test_a_parked_tap_keeps_its_bytes_until_resume_or_stop(tmp_path, disarm, hls):
    # Several socket windows of distinct bytes. A paused player stops draining
    # its TCP socket while the writer keeps recording the broadcast.
    payload = bytes(range(241)) * 50000
    (tmp_path / "buffer.ogg").write_bytes(payload)
    tap = Tap(tmp_path, hls=hls)
    try:
        with tap.sock.makefile("rb") as stream:
            while stream.readline().strip():
                pass
            assert stream.read(100) == payload[:100]
            time.sleep(2.2)
            if disarm:
                tap.buf.unlink()
                assert tap.proc.wait(timeout=3) == 0
            else:
                assert stream.read(len(payload) - 100) == payload[100:]
    finally:
        tap.close()

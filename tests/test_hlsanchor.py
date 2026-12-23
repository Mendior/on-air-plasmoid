# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The HitMix clock follows the opening audio, including an older segment."""
import importlib
import io
import runpy
import shutil
import signal
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
START = 1767225600.125
BASE = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/"
NAMES = ["01891/seg256000-03780856.ts", "01891/seg256000-03780857.ts", "01891/seg256000-03780858.ts"]
MANIFEST = ("#EXTM3U\n#EXT-X-PROGRAM-DATE-TIME:2026-01-01T00:00:00.125Z\n"
            + "".join(f"#EXTINF:5.99467,\n{n}\n" for n in NAMES)).encode()


@pytest.fixture(scope="module")
def audio(tmp_path_factory):
    if not shutil.which("ffmpeg"):
        pytest.skip("the sample segments are encoded with FFmpeg")
    root = tmp_path_factory.mktemp("aac")
    raw = {}
    for n, frequency in zip(NAMES, (440, 523, 659), strict=True):
        path = root / n.split("/")[-1]
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f={frequency}:r=48000",
                        "-t", "0.65", "-c:a", "aac", "-b:a", "160k", "-f", "mpegts", str(path)], check=True)
        raw[n] = path.read_bytes()
    buffer = root / "buffer-3.mka"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(root / NAMES[1].split("/")[-1]),
                    "-map", "0:a:0", "-c", "copy", str(buffer)], check=True)
    return str(buffer), raw


@pytest.fixture
def station(monkeypatch, audio):
    monkeypatch.syspath_prepend(str(UI))
    module = importlib.import_module("hlsanchor")
    network = {"playlist-256000.m3u8": MANIFEST, **audio[1]}
    calls = []

    class Response(io.BytesIO):
        status = 200
        headers: dict[str, str]

    def read(_opener, req, **_options):
        assert req.full_url.startswith(BASE)
        name = req.full_url[len(BASE):]
        calls.append(name)
        body = network[name]
        if body is None:
            raise OSError("temporarily unavailable")
        if name.endswith("m3u8"):
            return Response(body)
        assert req.get_header("Range") == "bytes=0-8191"
        answer = Response(body[:8192])
        answer.status = 206
        answer.headers = {"Content-Range": f"bytes 0-8191/{len(body)}"}
        return answer

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", read)
    return module, network, calls


def test_first_packet_picks_the_segment_actually_played(station, audio):
    module, _, calls = station
    assert module.buffer_origin(audio[0]) == pytest.approx(START + 5.99467, abs=0.00001, rel=0)
    assert sorted(calls) == sorted(["playlist-256000.m3u8", *NAMES])


def test_live_buffer_keeps_the_same_station_clock(
    station, audio, tmp_path: Path
) -> None:
    module, _, _ = station
    buf = tmp_path / "buffer-8.nut"
    reader = ["ffmpeg", "-v", "error", "-f", "mpegts", "-i", "pipe:0"]
    subprocess.run(
        [*reader, "-map", "0:a:0", "-c", "copy", str(buf)],
        input=audio[1][NAMES[1]],
        check=True,
    )
    assert module.buffer_origin(str(buf)) == pytest.approx(
        START + 5.99467, abs=0.00001, rel=0
    )


def test_direct_clock_includes_the_end_of_the_last_segment(station):
    module, _, calls = station
    assert module.playlist_window() == pytest.approx((START, START + 3 * 5.99467, 5.99467), abs=0.00001, rel=0)
    assert calls == ["playlist-256000.m3u8"]


@pytest.mark.parametrize(("ending", "expected"), [
    ("", "10250"), ("#EXT-X-ENDLIST\n", ""), ("#EXT-X-GAP\n", ""),
    ("#EXT-X-START:TIME-OFFSET=-10\n", ""), ("#EXT-X-DISCONTINUITY\n", ""),
])
def test_preview_joins_the_same_opening_packet_without_waiting(station, monkeypatch, capsys, ending, expected):
    _, network, calls = station
    rows = "".join(f"#EXTINF:{duration},\n01891/seg256000-{number:08d}.ts\n"
                   for number, duration in enumerate([5.1, 5.15, 6.02, 6, 5.99], 3780856))
    network["playlist-256000.m3u8"] = ("#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:3780856\n"
        "#EXT-X-PROGRAM-DATE-TIME:2026-01-01T00:00:00.125Z\n" + rows + ending).encode()
    monkeypatch.setattr(sys, "argv", ["hlsanchor.py", "--preview-offset"])
    monkeypatch.setattr(signal, "signal", lambda *_args: None)
    monkeypatch.setattr(signal, "setitimer", lambda *_args: None)
    runpy.run_path(str(UI / "hlsanchor.py"), run_name="__main__")
    assert capsys.readouterr().out.strip() == expected
    assert calls == ["playlist-256000.m3u8"]


def test_preview_does_not_seek_over_an_unexplained_gap(station):
    module, network, _ = station
    playlist = MANIFEST.replace(NAMES[2].encode(), b"01891/seg256000-03780859.ts")
    network["playlist-256000.m3u8"] = playlist + b"#EXTINF:6,\n01891/seg256000-03780860.ts\n"
    assert module.preview_offset() == 0


def test_identical_openings_at_two_positions_have_no_origin(station, audio):
    module, network, _ = station
    network[NAMES[2]] = network[NAMES[1]]
    assert module.buffer_origin(audio[0]) is None


def test_missing_second_possible_match_cannot_confirm_the_first(station, audio):
    module, network, _ = station
    network[NAMES[2]] = None
    assert module.buffer_origin(audio[0]) is None


def test_segment_which_rolled_out_does_not_borrow_the_new_clock(station, audio):
    module, network, _ = station
    network[NAMES[1]] = network[NAMES[0]]
    assert module.buffer_origin(audio[0]) is None


def test_clock_margin_uses_the_longest_actual_duration(station):
    module, network, _ = station
    network["playlist-256000.m3u8"] = MANIFEST.replace(b"5.99467", b"6.5", 1)
    assert module.playlist_window() == pytest.approx((START, START + 6.5 + 2 * 5.99467, 6.5), abs=0.00001, rel=0)


def test_unrelated_or_vanished_buffer_never_opens_the_network(station, tmp_path):
    module, _, calls = station
    assert module.buffer_origin(str(tmp_path / "wrong.mka")) is None
    assert module.buffer_origin(str(tmp_path / "buffer-100.mka")) is None
    assert calls == []


@pytest.mark.parametrize("manifest", [
    MANIFEST.replace(b":2026-01-01T00:00:00.125Z", b":2026-01-01T00:00:00.125"),
    MANIFEST.replace(NAMES[0].encode(), b"https://example.com/segment.ts"),
    MANIFEST.replace(NAMES[1].encode(), b"../other/segment.ts"),
    MANIFEST.replace(b"#EXTINF:5.99467,", b"#EXTINF:nan,"),
    MANIFEST.replace(b"#EXTINF:5.99467,", b"#EXT-X-DISCONTINUITY\n#EXTINF:5.99467,"),
    MANIFEST + b"#" * 17000,
])
def test_incomplete_or_untrusted_playlist_never_fetches_segments(station, audio, manifest):
    module, network, calls = station
    network["playlist-256000.m3u8"] = manifest
    assert module.buffer_origin(audio[0]) is None
    assert calls == ["playlist-256000.m3u8"]

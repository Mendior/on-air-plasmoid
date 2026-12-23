# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The HLS writer takes a station's best quality and leaves the others alone."""

import http.server
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_hls_capture import RUNNER, UI, _commands, _shell

pytestmark = pytest.mark.slow

HELPER = UI / "hlsvariant.py"


def master(*variants: tuple[int, str]) -> str:
    return "#EXTM3U\n" + "".join(
        f'#EXT-X-STREAM-INF:BANDWIDTH={rate},CODECS="mp4a.40.2"\n{name}\n' for rate, name in variants
    )


class Station:
    """A local station with two qualities; every path asked for is kept."""

    def __init__(self, folder: Path) -> None:
        self.asked: list[str] = []
        self.held = threading.Event()
        self.release = threading.Event()
        station = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self) -> None:
                path = self.path.split("?")[0]
                station.asked.append(path)
                if path == "/silent.m3u8":
                    station.held.set()
                    station.release.wait(8)
                    self.close_connection = True
                    return
                super().do_GET()

        self.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), lambda *a: Handler(*a, directory=str(folder)))
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg", "timeout")):
        pytest.skip("the capture needs Qt, FFmpeg and GNU timeout")
    folder = tmp_path_factory.mktemp("qualities")
    for name, tone, rate in (("low", 440, "32k"), ("high", 880, "128k")):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={tone}:duration=4",
                        "-c:a", "aac", "-b:a", rate, "-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
                        "-hls_segment_filename", str(folder / f"{name}%d.ts"), str(folder / f"{name}.m3u8")],
                       check=True)
    # The worse one first, as CBC lists them.
    (folder / "master.m3u8").write_text(master((40000, "low.m3u8"), (140000, "high.m3u8")))
    (folder / "dead-best.m3u8").write_text(master((40000, "low.m3u8"), (140000, "gone.m3u8")))
    return folder


@pytest.fixture
def station(media: Path) -> Iterator[Station]:
    server = Station(media)
    try:
        yield server
    finally:
        server.release.set()
        server.server.shutdown()
        server.server.server_close()


@pytest.mark.parametrize("mode", ["buffer", "original"])
def test_the_best_of_two_qualities_is_the_one_captured(tmp_path: Path, station: Station, mode: str) -> None:
    cmds = _commands(tmp_path, station.base + "/master.m3u8", mode)
    _shell(cmds["write"])
    reply = _shell(cmds["run"])
    assert "rc=0 bytes=" in reply, reply
    assert "/high3.ts" in station.asked
    assert [path for path in station.asked if path.startswith("/low")] == []


def _handed_on(tmp_path: Path, station: Station, name: str) -> tuple[str, str]:
    """The writer's list as the station's row wrote it, and as the writer gets it."""
    cmds = _commands(tmp_path, f"{station.base}/{name}", "buffer")
    _shell(cmds["write"])
    written = Path(cmds["cfg"]).read_text()
    with open(cmds["cfg"], "rb") as listing:
        handed = subprocess.check_output([sys.executable, "-I", str(HELPER), "cat"], stdin=listing, timeout=15)
    return written, handed.decode()


def test_the_list_names_the_best_variant_and_keeps_its_options(tmp_path: Path, station: Station) -> None:
    written, handed = _handed_on(tmp_path, station, "master.m3u8")
    assert handed == written.replace("/master.m3u8", "/high.m3u8")


def test_a_dead_best_variant_gives_way_to_the_next(tmp_path: Path, station: Station) -> None:
    written, handed = _handed_on(tmp_path, station, "dead-best.m3u8")
    assert handed == written.replace("/dead-best.m3u8", "/low.m3u8")
    assert "/gone.m3u8" in station.asked


@pytest.mark.parametrize("name", ["low.m3u8", "missing.m3u8"])
def test_a_list_with_nothing_to_choose_is_handed_on_as_written(tmp_path: Path, station: Station, name: str) -> None:
    written, handed = _handed_on(tmp_path, station, name)
    assert handed == written


def test_a_silent_station_is_left_to_the_writer_within_seconds(tmp_path: Path, station: Station) -> None:
    before = time.monotonic()
    written, handed = _handed_on(tmp_path, station, "silent.m3u8")
    assert handed == written
    assert time.monotonic() - before < 7


def test_stop_ends_a_writer_still_choosing(tmp_path: Path, station: Station) -> None:
    cmds = _commands(tmp_path, station.base + "/silent.m3u8", "buffer")
    _shell(cmds["write"])
    with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE, text=True) as capture:
        assert station.held.wait(5)
        _shell(cmds["stop"])
        assert "__TS_EXIT__" in capture.communicate(timeout=2)[0]


def test_the_writer_finds_its_signals_as_a_shell_leaves_them(tmp_path: Path) -> None:
    status = subprocess.check_output([sys.executable, "-I", str(HELPER), "cat", "/proc/self/status"],
                                     input=b"", timeout=15).decode()
    line = re.search(r"SigIgn:\s*([0-9a-f]+)", status)
    assert line, status
    ignored = int(line[1], 16)
    for number in (13, 25):     # SIGPIPE, SIGXFSZ
        assert not ignored & (1 << (number - 1)), status


def test_without_python_the_writer_runs_on_the_list_as_it_is(tmp_path: Path) -> None:
    if not os.access(RUNNER, os.X_OK):
        pytest.skip("no Qt 6 qmltestrunner")
    listing = tmp_path / "url.cfg"
    listing.write_text("ffconcat version 1.0\nfile 'http://127.0.0.1:9/a.m3u8'\n")
    driver = tmp_path / "tst_reader.qml"
    driver.write_text(f'''import QtQuick
import QtTest
import "{UI}/RecLogic.js" as Rec
TestCase {{
    function test_reader() {{ console.log("READER " + JSON.stringify(Rec.captureInput(true, {json.dumps(str(listing))}))) }}
}}''')
    out = subprocess.check_output([RUNNER, "-input", str(driver)], stderr=subprocess.STDOUT, text=True,
                                  env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    line = re.search(r'READER (".*")', out)
    assert line, out
    command = json.loads(line[1])
    tools = tmp_path / "bin"
    tools.mkdir()
    for tool in ("sh", "cat"):
        (tools / tool).symlink_to(shutil.which(tool) or f"/bin/{tool}")
    (tools / "ffmpeg").write_text("#!/bin/sh\nexec cat\n")
    (tools / "ffmpeg").chmod(0o700)
    handed = subprocess.check_output([str(tools / "sh"), "-c", command], env={"PATH": str(tools)}, timeout=15)
    assert handed.decode() == listing.read_text()


MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=64000
low.m3u8
#EXT-X-STREAM-INF:PROGRAM-ID=1,BANDWIDTH=192000,CODECS="mp4a.40.2"
high.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=192000
spare.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=96000
https://other.example/mid.m3u8
"""


@pytest.mark.parametrize(("playlist", "expected"), [
    # Best first, equal ones as listed, each beside the list that named it.
    (MASTER, ["https://cdn.example/a/high.m3u8", "https://cdn.example/a/spare.m3u8",
              "https://other.example/mid.m3u8", "https://cdn.example/a/low.m3u8"]),
    (MASTER.replace("\n", "\r\n"), ["https://cdn.example/a/high.m3u8", "https://cdn.example/a/spare.m3u8",
                                    "https://other.example/mid.m3u8", "https://cdn.example/a/low.m3u8"]),
    ("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=64000\nonly.m3u8\n", []),
    ("#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6,\nseg1.ts\n", []),
    (MASTER.replace("BANDWIDTH", "AVERAGE-BANDWIDTH"), []),
    ("<html>not a playlist</html>", []),
    (master((64000, "low.m3u8"), (128000, "file:///etc/passwd")), ["https://cdn.example/a/low.m3u8"]),
    # Audio kept in a rendition of its own is FFmpeg's to join up.
    ('#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="hi",NAME="a",URI="audio.m3u8"\n'
     '#EXT-X-STREAM-INF:BANDWIDTH=64000,AUDIO="hi"\nlow.m3u8\n'
     '#EXT-X-STREAM-INF:BANDWIDTH=192000,AUDIO="hi"\nhigh.m3u8\n', []),
    # The best picture is not the best sound, and costs a hundred times as much.
    ('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360\nsd.m3u8\n'
     '#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080\nhd.m3u8\n', []),
    ('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=64000,CODECS="mp4a.40.2"\nsound.m3u8\n'
     '#EXT-X-STREAM-INF:BANDWIDTH=900000,CODECS="mp4a.40.2,avc1.42e00a"\nsd.m3u8\n', []),
    # A rendition that is the variant itself adds nothing to join.
    ('#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="hi",NAME="a",URI="high.m3u8"\n'
     '#EXT-X-STREAM-INF:BANDWIDTH=64000\nlow.m3u8\n'
     '#EXT-X-STREAM-INF:BANDWIDTH=192000,AUDIO="hi"\nhigh.m3u8\n',
     ["https://cdn.example/a/high.m3u8", "https://cdn.example/a/low.m3u8"]),
])
def test_the_variants_of_a_master_playlist(monkeypatch: pytest.MonkeyPatch, playlist: str, expected: list[str]) -> None:
    monkeypatch.syspath_prepend(str(UI))
    assert importlib.import_module("hlsvariant").variants(playlist, "https://cdn.example/a/live.m3u8?k=1") == expected

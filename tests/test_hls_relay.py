# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The relay of an HLS station, run against a station on 127.0.0.1.

The writer and tap commands are the ones the widget builds. Only the player is
replaced by a socket that counts what the tap hands it.
"""

import http.server
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_hls_capture import RUNNER
from test_relayserve import Tap

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
pytestmark = pytest.mark.slow

# How long a segment of the slow station takes to answer.
SLOW_SEC = 1.5


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg", "ffprobe", "timeout")):
        pytest.skip("the relay needs Qt, FFmpeg and GNU timeout")
    folder = tmp_path_factory.mktemp("station")
    for name, extra in (("ts", []), ("late", ["-output_ts_offset", "40000"]),
                        ("mp4", ["-hls_segment_type", "fmp4"])):
        (folder / name).mkdir()
        segment = "seg%d.m4s" if name == "mp4" else "seg%d.ts"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=21", "-c:a", "aac", *extra,
                        "-f", "hls", "-hls_time", "3", "-hls_list_size", "0",
                        "-hls_segment_filename", str(folder / name / segment), str(folder / name / "all.m3u8")],
                       check=True)
    return folder


@pytest.fixture(scope="module")
def station(media: Path) -> Iterator[str]:
    """/<how>/<set>/live.m3u8: a playlist of the set's segments, served the way `how` says."""
    release = threading.Event()

    class Station(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def send(self, body: bytes, length: int | None = None) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body) if length is None else length))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            how, _, rest = self.path.strip("/").partition("/")
            kind, _, name = rest.partition("/")
            if how == "silent":
                release.wait(60)
                self.close_connection = True
                return
            source = media / kind / ("all.m3u8" if name == "live.m3u8" else name)
            if (how == "nolist" and name == "live.m3u8") or (how == "nosegments" and name != "live.m3u8") \
                    or not source.is_file():
                self.send_error(404)
                return
            body = source.read_bytes()
            if name == "live.m3u8":
                # A live list carries no end tag; "ended" keeps the one ffmpeg wrote.
                if how != "ended":
                    body = body.replace(b"#EXT-X-ENDLIST\n", b"").replace(b"#EXT-X-PLAYLIST-TYPE:VOD\n", b"")
                self.send(body)
                return
            if how == "slow":
                time.sleep(SLOW_SEC)
            if how == "cut" and re.match(r"seg[14]\.", name):
                self.send(body[:len(body) // 2], len(body))
                self.close_connection = True
                return
            self.send(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Station)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        release.set()
        server.shutdown()
        thread.join()
        server.server_close()


def _commands(folder: Path, url: str) -> dict[str, str]:
    """The widget's own writer, tap and stop commands for an HLS station."""
    writer = {"url": url, "dirPath": str(folder), "cfgPath": str(folder / "url.cfg"),
              "outPath": str(folder / "buffer.nut"), "pidPath": str(folder / "writer.pid"),
              "windowSec": 120, "needKiB": 1, "seq": 7}
    tap = {"bufPath": writer["outPath"], "srvPidPath": str(folder / "serve.pid"),
           "portPath": str(folder / "serve.port"), "cfgPath": writer["cfgPath"],
           "scriptPath": str(UI / "relayserve.py"), "seq": 7, "hls": True}
    driver = folder / "tst_commands.qml"
    driver.write_text(f'''import QtQuick
import QtTest
import "{UI}/TimeshiftLogic.js" as TS
TestCase {{
    function test_commands() {{
        const w = {json.dumps(writer)}, t = {json.dumps(tap)}
        const c = TS.buildBufferCommands(w)
        console.log("HLS_COMMANDS " + JSON.stringify({{write: c.writeUrl, run: c.run, serve: TS.buildServeCommands(t).run,
            stop: TS.buildStopCommand(w.pidPath, w.outPath, w.cfgPath, w.seq, t.srvPidPath, t.portPath, true)}}))
    }}
}}''', encoding="utf-8")
    output = subprocess.check_output([RUNNER, "-input", str(driver)], stderr=subprocess.STDOUT, text=True,
                                     env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    line = re.search(r"HLS_COMMANDS (\{.*\})", output)
    assert line, output
    return json.loads(line[1])


class Relay:
    """The writer and the tap the widget would start, and the port the tap gave."""

    def __init__(self, folder: Path, url: str):
        self.commands = _commands(folder, url)
        ready = subprocess.check_output(["sh", "-c", self.commands["write"]], text=True, timeout=10)
        assert "__TS_URL_OK__" in ready
        self.started = time.monotonic()
        self.writer = subprocess.Popen(["sh", "-c", self.commands["run"]], stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        up = subprocess.check_output(["sh", "-c", self.commands["serve"]], text=True, timeout=15)
        port = re.search(r"port=(\d+)", up)
        assert port, up
        self.sock = socket.create_connection(("127.0.0.1", int(port[1])), timeout=10)
        self.sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
        self.sock.settimeout(0.1)
        self.head = b""
        self.body = bytearray()
        self.ended = False

    def read(self, seconds: float, until: int = 0) -> None:
        """Take what the tap sends for up to `seconds`, or until `until` body bytes are in."""
        deadline = time.monotonic() + seconds
        while not self.ended and time.monotonic() < deadline and not (until and len(self.body) >= until):
            try:
                part = self.sock.recv(65536)
            except TimeoutError:
                continue
            if not part:
                self.ended = True
            elif b"\r\n\r\n" in self.head:
                self.body += part
            else:
                self.head += part
                _head, found, rest = self.head.partition(b"\r\n\r\n")
                if found:
                    self.body += rest

    def audio(self) -> bytes:
        """The body with the chunked framing taken off."""
        out, raw = bytearray(), bytes(self.body)
        while raw:
            size, found, raw = raw.partition(b"\r\n")
            if not found or int(size, 16) == 0:
                break
            out += raw[:int(size, 16)]
            raw = raw[int(size, 16) + 2:]
        return bytes(out)

    def close(self) -> None:
        self.sock.close()
        subprocess.run(["sh", "-c", self.commands["stop"]], check=False, timeout=15)
        try:
            os.killpg(self.writer.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.writer.communicate(timeout=10)


def _codec(data: bytes) -> str:
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", "pipe:0"],
                          input=data, capture_output=True, timeout=15, check=False).stdout.decode().strip()


@pytest.mark.parametrize("path", ["ok/ts", "ok/late", "ok/mp4", "slow/ts", "cut/ts"],
                         ids=["clock from zero", "clock from 40000 s", "init segment", "slow segments", "cut segments"])
def test_the_relay_hands_over_audio_within_seconds(station: str, tmp_path: Path, path: str) -> None:
    relay = Relay(tmp_path, f"{station}/{path}/live.m3u8")
    try:
        relay.read(15, until=32 * 1024)
        waited = time.monotonic() - relay.started
        assert len(relay.body) >= 32 * 1024, f"{len(relay.body)} bytes in {waited:.1f} s"
        assert waited < 8, f"the first audio took {waited:.1f} s"
        assert _codec(relay.audio()) == "aac"
    finally:
        relay.close()


def test_a_playlist_with_an_end_tag_ends_the_body_once_it_is_played_out(station: str, tmp_path: Path) -> None:
    relay = Relay(tmp_path, f"{station}/ended/ts/live.m3u8")
    try:
        # The writer reads at playback speed past a head start, so the 21 s take a while.
        relay.read(40)
        assert relay.ended, "the tap held the body open after its writer had finished"
        assert bytes(relay.body).endswith(b"0\r\n\r\n")
        assert len(relay.audio()) == (tmp_path / "buffer.nut").stat().st_size
    finally:
        relay.close()


def test_a_playlist_that_is_not_there_ends_the_writer_at_once(station: str, tmp_path: Path) -> None:
    relay = Relay(tmp_path, f"{station}/nolist/ts/live.m3u8")
    try:
        said = relay.writer.communicate(timeout=10)[0]
        assert re.search(r"__TS_EXIT__ rc=\d+ bytes=0$", said.strip()), said
    finally:
        relay.close()


@pytest.mark.parametrize("how", ["silent", "nosegments"], ids=["silent server", "segments missing"])
def test_the_tap_waits_for_a_writer_that_is_still_trying(station: str, tmp_path: Path, how: str) -> None:
    # The writer has made no file yet. The widget's connect deadline and the
    # writer's own timeout decide what happens next, and the tap waits for them.
    relay = Relay(tmp_path, f"{station}/{how}/ts/live.m3u8")
    try:
        relay.read(12.5)
        assert not relay.body, "bytes from a station that sent no audio"
        assert not relay.ended, "the tap gave up on a writer still at work"
        assert relay.writer.poll() is None
    finally:
        relay.close()


def test_an_hls_body_ends_once_its_writer_is_gone(tmp_path: Path) -> None:
    # A station that closed leaves the writer gone and its config with it. The
    # direct player heard the end of the stream then, and so does the relay's.
    writer = tmp_path / "url.cfg"
    writer.touch()
    data = bytes(range(251)) * 400
    (tmp_path / "buffer.ogg").write_bytes(data)
    tap = Tap(tmp_path, hls=True, writer=writer)
    try:
        tap.sock.settimeout(5)
        with tap.sock.makefile("rb") as stream:
            while stream.readline().strip():
                pass
            assert stream.read(len(data)) == data
            time.sleep(0.2)
            assert tap.proc.poll() is None
            writer.unlink()
            assert stream.read() == b""
        assert tap.proc.wait(timeout=5) == 0
    finally:
        tap.close()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

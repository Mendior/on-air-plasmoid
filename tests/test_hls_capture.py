# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the recording and pause-buffer commands against an HTTP HLS station."""

import functools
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
import urllib.parse
from collections.abc import Iterator
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def segment_request() -> tuple[threading.Event, threading.Event]:
    return threading.Event(), threading.Event()


@pytest.fixture(scope="module")
def station(tmp_path_factory: pytest.TempPathFactory, segment_request: tuple[threading.Event, threading.Event]) -> Iterator[str]:
    if not all(shutil.which(t) for t in (RUNNER, "ffmpeg", "ffprobe", "timeout")):
        pytest.skip("the capture needs Qt, FFmpeg and GNU timeout")
    folder = tmp_path_factory.mktemp("hls")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=5",
                    "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
                    str(folder / "live.m3u8")], check=True)
    (folder / "slow.m3u8").write_text((folder / "live.m3u8").read_text().replace("live2.ts", "held.ts"))
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=48",
            "-c:a",
            "aac",
            "-f",
            "hls",
            "-hls_time",
            "3",
            "-hls_list_size",
            "0",
            str(folder / "steady.m3u8"),
        ],
        check=True,
    )
    class Station(http.server.SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            request = urllib.parse.urlsplit(self.path)
            if request.path == "/held.ts":
                segment_request[0].set()
                segment_request[1].wait(8)
                self.close_connection = True
                return
            if request.path == "/live.m3u8" and urllib.parse.parse_qs(request.query).get("station") != ["it's-radio"]:
                self.send_error(403)
                return
            super().do_GET()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Station, directory=folder))
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        key = folder / "station.key"
        key.write_bytes(os.urandom(16))
        key_info = folder / "key-info"
        key_info.write_text(f"{url}/station.key\n{key}\n")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=3",
                        "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
                        "-hls_key_info_file", str(key_info), str(folder / "encrypted.m3u8")], check=True)
        yield url + "/live.m3u8?station=it's-radio"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


class _Bunches(http.server.SimpleHTTPRequestHandler):
    """A station that puts out its segments two or three at a time and answers its list only then.

    RDS on 2026-12-22, four times as fast: a new list every nine seconds with
    six segments of four in it, sent at once to who asks in the first two
    seconds and to everybody else with the next one.
    """

    EVERY, OPEN, LISTED = 2.25, 0.45, 6
    asked: dict[str, list[int]]
    started: float

    def do_GET(self) -> None:
        reader, name = self.path.strip("/").split("/")
        if name.endswith(".ts"):
            self.asked.setdefault(reader, []).append(int(name[4:-3]))
            self.path = "/" + name
            super().do_GET()
            return
        age = (time.monotonic() - self.started) % self.EVERY
        if age > self.OPEN:
            time.sleep(self.EVERY - age + 0.02)
        newest = int((time.monotonic() - self.started) // self.EVERY * self.EVERY) + self.LISTED
        rows = "".join(f"#EXTINF:1.0,\nlive{n}.ts\n" for n in range(newest - self.LISTED, newest))
        body = (f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n"
                f"#EXT-X-MEDIA-SEQUENCE:{newest - self.LISTED}\n{rows}").encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.apple.mpegurl")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def test_nothing_is_lost_at_a_station_that_puts_its_list_out_in_bunches(tmp_path: Path) -> None:
    """A reader held to the playing clock fell off the end of such a list, and at RDS half a recording was missing."""
    if not all(shutil.which(tool) for tool in (RUNNER, "ffmpeg", "timeout")):
        pytest.skip("the capture needs Qt, FFmpeg and GNU timeout")
    air = tmp_path / "air"
    air.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=60", "-c:a", "aac", "-f", "hls",
                    "-hls_time", "1", "-hls_list_size", "0", str(air / "live.m3u8")], check=True)
    asked: dict[str, list[int]] = {}
    station = type("Station", (_Bunches,), {"asked": asked, "started": time.monotonic()})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(station, directory=air))
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    captures = {}
    try:
        for mode in ("original", "buffer"):
            folder = tmp_path / mode
            folder.mkdir()
            cmds = _commands(folder, f"http://127.0.0.1:{server.server_port}/{mode}/list.m3u8", mode)
            _shell(cmds["write"])
            captures[mode] = cmds, subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE)
        time.sleep(12)
    finally:
        for cmds, capture in captures.values():
            _shell(cmds["stop"])
            capture.communicate(timeout=5)
        server.shutdown()
        thread.join()
        server.server_close()
    for mode in captures:
        got = asked[mode]
        assert got == list(range(got[0], got[0] + len(got))), f"{mode}: segments were lost, it asked for {got}"
        assert len(got) > 10, f"{mode}: the reader fell behind, it asked for {got}"


def _commands(folder: Path, url: str, mode: str, seconds: int = 60, scheduled: bool = False) -> dict[str, str]:
    options = {"url": url, "dirPath": str(folder), "cfgPath": str(folder / "url.cfg"),
               "outPath": str(folder / "buffer.mka"), "pidPath": str(folder / "writer.pid"),
               "windowSec": 60, "needKiB": 1, "seq": 7}
    driver = folder / "tst_capture.qml"
    driver.write_text(f'''import QtQuick
import QtTest
import "{UI.as_uri()}"
import "{UI}/TimeshiftLogic.js" as TS
import "{UI}/LoudLogic.js" as Loud
TestCase {{
    id: tc
    property var sent: []
    function i18n(s) {{ return s }}
    Component {{ id: engine; RecordingEngine {{}} }}
    function test_commands() {{
        const path = {json.dumps(str(folder))}
        const url = {json.dumps(url)}
        const fmt = {json.dumps(mode)}
        const o = {json.dumps(options)}
        let commands
        if (fmt === "meter") {{
            commands = Loud.buildAsk({{url: url, urlPath: path + "/meter", scriptPath: "{UI}/loudness.py", seq: 1}})
        }} else if (fmt === "buffer") {{
            o.outPath = path + "/buffer." + TS.relayExtension(url)
            const c = TS.buildBufferCommands(o)
            commands = {{write:c.writeUrl, run:c.run, cfg:o.cfgPath, out:o.outPath, pid:o.pidPath,
                         stop:TS.buildStopCommand(o.pidPath, o.outPath, o.cfgPath, o.seq, "", "", true)}}
        }} else {{
            const app = {{exec:c => tc.sent.push(c), nextSeq:() => 1, notify:() => {{}},
                         _mprisId:"7", _mprisRunDir:path, downloadDirPath:path}}
            const e = engine.createObject(tc, {{app:app, cfg:{{recordFormat:fmt, recSchedules:"[]"}}}})
            e._recStart("Test Station", url, {seconds}, {json.dumps(scheduled)})
            e.handleExec(tc.sent[0], "__REC_URL_OK__", "", 0)
            e._recProbe()
            const probe = tc.sent.pop()
            e.recStop()
            commands = {{write:sent[0], run:sent[1], stop:sent[2], cfg:e._recUrlFile,
                         out:e._recFilePath, part:e._recPart, pid:e._recPidFile, probe:probe}}
            e.start()
            commands.clean = sent[sent.length - 1]
            e.handleExec(commands.clean, "", "", 0)
            commands.recover = sent[sent.length - 1]
        }}
        console.log("HLS_COMMANDS " + JSON.stringify(commands))
    }}
}}''', encoding="utf-8")
    output = subprocess.check_output([RUNNER, "-input", str(driver)], stderr=subprocess.STDOUT,
                                     env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, text=True)
    line = re.search(r"HLS_COMMANDS (\{.*\})", output)
    assert line, output
    return json.loads(line.group(1))


def _shell(command: str) -> str:
    return subprocess.check_output(["sh", "-c", command], stderr=subprocess.STDOUT, text=True, timeout=15)


def test_hls_loudness_requires_the_whole_window(tmp_path: Path, station: str) -> None:
    commands = _commands(tmp_path, station, "meter")
    for seconds in (2, 20):
        _shell(commands["write"])
        note = tmp_path / "meter"
        reading = subprocess.check_output(
            [sys.executable, str(UI / "loudness.py"), str(note), str(seconds), "hls"], text=True, timeout=15,
        ).strip()
        if seconds == 2:
            # A mono 440 Hz sine at one eighth of full scale is about -22 LUFS.
            assert reading and -23 < float(reading) < -21
        else:
            assert reading == "", "Five seconds of HLS cannot stand for twenty"
        assert not note.exists()


def test_the_hls_relay_serves_audio_while_the_first_segment_is_still_playing(tmp_path: Path, station: str) -> None:
    cmds = _commands(tmp_path, station.replace("live.m3u8", "steady.m3u8"), "buffer")
    _shell(cmds["write"])
    port = tmp_path / "port"
    with subprocess.Popen([sys.executable, str(UI / "relayserve.py"), cmds["out"], str(port), "hls"]) as tap:
        try:
            limit = time.monotonic() + 3
            while not port.exists():
                assert time.monotonic() < limit
                time.sleep(0.01)
            with socket.create_connection(("127.0.0.1", int(port.read_text())), timeout=1.3) as client:
                client.sendall(b"GET / HTTP/1.0\r\n\r\n")
                with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE) as writer:
                    try:
                        with client.makefile("rb") as body:
                            while body.readline().strip():
                                pass
                            opening = body.read(4096)
                            assert len(opening) == 4096
                            assert writer.poll() is None
                            _check_opening_audio(opening)
                    finally:
                        _shell(cmds["stop"])
                        writer.wait(timeout=5)
        finally:
            tap.terminate()


@pytest.mark.parametrize("legacy", [False, True])
def test_hls_buffer_reads_ahead_when_supported(
    tmp_path: Path, station: str, legacy: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep enough audio for a late segment without downloading the entire playlist."""
    cmds = _commands(tmp_path, station.replace("live.m3u8", "steady.m3u8"), "buffer")
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg
    if legacy:
        stub = tmp_path / "ffmpeg"
        stub.write_text(
            '#!/bin/sh\ncase " $* " in *" -readrate_"*) exit 8 ;; esac\n'
            'exec "$REAL_FFMPEG" "$@"\n'
        )
        stub.chmod(0o700)
        monkeypatch.setenv("REAL_FFMPEG", ffmpeg)
        monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    options = subprocess.check_output([ffmpeg, "-hide_banner", "-h", "full"])
    ahead = not legacy and all(
        name in options for name in (b"-readrate_initial_burst", b"-readrate_catchup")
    )
    _shell(cmds["write"])
    with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE) as writer:
        try:
            path = Path(cmds["out"])
            deadline = time.monotonic() + 4
            while not path.exists() or path.stat().st_size < 4096:
                assert writer.poll() is None and time.monotonic() < deadline
                time.sleep(0.02)
            time.sleep(0.5)
            packets = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "packet=pts_time",
                    "-of",
                    "csv=p=0",
                    "pipe:0",
                ],
                input=path.read_bytes(),
                timeout=3,
            )
            seconds = float(packets.splitlines()[-1])
            if ahead:
                assert 24 < seconds < 40
            else:
                assert 0 < seconds < 3
        finally:
            _shell(cmds["stop"])
            writer.wait(timeout=5)


def _check_opening_audio(opening: bytes) -> None:
    # A closed Matroska file could have the right AAC profile even when
    # the live player had already read a different one from its header.
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream=profile"]
    profile = subprocess.check_output(
        [*probe, "-of", "json", "pipe:0"], input=opening, timeout=3
    )
    assert json.loads(profile)["streams"][0]["profile"] == "LC"
    pcm = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "pipe:1"],
        input=opening,
        timeout=3,
    )
    assert len(pcm) >= 4096 and any(pcm)


@pytest.mark.parametrize(("mode", "codec"), [("original", "aac"), ("mp3", "mp3"), ("wav", "pcm_s16le"), ("buffer", "aac")])
def test_a_segmented_station_produces_a_playable_file(tmp_path: Path, station: str, mode: str, codec: str) -> None:
    cmds = _commands(tmp_path, station, mode)
    assert "station=" not in cmds["run"]
    _shell(cmds["write"])
    assert Path(cmds["cfg"]).stat().st_mode & 0o777 == 0o600
    reply = _shell(cmds["run"])
    assert "rc=0 bytes=" in reply, reply
    assert not Path(cmds["cfg"]).exists() and not Path(cmds["pid"]).exists()
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json", "-show_entries",
                                     "stream=codec_name:format=duration", cmds["out"]])
    attrs = json.loads(probe)
    assert attrs["streams"] == [{"codec_name": codec}]
    assert float(attrs["format"]["duration"]) == pytest.approx(5, abs=0.2)


def test_an_encrypted_stream_can_read_its_http_key(tmp_path: Path, station: str) -> None:
    cmds = _commands(tmp_path, station.replace("live.m3u8", "encrypted.m3u8"), "original")
    _shell(cmds["write"])
    assert "__REC_DONE__ rc=0" in _shell(cmds["run"])
    subprocess.run(["ffmpeg", "-xerror", "-v", "error", "-i", cmds["out"], "-f", "null", "-"], check=True)


def test_an_hls_recording_keeps_its_wall_clock_limit(tmp_path: Path, station: str) -> None:
    cmds = _commands(tmp_path, station.replace("live.m3u8", "steady.m3u8"), "original")
    _shell(cmds["write"])
    cap = "timeout --foreground --signal=TERM --kill-after=1 360 "
    assert cap in cmds["run"]
    assert "__REC_DONE__ rc=124" in _shell(cmds["run"].replace(cap, cap.replace("360", "1"), 1))
    assert not Path(cmds["cfg"]).exists() and not Path(cmds["pid"]).exists()


@pytest.mark.parametrize("mode", ["original", "buffer"])
@pytest.mark.parametrize("playing", [False, True])
def test_stop_reaps_the_hls_reader(tmp_path: Path, station: str, mode: str, playing: bool) -> None:
    cmds = _commands(tmp_path, station.replace("live.m3u8", "steady.m3u8"), mode)
    _shell(cmds["write"])
    pidfile, output = Path(cmds["pid"]), Path(cmds["out"])
    writing = output if mode == "buffer" else Path(cmds["part"])
    with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE, text=True) as capture:
        deadline = time.monotonic() + 5
        while (
            not pidfile.exists()
            or not pidfile.read_text().strip()
            or (playing and not writing.exists())
        ):
            assert time.monotonic() < deadline, "the HLS reader never became ready"
            time.sleep(0.002)
        supervisor = pidfile.read_text().split()[0]
        if playing:
            time.sleep(1.2)
        _shell(cmds["stop"])
        capture.communicate(timeout=2.5)
    assert not Path("/proc", supervisor).exists()
    assert not pidfile.exists() and not Path(cmds["cfg"]).exists()
    if mode == "original":
        assert not writing.parent.exists()
    if mode == "buffer" or not playing:
        assert not output.exists()
    else:
        duration = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                            "-of", "csv=p=0", str(output)])
        assert 0 < float(duration) < 40


@pytest.mark.parametrize("mode", ["original", "buffer"])
def test_a_stale_pid_cannot_stop_someone_elses_reader(tmp_path: Path, station: str, mode: str) -> None:
    cmds = _commands(tmp_path, station, mode)
    _shell(cmds["write"])
    with subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-f", "s16le", "-i", "pipe:0", "-f", "null", "-"],
                          stdin=subprocess.PIPE) as other:
        try:
            Path(cmds["pid"]).write_text(str(other.pid) + "\n")
            _shell(cmds["stop"])
            assert other.poll() is None
            if mode == "original":
                _shell(cmds["clean"])
                assert other.poll() is None
        finally:
            other.terminate()


@pytest.mark.parametrize("mode", ["original", "buffer", "restart"])
def test_stop_while_the_next_segment_is_blocked(
    tmp_path: Path, station: str, segment_request: tuple[threading.Event, threading.Event], mode: str,
) -> None:
    requested, release = segment_request
    requested.clear()
    release.clear()
    url = station.replace("live.m3u8", "slow.m3u8")
    cmds = _commands(tmp_path, url, "original" if mode == "restart" else mode)
    _shell(cmds["write"])
    with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE, text=True) as capture:
        try:
            assert requested.wait(5), "two segments must arrive before the third is held"
            reader = Path("/proc", Path(cmds["pid"]).read_text().split()[0])
            children = (reader / "task" / reader.name / "children").read_text().split()
            if mode == "buffer":
                assert len(children) == 1
            else:
                assert "__REC_ON_DISK__" in _shell(cmds["probe"])
            _shell(_commands(tmp_path, url, "original")["clean"] if mode == "restart" else cmds["stop"])
            ack = capture.communicate(timeout=2.5)[0]
        finally:
            release.set()
    assert not reader.exists() and not any(Path("/proc", pid).exists() for pid in children)
    if mode == "buffer":
        assert "__TS_EXIT__" in ack and not Path(cmds["out"]).exists()
        assert not Path(cmds["cfg"]).exists() and not Path(cmds["pid"]).exists()
        return
    assert "__REC_DONE__" in ack, ack
    duration = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                        "-of", "csv=p=0", cmds["out"]], text=True)
    assert 0.75 < float(duration) < 4.4
    subprocess.run(["ffmpeg", "-xerror", "-v", "error", "-i", cmds["out"], "-f", "null", "-"], check=True)


def test_a_listed_recording_cut_off_by_a_logout_is_saved_at_the_next_start(tmp_path: Path, station: str) -> None:
    cmds = _commands(tmp_path, station.replace("live.m3u8", "steady.m3u8"), "original")
    _shell(cmds["write"])
    with subprocess.Popen(["sh", "-c", cmds["run"]], stdout=subprocess.PIPE, start_new_session=True) as capture:
        try:
            deadline = time.monotonic() + 10
            while "__REC_ON_DISK__" not in _shell(cmds["probe"]):
                assert capture.poll() is None and time.monotonic() < deadline
                time.sleep(0.05)
        finally:
            # What a session manager does to the whole of Plasma.
            os.killpg(capture.pid, signal.SIGTERM)
        capture.wait(timeout=10)
    part, out = Path(cmds["part"]), Path(cmds["out"])
    assert part.stat().st_size > 1024 and not out.exists()
    after = _commands(tmp_path, station, "original")
    _shell(after["clean"])
    _shell(after["recover"])
    assert out.exists() and out.stat().st_size > 1024 and not part.parent.exists()
    subprocess.run(["ffmpeg", "-xerror", "-v", "error", "-i", out, "-f", "null", "-"], check=True)


@pytest.mark.parametrize("mode", ["original", "buffer"])
def test_stop_before_the_writer_launches_cancels_the_capture(tmp_path: Path, station: str, mode: str) -> None:
    cmds = _commands(tmp_path, station, mode)
    _shell(cmds["write"])
    _shell(cmds["stop"])
    _shell(cmds["run"])
    assert all(not Path(cmds[name]).exists() for name in ("cfg", "out", "pid"))


@pytest.mark.parametrize("legacy", [False, True])
def test_startup_reaps_an_orphan_of_the_previous_recorder(tmp_path: Path, station: str, legacy: bool) -> None:
    cmds = _commands(tmp_path, station.replace("live.m3u8", "steady.m3u8"), "original")
    _shell(cmds["write"])
    run = cmds["run"]
    if legacy:
        # A pipeline from the preceding release has no identity fd.
        # Its supervising shell still names this exact widget pid file.
        run = (": REC_START; cln() { :; }; ffmpeg -nostdin -v error -re -f s16le -ar 44100 -ac 1"
               " -i pipe:0 -f null - </dev/zero & pid=$!; echo $pid > '"
               + cmds["pid"].replace("'", "'\\''") + "'; wait $pid")
    pid = Path(cmds["pid"])
    after = _commands(tmp_path, station, "original")
    with subprocess.Popen(["sh", "-c", run], stdout=subprocess.PIPE) as capture:
        reader = None
        try:
            deadline = time.monotonic() + 3
            while not pid.exists() or not pid.read_text().strip():
                assert time.monotonic() < deadline
                time.sleep(0.01)
            reader = int(pid.read_text())
            if legacy:
                while Path(f"/proc/{reader}/comm").read_text().strip() != "ffmpeg":
                    assert time.monotonic() < deadline
                    time.sleep(0.01)
            _shell(after["clean"])
            _shell(after["recover"])
            capture.wait(timeout=2)
            assert not pid.exists() and not Path(cmds["cfg"]).exists()
        finally:
            if capture.poll() is None and reader is not None:
                os.kill(reader, signal.SIGTERM)

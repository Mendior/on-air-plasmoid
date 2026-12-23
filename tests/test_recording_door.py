# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A programme whose front door is down while its saved address works.

A scheduled recording opens the station's permanent address, as playback does.
With that address down a 3-minute programme kept 0 to 2 minutes of itself: the
capture's own retries and waits ran inside the window, and only after them did
the saved address get its turn.

The commands are the engine's own. qmltestrunner drives RecordingEngine.qml
behind a stand-in widget, the capture runs under sh against stations on
127.0.0.1, and what that shell really answered is handed back to the engine,
which is how the saved address is asked for. The audio is silence, nothing is
played and it only ever goes into a file under tmp_path.
"""

import json
import os
import re
import select
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

# Each case starts qmltestrunner twice and records.
pytestmark = pytest.mark.slow

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
QMLTESTRUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")

# Ticks a due programme, answers its address write and, given what the capture
# shell answered, hands that back and follows whatever the engine asks next.
_DRIVER = """
import QtQuick
import QtTest
import "%(ui)s"

TestCase {
    id: tc
    name: "RecordingDoor"
    property var sent: []
    property var told: []
    property int seq: 0
    function i18n(s) {
        var out = s;
        for (var i = 1; i < arguments.length; i++) out = out.replace("%%" + i, arguments[i]);
        return out;
    }
    Component { id: engineComp; RecordingEngine {} }
    function test_print_the_commands() {
        var app = {
            exec: function(c) { tc.sent.push(c); },
            nextSeq: function() { return ++tc.seq; },
            notify: function(title) { tc.told.push(title); },
            downloadDirPath: %(out)s,
            _mprisRunDir: %(run)s,
            _mprisId: "7",
            _schedApplyTzChange: function(now) {},
            fadeStopInProgress: false
        };
        var e = engineComp.createObject(tc, { app: app, cfg: {
            recSchedules: %(schedules)s, recordFormat: "original", autoHeal: true } });
        e.doors = { firstDoor: function(saved, name, now) { return %(door)s; } };
        e._loadRecSchedules();
        e._recScheduleTick();
        e.handleExec(tc.sent[0], "__REC_URL_OK__", "", 0);
        if (%(stopped)s) e.recStop();
        var first = tc.sent.slice(0, 3);
        var next = [];
        var answer = %(answer)s;
        if (answer !== null) {
            tc.sent = [];
            e.recElapsedSec = answer.elapsed;
            e.handleExec(": REC_START;", answer.out, answer.err, answer.rc);
            wait(50);   // the look the engine asks for once a capture is over
            var writes = tc.sent.filter(function(c) { return c.indexOf(": REC_URL ") === 0; });
            if (writes.length) {
                tc.sent = [];
                e.handleExec(writes[0], "__REC_URL_OK__", "", 0);
                next = [writes[0]].concat(tc.sent);
            }
        }
        console.log("ONAIR_REC " + JSON.stringify({ first: first, next: next, told: tc.told }));
    }
}
"""


class Stations:
    """One station per path on 127.0.0.1. `serves` says what each one does,
    `asked` which were asked for, in order, `held` how long each stayed."""

    def __init__(self, audio: bytes, context: ssl.SSLContext | None = None,
                 folder: Path | None = None) -> None:
        self.serves: dict[str, str] = {}
        self.asked: list[str] = []
        self.held: dict[int, float] = {}
        self.release = threading.Event()
        stations = self

        class Station(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                began = time.monotonic()
                kind = stations.serves.get(self.path, "404")
                number = len(stations.asked)
                stations.asked.append(self.path)
                try:
                    stations.answer(self, kind, audio, folder)
                except (BrokenPipeError, ConnectionError, ssl.SSLError, OSError):
                    pass
                finally:
                    stations.held[number] = time.monotonic() - began

            def log_message(self, format: str, *args: Any) -> None:
                pass

        class Server(ThreadingHTTPServer):
            def handle_error(self, request: Any, client_address: Any) -> None:
                pass  # a client that left, or refused the certificate

        self.server = Server(("127.0.0.1", 0), Station)
        if context:
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.base = "%s://127.0.0.1:%d" % ("https" if context else "http", self.server.server_port)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()

    def answer(self, request: BaseHTTPRequestHandler, kind: str, audio: bytes,
               folder: Path | None) -> None:
        if kind in ("404", "503"):
            request.send_error(int(kind))
            return
        if kind == "hang":
            self.release.wait(30)
            return
        request.send_response(200)
        request.end_headers()
        if kind == "file":
            assert folder is not None
            request.wfile.write((folder / Path(request.path).name).read_bytes())
        elif kind == "cut":
            # Two seconds of 64 kbit/s audio, then the line closes.
            for at in range(0, 16000, 1600):
                request.wfile.write(audio[at:at + 1600])
                request.wfile.flush()
                time.sleep(0.2)
        else:  # "audio": a first block, a pause, then as much as anyone takes
            request.wfile.write(audio[:4096])
            request.wfile.flush()
            if kind == "audio-paused" and _left(request.connection, 3):
                return
            for _ in range(200):
                request.wfile.write(audio)

    def stop(self) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def _left(connection: socket.socket, seconds: float) -> bool:
    """Whether the client closes its end within so many seconds."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        ready, _, _ = select.select([connection], [], [], 0.05)
        if ready:
            if not connection.recv(1, socket.MSG_PEEK):
                return True
            time.sleep(0.05)
    return False


@pytest.fixture(scope="module")
def audio(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """Four silent seconds of MP3 at 64 kbit/s."""
    if not all(shutil.which(tool) for tool in (QMLTESTRUNNER, "ffmpeg", "ffprobe", "curl")):
        pytest.skip("the capture needs Qt, curl and FFmpeg")
    target = tmp_path_factory.mktemp("quiet") / "quiet.mp3"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", "4", "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", str(target)],
        check=True,
    )
    return target.read_bytes()


@pytest.fixture
def station(audio: bytes) -> Iterator[Stations]:
    made = Stations(audio)
    try:
        yield made
    finally:
        made.stop()


def _engine(tmp: Path, saved: str, door: str, next_run: int,
            answer: tuple[subprocess.CompletedProcess[str], float] | None,
            stopped: bool = False) -> dict[str, Any]:
    schedules = json.dumps([{
        "station": "Alpha FM", "url": saved, "hh": 7, "mm": 30, "durationMin": 2,
        "repeat": "once", "weekday": 1, "nextRun": next_run}])
    driver = tmp / ("tst_next.qml" if answer else "tst_first.qml")
    driver.write_text(
        _DRIVER
        % {
            "ui": UI.as_uri(),
            "out": json.dumps(str(tmp / "Music")),
            "run": json.dumps(str(tmp / "run")),
            "schedules": json.dumps(schedules),
            "door": json.dumps(door),
            "stopped": json.dumps(stopped),
            "answer": json.dumps(
                {"out": answer[0].stdout, "err": answer[0].stderr,
                 "rc": answer[0].returncode, "elapsed": int(answer[1])}
                if answer
                else None
            ),
        }
    )
    done = subprocess.run(
        [QMLTESTRUNNER, "-input", str(driver)],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    line = re.search(r"ONAIR_REC (.*)$", done.stdout + done.stderr, re.MULTILINE)
    assert line, "the engine printed no commands:\n" + done.stdout
    return json.loads(line[1])


def _run(commands: list[str], limit: int = 60) -> tuple[subprocess.CompletedProcess[str], float]:
    """The address write and then the capture, each as main.qml's exec() sends
    it; what the capture answered and how long it took."""
    done, took = None, 0.0
    for cmd in commands:
        head = re.match(r":[^;]*;\s*", cmd)
        assert head, "not one of the engine's commands: " + cmd[:60]
        began = time.monotonic()
        # A group of its own: curl and ffmpeg outlive a shell that is killed.
        shell = subprocess.Popen(
            ["sh", "-c", head[0] + "export LC_ALL=C LANGUAGE=C; " + cmd[head.end():]],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        )
        try:
            out, err = shell.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(shell.pid, signal.SIGKILL)
            shell.communicate()
            pytest.fail("still on the same address after %d s" % limit)
        done = subprocess.CompletedProcess(cmd, shell.returncode, out, err)
        took = time.monotonic() - began
        assert done.returncode == 0, done.stderr
    assert done is not None
    return done, took


def _programme(tmp: Path) -> int:
    """A two-minute window with half a minute of it left."""
    (tmp / "run").mkdir()
    return int(time.time() * 1000) - 90_000


def _codec(path: Path) -> str:
    return subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(path)],
        text=True,
    ).strip()


def _the_saved_address_takes_over(
    tmp: Path, saved: str, door: str, door_files: int = 0
) -> list[str]:
    """Run a programme through a door that fails, then whatever follows."""
    next_run = _programme(tmp)
    music = tmp / "Music"
    first, took = _run(_engine(tmp, saved, door, next_run, None)["first"], 20)
    # What the programme lost: the saved address is asked as soon as this
    # answer is in.
    assert took < 10, "the door held the programme %.1f s: %s" % (took, first.stdout)
    after_door = sorted(music.glob("*")) if music.exists() else []
    assert len(after_door) == door_files, after_door

    second = _engine(tmp, saved, door, next_run, (first, took))
    assert second["next"], "the saved address was not asked: " + str(second["told"])
    done, _ = _run(second["next"][:2])
    assert "__REC_DONE__ rc=0" in done.stdout, done.stdout + done.stderr
    [kept] = [f for f in music.glob("*") if f not in after_door]
    assert _codec(kept) == "mp3"
    assert list((tmp / "run").iterdir()) == [], "an address was left behind"
    # One programme, one word about its start and none about the door.
    assert second["told"] == ["Scheduled recording started"]
    return second["next"]


@pytest.mark.parametrize("how", ["404", "503", "hang"])
def test_a_door_that_answers_badly_hands_over_to_the_saved_address(
    tmp_path: Path, station: Stations, how: str
) -> None:
    station.serves["/saved.mp3"] = "audio"
    station.serves["/door.mp3"] = how
    commands = _the_saved_address_takes_over(
        tmp_path, station.base + "/saved.mp3", station.base + "/door.mp3")
    # The door was asked for once, by the look ahead of the capture.
    assert station.asked.count("/door.mp3") == 1, station.asked
    # The capture's own limits are what they were.
    assert " --retry 20 --retry-delay 2 --speed-limit 1 --speed-time 30 --fail" in commands[1]


def test_a_door_nobody_answers_at_hands_over_to_the_saved_address(
    tmp_path: Path, station: Stations
) -> None:
    station.serves["/saved.mp3"] = "audio"
    with socket.socket() as spare:
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
    _the_saved_address_takes_over(
        tmp_path, station.base + "/saved.mp3", "http://127.0.0.1:%d/door.mp3" % port)


def test_a_door_that_never_answers_the_call_hands_over(
    tmp_path: Path, station: Stations
) -> None:
    station.serves["/saved.mp3"] = "audio"
    # The one place in this listener's queue is taken, so further calls get no
    # answer at all, as from a host that drops them.
    with socket.socket() as deaf, socket.socket() as first:
        deaf.bind(("127.0.0.1", 0))
        deaf.listen(0)
        first.connect(deaf.getsockname())
        _the_saved_address_takes_over(
            tmp_path, station.base + "/saved.mp3",
            "http://127.0.0.1:%d/door.mp3" % deaf.getsockname()[1])


def test_a_door_that_cuts_the_line_after_two_seconds_hands_over(
    tmp_path: Path, station: Stations
) -> None:
    station.serves["/saved.mp3"] = "audio"
    station.serves["/door.mp3"] = "cut"
    # What the door did give stays on disk.
    _the_saved_address_takes_over(
        tmp_path, station.base + "/saved.mp3", station.base + "/door.mp3", door_files=1)


def test_a_door_with_a_bad_certificate_hands_over(
    tmp_path: Path, station: Stations, audio: bytes
) -> None:
    if not shutil.which("openssl"):
        pytest.skip("no openssl to make a certificate with")
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=127.0.0.1", "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    secure = Stations(audio, context)
    try:
        secure.serves["/door.mp3"] = "audio"
        station.serves["/saved.mp3"] = "audio"
        _the_saved_address_takes_over(
            tmp_path, station.base + "/saved.mp3", secure.base + "/door.mp3")
        assert secure.asked == [], "the certificate was not checked"
    finally:
        secure.stop()


def test_a_segmented_door_that_is_gone_hands_over(tmp_path: Path, station: Stations) -> None:
    station.serves["/saved.mp3"] = "audio"
    _the_saved_address_takes_over(
        tmp_path, station.base + "/saved.mp3", station.base + "/door.m3u8")


def test_stop_ends_the_question_too(tmp_path: Path, station: Stations) -> None:
    station.serves["/door.mp3"] = "hang"
    next_run = _programme(tmp_path)
    commands = _engine(tmp_path, station.base + "/saved.mp3", station.base + "/door.mp3",
                       next_run, None, stopped=True)["first"]
    write, capture, stop = commands
    assert stop.startswith(": REC_STOP;"), stop[:40]
    _run([write])
    answer: list[tuple[subprocess.CompletedProcess[str], float]] = []
    waiting = threading.Thread(target=lambda: answer.append(_run([capture], 20)))
    waiting.start()
    deadline = time.monotonic() + 10
    while "/door.mp3" not in station.asked and time.monotonic() < deadline:
        time.sleep(0.05)
    assert station.asked == ["/door.mp3"]
    # The engine sent this command when Stop was pressed, its token and all.
    began = time.monotonic()
    _run([stop])
    waiting.join()
    assert time.monotonic() - began < 3, "Stop waited for the door"
    assert "__REC_EMPTY__" in answer[0][0].stdout, answer[0][0].stdout
    assert not list((tmp_path / "Music").iterdir())
    assert list((tmp_path / "run").iterdir()) == [], "an address was left behind"


def test_a_good_door_is_recorded_after_one_byte(tmp_path: Path, station: Stations) -> None:
    station.serves["/saved.mp3"] = "audio"
    station.serves["/door.mp3"] = "audio-paused"
    next_run = _programme(tmp_path)
    door = station.base + "/door.mp3"
    first, took = _run(_engine(tmp_path, station.base + "/saved.mp3", door, next_run, None)["first"])
    assert "__REC_DONE__ rc=0" in first.stdout, first.stdout + first.stderr
    second = _engine(tmp_path, station.base + "/saved.mp3", door, next_run, (first, took))
    assert second["next"] == [], "a good recording was followed by another"
    assert [f.suffix for f in (tmp_path / "Music").iterdir()] == [".mp3"]
    assert station.asked == ["/door.mp3", "/door.mp3"]
    # The first one only looked for a byte and let go while the station was
    # still pausing.
    assert station.held.get(0, 30.0) < 1.5, station.held
    started, saved = second["told"]
    assert started == "Scheduled recording started"
    assert saved.startswith("Recording saved")


def test_a_good_segmented_door_is_recorded(tmp_path: Path, audio: bytes) -> None:
    served = tmp_path / "hls"
    served.mkdir()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", "4", "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
         str(served / "door.m3u8")],
        check=True,
    )
    station = Stations(audio, folder=served)
    try:
        for name in served.iterdir():
            station.serves["/" + name.name] = "file"
        next_run = _programme(tmp_path)
        door = station.base + "/door.m3u8"
        first, _ = _run(_engine(tmp_path, station.base + "/saved.mp3", door, next_run, None)["first"])
        assert "__REC_DONE__ rc=0" in first.stdout, first.stdout + first.stderr
        [made] = (tmp_path / "Music").iterdir()
        assert _codec(made) == "aac"
        assert "/saved.mp3" not in station.asked
        assert list((tmp_path / "run").iterdir()) == [], "an address was left behind"
    finally:
        station.stop()

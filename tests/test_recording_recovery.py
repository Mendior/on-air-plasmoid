# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A recording Plasma ended in the middle of is saved when the panel comes up.

The capture writes into a hidden folder beside the recordings and moves the
file out only when it ends. A logout, a restart or a crash took the capture
with it, and the audio stayed in that folder where nobody would look.

The commands are the engine's own: the capture of one panel and the start of
the panel that comes after it, run here under sh as main.qml's exec() would.
Nothing is played: the audio only ever goes into a file under tmp_path.
"""

import http.server
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from test_recording_stop_race import FRAME, FRAMES_PER_SEC

pytestmark = pytest.mark.slow

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
QMLTESTRUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
TOOLS = ("sh", "curl", "ffmpeg", "timeout", "grep", "date", "mv", "rmdir", "rm", "sleep")

# One panel starts a recording and hands its commands over; the next one,
# born a moment later, hands over its cleanup, recovery and first address write.
_DRIVER = """
import QtQuick
import QtTest
import "%(ui)s"

TestCase {
    id: tc
    name: "RecoveryCommands"
    property var sent: []
    function i18n(s) { return s; }
    Component { id: engineComp; RecordingEngine {} }
    function test_print_the_commands() {
        var app = {
            exec: function(c) { tc.sent.push(c); },
            nextSeq: function() { return 1; },
            notify: function() {},
            downloadDirPath: %(out)s,
            _mprisRunDir: %(run)s,
            _mprisId: %(widget)s,
            isPlaying: function() { return true; },
            upstreamSourceString: function() { return %(url)s; },
            currentStation: %(station)s,
            fadeStopInProgress: false
        };
        var cfg = { recSchedules: "[]", recordFormat: "original", recordMaxMinutes: 120 };
        var e = engineComp.createObject(tc, { app: app, cfg: cfg });
        e._recStart(%(station)s, %(url)s, 60, false);
        e.handleExec(tc.sent[0], "__REC_URL_OK__", "", 0);
        e.noteTrack(e._recUrl, "Alpha", "First song");
        e.recStop();
        var first = tc.sent;
        tc.sent = [];
        var next = engineComp.createObject(tc, { app: app, cfg: cfg });
        next._recBornMs = e._recLastMs + 1;
        next.start();
        next.handleExec(tc.sent[0], "", "", 0);
        var recovery = tc.sent[1];
        // One earlier address write in the first millisecond of this panel.
        next._recLastMs = next._recBornMs;
        next._recStart(%(station)s, %(url)s, 60, true);
        console.log("ONAIR_RECOVER " + JSON.stringify({
            write: first[0], capture: first[1], track: first[2], stop: first[3], start: tc.sent[0],
            recover: recovery, resume: tc.sent[tc.sent.length - 1],
            address: next._recUrlFile, resumed: next._recFilePath,
            output: e._recFilePath, tracks: e._recTracksPath, part: e._recPart,
            trackPart: e._recTrackPart, pidFile: e._recPidFile, born: String(next._recBornMs)
        }));
    }
}
"""


def _until(what: Callable[[], Any], limit: float = 15.0) -> bool:
    end = time.monotonic() + limit
    while not what():
        if time.monotonic() > end:
            return False
        time.sleep(0.005)
    return True


def _running_with(path: Path) -> list[int]:
    """The processes, ended ones aside, whose command line names `path`."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if os.fsencode(path) in (entry / "cmdline").read_bytes():
                found.append(int(entry.name))
        except OSError:
            pass
    return found


class Session:
    """One panel's recording, and the start of the panel that comes after it."""

    def __init__(self, tmp: Path, url: str, station: str = "Alpha FM", folder: str = "My 'Music'") -> None:
        for tool in TOOLS:
            if shutil.which(tool) is None:
                pytest.skip("%s is not installed" % tool)
        if shutil.which(QMLTESTRUNNER) is None:
            pytest.skip("Qt 6 qmltestrunner is not installed")
        self.tmp = tmp
        # A quote and a space in both, so every path the commands quote is tried.
        self.out = tmp / folder
        self.run = tmp / "run o'neil"
        self.run.mkdir()
        # The names carry the local time, so the zone is one that is not UTC.
        self.env = dict(os.environ, TZ="Europe/Tallinn", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
        self.procs: list[subprocess.Popen[str]] = []
        self.cmd = self._commands(url, station)
        self.born = int(self.cmd["born"])
        self.part = Path(self.cmd["part"])
        self.folder = self.part.parent
        self.name_file = self.folder.with_name(self.folder.name + ".name")
        self.output = Path(self.cmd["output"])
        self.tracks = Path(self.cmd["tracks"])
        self.track_part = Path(self.cmd["trackPart"])

    def _commands(self, url: str, station: str, widget: str = "7") -> dict[str, str]:
        driver = self.tmp / "tst_recovery.qml"
        driver.write_text(
            _DRIVER
            % {
                "ui": UI.as_uri(),
                "out": json.dumps(str(self.out)),
                "run": json.dumps(str(self.run)),
                "url": json.dumps(url),
                "station": json.dumps(station),
                "widget": json.dumps(widget),
            }
        )
        done = subprocess.run(
            [QMLTESTRUNNER, "-input", str(driver)],
            capture_output=True,
            text=True,
            timeout=120,
            env=dict(self.env, QT_QPA_PLATFORM="offscreen"),
        )
        for line in (done.stdout + done.stderr).splitlines():
            at = line.find("ONAIR_RECOVER ")
            if at >= 0:
                return json.loads(line[at + len("ONAIR_RECOVER ") :])
        raise AssertionError("the engine printed no commands:\n" + done.stdout)

    def shell(self, name: str) -> subprocess.Popen[str]:
        """Runs one command as the widget does: sh -c, with the locale export
        main.qml's exec() puts in after the sentinel."""
        cmd = self.cmd[name]
        head = re.match(r":[^;]*;\s*", cmd)
        assert head, "not one of the engine's commands: " + cmd[:60]
        proc = subprocess.Popen(
            ["sh", "-c", head.group(0) + "export LC_ALL=C LANGUAGE=C; " + cmd[head.end() :]],
            env=self.env,
            cwd=self.tmp,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        self.procs.append(proc)
        return proc

    def say(self, name: str) -> str:
        proc = self.shell(name)
        out, err = proc.communicate(timeout=30)
        assert proc.returncode == 0 and err == "", (name, proc.returncode, err)
        return out

    def start(self) -> float:
        """Time both commands, including the wait for any surviving writer."""
        began = time.monotonic()
        self.say("start")
        self.say("recover")
        return time.monotonic() - began

    def capture(self) -> subprocess.Popen[str]:
        """The recording under way, with its first audio on disk and a track noted."""
        assert "__REC_URL_OK__" in self.say("write")
        proc = self.shell("capture")
        assert _until(lambda: self.part.exists() and self.part.stat().st_size > 0), "no audio arrived"
        self.say("track")
        assert self.track_part.read_text() == "[0:00] Alpha - First song\n"
        return proc

    def leftover(self, audio: bytes = b"sound" * 1000, name: bool = True, tracks: str | None = None) -> None:
        """What a panel that died left of this recording."""
        self.folder.mkdir(parents=True)
        self.part.write_bytes(audio)
        if name:
            self.name_file.write_text(self.output.stem + "\n")
        if tracks is not None:
            self.track_part.write_text(tracks)

    def planted(self, label: str, audio: str = "audio.mp3") -> Path:
        """Another folder in the music folder, with sound in it."""
        folder = self.out / label
        folder.mkdir(parents=True)
        (folder / audio).write_bytes(b"other sound")
        return folder

    def visible(self) -> list[str]:
        return sorted(p.name for p in self.out.iterdir() if not p.name.startswith("."))

    def hidden(self) -> list[str]:
        return sorted(p.name for p in self.out.iterdir() if p.name.startswith("."))

    def close(self) -> None:
        for proc in self.procs:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=10)
            for pipe in (proc.stdout, proc.stderr):
                if pipe:
                    pipe.close()


def _numbered(path: Path, number: int) -> Path:
    return path.with_name(f"{path.stem} ({number}){path.suffix}")


def _listing(audio: Path) -> Path:
    return audio.with_name(audio.stem + ".tracks.txt")


@pytest.fixture
def station() -> Iterator[str]:
    """A station that keeps sending at the pace of a broadcast."""
    off = threading.Event()

    class Station(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.end_headers()
            try:
                sent = int(2 * FRAMES_PER_SEC)
                self.wfile.write(FRAME * sent)
                began = time.monotonic()
                while not off.is_set() and sent < 60 * FRAMES_PER_SEC:
                    due = int((2 + time.monotonic() - began) * FRAMES_PER_SEC)
                    if due > sent:
                        self.wfile.write(FRAME * (due - sent))
                        self.wfile.flush()
                        sent = due
                    time.sleep(0.02)
            except OSError:
                pass

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Station)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/live.mp3" % server.server_address[1]
    finally:
        off.set()
        server.shutdown()
        server.server_close()


@pytest.fixture
def live(tmp_path: Path, station: str) -> Iterator[Session]:
    session = Session(tmp_path, station)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    """For what a dead panel left behind; nothing is asked of any station."""
    made = Session(tmp_path, "http://127.0.0.1:9/live.mp3")
    try:
        yield made
    finally:
        made.close()


def test_the_capture_writes_its_name_beside_the_folder_and_takes_it_along(live: Session) -> None:
    capture = live.capture()
    assert live.name_file.exists()
    assert live.name_file.read_text() == live.output.stem + "\n"
    live.say("stop")
    out, _ = capture.communicate(timeout=20)
    assert "__REC_DONE__" in out, out
    assert live.visible() == sorted([live.output.name, live.tracks.name])
    assert live.hidden() == []


def test_a_recording_cut_off_by_a_logout_is_saved_under_its_name(live: Session) -> None:
    capture = live.capture()
    # What a session manager does to the whole of Plasma.
    os.killpg(capture.pid, signal.SIGTERM)
    capture.wait(timeout=20)
    # The shell is the first to go; ffmpeg still has the end of the file to write.
    assert _until(lambda: not _running_with(live.part)), "the writer went on"
    size = live.part.stat().st_size
    assert size > 0 and not live.output.exists()
    live.start()
    assert live.output.exists() and live.output.stat().st_size == size
    assert live.tracks.read_text() == "[0:00] Alpha - First song\n"
    assert live.hidden() == []
    assert list(live.run.iterdir()) == []


def test_after_a_reboot_only_the_audio_comes_back(live: Session) -> None:
    capture = live.capture()
    os.killpg(capture.pid, signal.SIGKILL)
    capture.wait(timeout=20)
    # The run folder lives in memory.
    for left in live.run.iterdir():
        left.unlink()
    live.start()
    assert live.visible() == [live.output.name]
    assert live.hidden() == []


def test_a_writer_that_outlived_the_panel_is_ended_first(live: Session) -> None:
    capture = live.capture()
    os.kill(capture.pid, signal.SIGKILL)
    capture.wait(timeout=20)
    assert _running_with(live.part), "the writer was to outlive its shell"
    live.start()
    assert _running_with(live.part) == []
    assert live.output.exists()
    size = live.output.stat().st_size
    assert size > 0
    time.sleep(0.3)
    assert live.output.stat().st_size == size
    assert live.tracks.read_text() == "[0:00] Alpha - First song\n"
    assert live.hidden() == []


def test_the_next_recording_waits_until_the_old_one_let_go(live: Session) -> None:
    # The last thing the old shell does with the shared names is to delete them.
    old = live.capture()
    writer = int(Path(live.cmd["pidFile"]).read_text())
    os.kill(writer, signal.SIGSTOP)
    try:
        start = live.shell("start")
        time.sleep(0.7)
        assert start.poll() is None and old.poll() is None
    finally:
        os.kill(writer, signal.SIGCONT)
    start.communicate(timeout=20)
    # The song list has a name of the same kind, and the old shell moves it away last.
    assert not [p for p in live.run.glob("arp-rec-url-*") if "-tracks-" not in p.name]
    assert "__REC_DONE__" in old.communicate(timeout=20)[0]


def test_an_old_recorder_that_never_ends_does_not_hold_the_next_one_forever(live: Session) -> None:
    live.capture()
    pid = Path(live.cmd["pidFile"])
    os.kill(int(pid.read_text()), signal.SIGSTOP)
    began = time.monotonic()
    start = live.shell("start")
    time.sleep(1)
    # The listener records again before the wait is over. Stop finds that recording by this file.
    pid.write_text("1234")
    start.communicate(timeout=20)
    assert 4 < time.monotonic() - began < 15
    assert pid.exists() and pid.read_text() == "1234", "Stop would miss the new recording"


def test_an_address_file_nobody_holds_is_not_waited_for(live: Session) -> None:
    capture = live.capture()
    writer = int(Path(live.cmd["pidFile"]).read_text())
    # A writer that is gone before the first look would leave nothing to wait for.
    os.kill(writer, signal.SIGSTOP)
    os.kill(capture.pid, signal.SIGKILL)
    capture.wait(timeout=20)
    began = time.monotonic()
    threading.Timer(0.5, os.kill, (writer, signal.SIGCONT)).start()
    live.say("start")
    assert list(live.run.glob("arp-rec-url-*")), "its shell was the one to delete it"
    assert 0.4 < time.monotonic() - began < 3


def test_a_folder_a_writer_still_names_is_left_for_a_later_start(session: Session) -> None:
    session.leftover(tracks="[0:00] a - b\n")
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", str(session.part)]) as writer:
        try:
            assert _until(lambda: writer.pid in _running_with(session.part))
            waited = session.start()
            assert writer.poll() is None
        finally:
            writer.kill()
    assert 4 < waited < 15, waited
    assert session.visible() == []
    assert session.part.exists() and session.name_file.exists()


def test_a_writer_that_is_slow_to_end_is_waited_for(session: Session) -> None:
    session.leftover()
    late = "import sys, time; time.sleep(1); open(sys.argv[1], 'ab').write(b'END')"
    with subprocess.Popen([sys.executable, "-c", late, str(session.part)]) as writer:
        try:
            assert _until(lambda: writer.pid in _running_with(session.part))
            session.start()
            assert writer.poll() is not None, "the file was taken from under its writer"
        finally:
            writer.kill()
    assert session.output.read_bytes().endswith(b"END")


def test_a_recording_of_this_session_is_not_touched(session: Session) -> None:
    # A recording started by this panel, the same widget's: born with it or later.
    fresh = [session.planted(f".onair-7-9.{session.born}"), session.planted(f".onair-7-10.{session.born + 5000}")]
    assert session.start() < 4
    assert session.visible() == []
    assert all((folder / "audio.mp3").read_bytes() == b"other sound" for folder in fresh)


def test_a_new_recording_leaves_the_previous_sessions_files_for_recovery(session: Session) -> None:
    session.leftover(tracks="[0:00] Alpha - First song\n")
    assert "__REC_URL_OK__" in session.say("write")
    left = {p: p.read_bytes() for p in session.run.iterdir()}
    assert len(left) == 2
    assert "__REC_URL_OK__" in session.say("resume")
    assert all(p.exists() and p.read_bytes() == data for p, data in left.items())
    session.start()
    assert session.tracks.read_text() == "[0:00] Alpha - First song\n"
    assert list(session.run.iterdir()) == [Path(session.cmd["address"])]


def test_a_write_sweeps_a_leftover_from_the_first_millisecond_of_its_session(session: Session) -> None:
    stale = session.run / f"arp-rec-url-7-1.{session.born}"
    stale.write_text("http://127.0.0.1:9/stale.mp3")
    assert "__REC_URL_OK__" in session.say("resume")
    assert list(session.run.iterdir()) == [Path(session.cmd["address"])]
    assert not stale.exists()


def test_only_this_widgets_own_folders_are_touched(session: Session, tmp_path: Path) -> None:
    old = session.born - 5
    others = [
        session.planted(f".onair-70-1.{old}"),
        session.planted(f".onair-8-1.{old}"),
        session.planted(".onair-7-abc"),
        session.planted(".onair-7-1"),
        session.planted(".onair-7-1.x"),
        session.planted(".onair-7-1.2.3"),
        session.planted(f".onair-7-.{old}"),
        session.planted(".onair-song-ab12", "audio.part"),
        session.planted(".covers", "audio.jpg"),
    ]
    # A link in our own shape to somebody's folder.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "audio.mp3").write_bytes(b"other sound")
    (session.out / f".onair-7-2.{old}").symlink_to(elsewhere)
    before = session.hidden()
    session.start()
    assert session.visible() == []
    assert session.hidden() == before
    assert all(len(list(folder.iterdir())) == 1 for folder in [*others, elsewhere])


def test_an_existing_file_is_never_overwritten(session: Session) -> None:
    session.leftover(tracks="[0:00] a - b\n")
    session.output.write_bytes(b"first")
    _numbered(session.output, 2).symlink_to(session.tmp / "nowhere")
    session.start()
    third = _numbered(session.output, 3)
    assert session.output.read_bytes() == b"first"
    assert _numbered(session.output, 2).is_symlink() and not _numbered(session.output, 2).exists()
    assert third.exists() and third.read_bytes() == b"sound" * 1000
    assert _listing(third).read_text() == "[0:00] a - b\n"
    assert session.hidden() == []


def test_a_track_list_of_that_name_moves_the_pair_on(session: Session) -> None:
    session.leftover(tracks="[0:00] a - b\n")
    session.tracks.write_text("before")
    session.start()
    second = _numbered(session.output, 2)
    assert session.tracks.read_text() == "before"
    assert not session.output.exists()
    assert second.exists() and second.read_bytes() == b"sound" * 1000
    assert _listing(second).read_text() == "[0:00] a - b\n"


def test_two_left_recordings_both_come_back(session: Session) -> None:
    session.leftover()
    other = session.planted(f".onair-7-5.{session.born - 10}", "audio.mka")
    other.with_name(other.name + ".name").write_text("REC Beta FM 2026-01-02 03.04.05.006-7\n")
    session.start()
    assert session.visible() == sorted([session.output.name, "REC Beta FM 2026-01-02 03.04.05.006-7.mka"])
    assert session.hidden() == []


def test_an_empty_recording_shows_nothing_and_an_empty_folder_goes(session: Session) -> None:
    session.leftover(audio=b"", tracks="[0:00] a - b\n")
    (session.folder / "audio.tracks.txt").write_text("[0:00] a - b\n")
    bare = session.out / f".onair-7-4.{session.born - 7}"
    bare.mkdir()
    bare.with_name(bare.name + ".name").write_text("REC Gone 2026-01-02 03.04.05.006-7\n")
    session.start()
    assert session.visible() == []
    assert session.part.read_bytes() == b""
    assert list(session.run.iterdir()) == []
    assert not bare.exists() and not bare.with_name(bare.name + ".name").exists()


def test_a_list_kept_in_the_folder_goes_along(session: Session) -> None:
    # The list of a capture whose file could not be moved out waits beside it.
    session.leftover()
    (session.folder / "audio.tracks.txt").write_text("[0:01] c - d\n")
    session.start()
    assert session.visible() == sorted([session.output.name, session.tracks.name])
    assert session.tracks.read_text() == "[0:01] c - d\n"
    assert session.hidden() == []


def test_without_a_name_file_the_start_time_names_it(session: Session) -> None:
    session.leftover(name=False, tracks="[0:00] a - b\n")
    # One from long before: its date is the one in the folder's number.
    then = int(datetime(2026, 1, 2, 3, 4, 5, tzinfo=ZoneInfo("Europe/Tallinn")).timestamp()) * 1000 + 6
    session.planted(f".onair-7-3.{then}")
    session.start()
    # The very name it would have had, but for the station, which is not known.
    expected = session.output.with_name(session.output.name.replace("REC Alpha FM ", "REC Radio "))
    assert expected != session.output
    older = "REC Radio 2026-01-02 03.04.05.006-7.mp3"
    assert session.visible() == sorted([expected.name, _listing(expected).name, older])
    assert session.hidden() == []


def test_a_name_file_is_only_a_name(session: Session) -> None:
    hostile = "REC it's \"x\" $(touch pwned) `touch pwned` \\n *; -rf"
    session.leftover(name=False)
    session.name_file.write_text(hostile + "\nsecond line\n")
    session.start()
    assert session.visible() == [hostile + ".mp3"]
    assert not list(session.tmp.rglob("pwned"))


@pytest.mark.parametrize(
    "written",
    ["../../evil\n", "/tmp/evil\n", "-rf\n", ".hidden\n", "REC a/../../evil\n", "REC cut off in the mid", "\n", ""],
)
def test_a_name_that_is_not_one_of_ours_is_not_used(session: Session, written: str) -> None:
    session.leftover(name=False)
    session.name_file.write_text(written)
    session.start()
    assert session.visible() == [session.output.name.replace("REC Alpha FM ", "REC Radio ")]
    assert sorted(p.name for p in session.tmp.iterdir()) == sorted(["My 'Music'", "run o'neil", "tst_recovery.qml"])
    assert session.hidden() == []


def test_a_name_file_that_is_a_link_is_not_read(session: Session, tmp_path: Path) -> None:
    session.leftover(name=False)
    (tmp_path / "private").write_text("REC something private\n")
    session.name_file.symlink_to(tmp_path / "private")
    session.start()
    assert session.visible() == [session.output.name.replace("REC Alpha FM ", "REC Radio ")]
    assert (tmp_path / "private").read_text() == "REC something private\n"


def test_a_missing_music_folder_costs_nothing(session: Session) -> None:
    session.track_part.write_text("[0:00] a - b\n")
    assert session.start() < 4
    assert not session.out.exists()


def test_a_recording_kept_aside_comes_back_under_a_free_name(live: Session) -> None:
    capture = live.capture()
    # Somebody takes the name while the recording runs, so it cannot be moved out.
    live.output.write_bytes(b"there first")
    os.kill(int(Path(live.cmd["pidFile"] + ".reader").read_text()), signal.SIGTERM)
    out, _ = capture.communicate(timeout=20)
    assert "__REC_KEPT__" in out, out
    size = live.part.stat().st_size
    live.start()
    second = _numbered(live.output, 2)
    assert live.output.read_bytes() == b"there first"
    assert second.exists() and second.stat().st_size == size
    assert _listing(second).read_text() == "[0:00] Alpha - First song\n"
    assert live.hidden() == []


def test_a_hostile_station_name_is_saved_as_it_stands(tmp_path: Path, station: str) -> None:
    made = Session(tmp_path, station, station="$(touch pwned) `touch pwned` $HOME ; -x", folder="Music $x")
    try:
        capture = made.capture()
        os.killpg(capture.pid, signal.SIGTERM)
        capture.wait(timeout=20)
        made.start()
        assert "$(touch pwned)" in made.output.name
        assert made.output.exists() and made.output.stat().st_size > 0
        assert not list(tmp_path.rglob("pwned"))
    finally:
        made.close()

# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A station whose address ends in something its stream is not.

"original" copies the stream, and the container used to be picked from the
ending of the address alone. Ten real stations were tried (AAC behind .mp3,
MP3 behind .aac, HE-AAC behind .ogg) and all ten ended in "Recording failed"
with no file: ffmpeg refuses such a copy before the first byte.

The commands are the engine's own. qmltestrunner drives RecordingEngine.qml
behind a stand-in widget, the capture runs under sh against a station on
127.0.0.1, and what that shell really answered is handed back to the engine,
which is how the second go is asked for. The station sends silence and
nothing is played: the audio only ever goes into a file under tmp_path.
"""

import json
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

# Each case starts qmltestrunner and two captures.
pytestmark = pytest.mark.slow

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
QMLTESTRUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")

# Starts one recording and acknowledges its address. Given what a capture
# shell answered, it then hands that back and acknowledges whatever the
# engine asks for next.
_DRIVER = """
import QtQuick
import QtTest
import "%(ui)s"

TestCase {
    id: tc
    name: "RecordingContainers"
    property var sent: []
    property var told: []
    property int seq: 0
    function i18n(s) { return s; }
    Component { id: engineComp; RecordingEngine {} }
    function test_print_the_commands() {
        var app = {
            exec: function(c) { tc.sent.push(c); },
            nextSeq: function() { return ++tc.seq; },
            notify: function(title) { tc.told.push(title); },
            downloadDirPath: %(out)s,
            _mprisRunDir: %(run)s,
            _mprisId: "7",
            _currentOrigUrl: %(url)s,
            isPlaying: function() { return true; },
            upstreamSourceString: function() { return %(url)s; },
            currentStation: "Alpha FM",
            fadeStopInProgress: false
        };
        var e = engineComp.createObject(tc, { app: app, cfg: {
            recSchedules: "[]", recordFormat: %(fmt)s, recordMaxMinutes: 120,
            servers: %(servers)s } });
        if (%(scheduled)s) e._recStart("Alpha FM", %(url)s, 60, true);
        else e.recStartCurrent();
        e.handleExec(tc.sent[0], "__REC_URL_OK__", "", 0);
        var first = tc.sent.slice(0, 2);
        var again = [];
        var answer = %(answer)s;
        if (answer !== null) {
            // The first widget's file, for a verdict that acts on it.
            if (answer.file) e._recFilePath = answer.file;
            tc.sent = [];
            e.handleExec(": REC_START;", answer.out, answer.err, answer.rc);
            if (tc.sent.length && tc.sent[0].indexOf(": REC_URL ") === 0) {
                e.handleExec(tc.sent[0], "__REC_URL_OK__", "", 0);
                again = tc.sent;
            }
        }
        console.log("ONAIR_REC " + JSON.stringify({
            first: first, again: again, after: answer === null ? [] : tc.sent,
            told: tc.told, recording: e.recording }));
    }
}
"""


@pytest.fixture(scope="module")
def silence(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    """Four silent seconds as AAC and as MP3, and a FLAC station that changes
    song twice: three Ogg streams in a row, each with a tone of its own."""
    tools = (QMLTESTRUNNER, "ffmpeg", "ffprobe", "curl")
    if not all(shutil.which(tool) for tool in tools):
        pytest.skip("the capture needs Qt, curl and FFmpeg")
    folder = tmp_path_factory.mktemp("silence")
    made: dict[str, bytes] = {}
    for codec, encoder, muxer in (("aac", "aac", "adts"), ("mp3", "libmp3lame", "mp3"),
                                  ("vorbis", "libvorbis", "ogg"), ("opus", "libopus", "ogg")):
        target = folder / ("quiet." + codec)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
             "-t", "4", "-c:a", encoder, "-f", muxer, str(target)],
            check=True,
        )
        made[codec] = target.read_bytes()
    # A segmented AAC station: the playlist and each segment under its name.
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "3",
         "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
         str(folder / "hls.m3u8")],
        check=True,
    )
    for part in folder.glob("hls*"):
        made[part.name] = part.read_bytes()
    made["flac-songs"] = b""
    for seconds, tone in ((4, 440), (1, 660), (1, 880)):
        target = folder / ("song%d.ogg" % tone)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=%d:sample_rate=44100:duration=%d" % (tone, seconds),
             "-ac", "2", "-c:a", "flac", "-f", "ogg", str(target)],
            check=True,
        )
        made["flac-songs"] += target.read_bytes()
    return made


@pytest.fixture
def station(silence: dict[str, bytes]) -> Iterator[tuple[str, list[str], dict[str, str]]]:
    """Its address, the paths it was asked for, and what each one serves."""
    asked: list[str] = []
    serves: dict[str, str] = {}

    class Station(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(silence[serves.get(self.path, self.path[1:])])

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Station)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % server.server_port, asked, serves
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _engine(
    tmp: Path, url: str, scheduled: bool, answer: subprocess.CompletedProcess[str] | None,
    recorded: Path | None = None, fmt: str = "original", label: str = "",
) -> dict[str, Any]:
    driver = tmp / ("tst_again.qml" if answer else "tst_first.qml")
    driver.write_text(
        _DRIVER
        % {
            "ui": UI.as_uri(),
            "out": json.dumps(str(tmp / "Music")),
            "run": json.dumps(str(tmp / "run")),
            "url": json.dumps(url),
            "scheduled": json.dumps(scheduled),
            "fmt": json.dumps(fmt),
            "servers": json.dumps(json.dumps([{"name": "Alpha FM", "hostname": url, "codec": label}])),
            "answer": json.dumps(
                {"out": answer.stdout, "err": answer.stderr, "rc": answer.returncode,
                 "file": str(recorded) if recorded else ""}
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


def _run(commands: list[str]) -> subprocess.CompletedProcess[str]:
    """The address write and then the capture, each as main.qml's exec()
    sends it; what the capture answered."""
    done = None
    for cmd in commands:
        head = re.match(r":[^;]*;\s*", cmd)
        assert head, "not one of the engine's commands: " + cmd[:60]
        done = subprocess.run(
            ["sh", "-c", head[0] + "export LC_ALL=C LANGUAGE=C; " + cmd[head.end():]],
            capture_output=True,
            text=True,
            timeout=60,
            env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        )
        assert done.returncode == 0, done.stderr
    assert done is not None
    return done


@pytest.mark.parametrize(
    ("mount", "serves", "scheduled"),
    [
        ("/live.mp3", "aac", False),
        ("/live.aac", "mp3", True),
        ("/live.ogg", "aac", True),
    ],
)
def test_a_copy_the_container_refuses_is_recorded_into_matroska(
    tmp_path: Path,
    station: tuple[str, list[str], dict[str, str]],
    mount: str,
    serves: str,
    scheduled: bool,
) -> None:
    base, asked, mounts = station
    mounts[mount] = serves
    music = tmp_path / "Music"
    (tmp_path / "run").mkdir()

    refused = _run(_engine(tmp_path, base + mount, scheduled, None)["first"])
    # The control for everything below: it is the container that said no.
    assert "__REC_EMPTY__" in refused.stdout, refused.stdout
    assert "Could not write header" in refused.stderr, refused.stderr
    assert list(music.iterdir()) == [], "the refused go left something behind"

    second = _engine(tmp_path, base + mount, scheduled, refused)
    assert second["again"], "the engine did not ask for a second go: " + str(second["told"])
    assert second["recording"]
    kept = _run(second["again"][:2])
    assert "__REC_DONE__ rc=0" in kept.stdout, kept.stdout + kept.stderr

    files = list(music.iterdir())
    assert [f.suffix for f in files] == [".mka"], files
    codec = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(files[0])],
        text=True,
    )
    assert codec.strip() == serves
    assert asked == [mount, mount]
    assert list((tmp_path / "run").iterdir()) == []
    # Only a scheduled start is announced, and only once over both goes.
    assert second["told"] == (["Scheduled recording started"] if scheduled else [])


def _codec(path: Path) -> str:
    return subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(path)],
        text=True,
    ).strip()


# The saved file is named for what is in it, a station that sends MP3 is not
# encoded again when MP3 is asked for, and a stream behind a right ending does
# not end up in Matroska because the directory's codec is wrong.
@pytest.mark.parametrize(
    ("mount", "serves", "fmt", "label", "suffix", "codec", "goes", "args"),
    [
        ("/live.aac", "aac", "original", "MP3", ".aac", "aac", 1, "-c copy"),
        ("/live.ogg", "vorbis", "original", "AAC+", ".ogg", "vorbis", 1, "-c copy"),
        ("/live.mp3", "mp3", "original", "AAC", ".mp3", "mp3", 1, "-c copy"),
        ("/live.opus", "opus", "original", "OGG", ".opus", "opus", 1, "-c copy"),
        ("/live.opus", "vorbis", "original", "", ".mka", "vorbis", None, "-c copy"),
        ("/live.mp3", "mp3", "mp3", "AAC", ".mp3", "mp3", 1, "-c copy"),
        ("/live", "mp3", "mp3", "", ".mp3", "mp3", 1, "-c copy"),
        ("/live.aac", "mp3", "mp3", "MP3", ".mp3", "mp3", 1, "-c copy"),
        ("/live.mp3", "aac", "mp3", "", ".mp3", "mp3", None, "-c:a libmp3lame"),
        ("/live", "vorbis", "mp3", "", ".mp3", "mp3", None, "-c:a libmp3lame"),
        ("/live", "aac", "mp3", "AAC+", ".mp3", "mp3", 1, "-c:a libmp3lame"),
        # The segmented road has its own writer; its refusal is read too.
        ("/live.m3u8", "hls.m3u8", "mp3", "MP3", ".mp3", "mp3", None, "-c:a libmp3lame"),
    ],
)
def test_a_recording_is_named_for_what_is_in_it(
    tmp_path: Path,
    station: tuple[str, list[str], dict[str, str]],
    mount: str, serves: str, fmt: str, label: str, suffix: str, codec: str, goes: int | None,
    args: str,
) -> None:
    base, asked, mounts = station
    mounts[mount] = serves
    (tmp_path / "run").mkdir()
    url = base + mount

    commands = _engine(tmp_path, url, False, None, fmt=fmt, label=label)["first"]
    done = _run(commands)
    if "__REC_EMPTY__" in done.stdout:
        again = _engine(tmp_path, url, False, done, fmt=fmt, label=label)["again"]
        assert again, "no second go: " + done.stderr
        commands = again[:2]
        done = _run(commands)
    assert "__REC_DONE__ rc=0" in done.stdout, done.stdout + done.stderr
    # One go where the first can do; a refused one is free to need two.
    assert goes is None or len(asked) == goes, asked
    [kept] = list((tmp_path / "Music").iterdir())
    assert (kept.suffix, _codec(kept)) == (suffix, codec)
    assert " %s " % args in commands[1], commands[1]


def _audio(path: Path) -> str:
    """What a player hears, as a digest of the decoded samples."""
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "md5", "-"],
        text=True,
    )


def _ogg_streams(path: Path) -> int:
    data, at, serials = path.read_bytes(), 0, set()
    while at < len(data):
        assert data[at:at + 4] == b"OggS"
        laces = data[at + 27:at + 27 + data[at + 26]]
        serials.add(data[at + 14:at + 18])
        at += 27 + len(laces) + sum(laces)
    return len(serials)


def test_a_station_that_starts_a_stream_for_each_song_is_recorded_as_one(
    tmp_path: Path, station: tuple[str, list[str], dict[str, str]]
) -> None:
    base, _, mounts = station
    mounts["/live.ogg"] = "flac-songs"
    music = tmp_path / "Music"
    (tmp_path / "run").mkdir()

    done = _run(_engine(tmp_path, base + "/live.ogg", False, None)["first"])
    assert "__REC_DONE__ rc=0" in done.stdout, done.stdout + done.stderr
    [recorded] = music.iterdir()
    assert recorded.suffix == ".ogg"
    # The control: the copy the recorder makes is still a chain of three.
    assert _ogg_streams(recorded) == 3
    heard = _audio(recorded)

    after = _engine(tmp_path, base + "/live.ogg", False, done, recorded)["after"]
    for cmd in after:
        _run([cmd])

    assert _ogg_streams(recorded) == 1
    length = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
         str(recorded)],
        text=True,
    )
    assert float(length) == pytest.approx(6.0, abs=0.05)
    assert _audio(recorded) == heard
    assert list(music.iterdir()) == [recorded], "a working file was left behind"

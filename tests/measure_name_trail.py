# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Measure the title shown at each second of a sliding buffer, without sound.

python3 tests/measure_name_trail.py uses a clock we can advance at will.
Add --local for two four-minute runs of reader.py against a loopback station.
Both use PySide6 and the name and HTTP fixtures. Only title requests count,
excluding the initial tune-in. The first change falls two seconds into the
run, then one every 20 seconds. After a minute live and one on pause, play
one minute, then go back two 30-second steps and listen for another minute.
"""

import argparse
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable
from contextlib import closing, nullcontext, redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from test_name_roads import ROOT, UI
from test_radiohistory import _radio
from test_reader_http import METAINT, Station, blocks, titled

BASE = "6f96cbf"
PHASES = {60: "live", 120: "pause", 180: "resumed", 240: "rewound"}
FIRST_AGE = 18

# A decoder reports its position a second ahead of the sound (parkAt).
# The folder always has all the segments the writer has finished.
LISTEN = """
    property double nowMs: 1000000
    property int replies: 0
    function tsPlayBuffer(url, pos) {
        playMusic.stop()
        playMusic.source = url
        playMusic.position = pos
        _tsPaused = false
        playMusic.play()
    }
    function gesture(sec) {
        if (sec === 60) {
            timeshift.pauseGesture(nowMs, playMusic.position)
            _tsPaused = true
            playMusic.source = ""
            playMusic.stop()
        } else if (sec === 120 || sec === 180) {
            if (sec === 120) timeshift.resumeGesture(nowMs)
            else {
                timeshift.stepGesture(-30000, nowMs)
                timeshift.stepGesture(-30000, nowMs)
            }
            const last = sec / 2 - 1
            timeshift.handleExec(": TS_HAVE; # " + timeshift._haveSeq, "__TS_HAVE__ first=0 last=" + last, nowMs)
            timeshift.handleExec(": TS_LIST; # " + timeshift._listSeq, "__TS_LIST__ last=" + last, nowMs)
        }
    }
    function tick(sec) {
        nowMs = 1000000 + sec * 1000
        if (!sec) {
            recording = false
            timeshift.streamUrl = station
            timeshift.bufStartMs = timeshift._runAt = nowMs
            timeshift.slideDir = "/tmp/music"
            timeshift.keepMs = 3600000
            timeshift.active = timeshift.cut = timeshift.slide = timeshift.writerUp = true
            start(station)
        }
        timeshift.listLast = Math.floor(sec / 2) - 1
        timeshift._beat(nowMs)
        if (isPlaying()) playMusic.position += 1000
        for (const timer of [infoTimer@TRAIL@])
            if (sec && timer.running && (sec * 1000) % timer.interval === 0) timer.triggered()
        const reads = commands("reader.py")
        return reads[replies] ? reads[replies++] : ""
    }
    function heard() {
        return !isPlaying() ? -1 : timeshift.shifted ? timeshift.placeMs / 1000 : playMusic.position / 1000 - 1
    }
}
"""


def _component(tmp: Path, version: str, url: str, engine: QQmlEngine) -> QQmlComponent:
    ui = tmp / "ui"
    if version == BASE:
        archive = subprocess.check_output(
            ["git", "archive", BASE, str(UI.relative_to(ROOT))], cwd=ROOT, timeout=15
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(tmp, filter="data")
        (tmp / UI.relative_to(ROOT)).rename(ui)
    else:
        shutil.copytree(UI, ui)
    for path in (ui / "NamePoll.qml", ui / "NameTrail.qml"):
        if path.exists():
            path.write_text(path.read_text().replace("Date.now()", "app.nowMs"))
    trail = ", namePoll.trail.ticker" if (ui / "NameTrail.qml").exists() else ""
    qml = _radio(ui).replace("Date.now()", "root.nowMs")
    qml = qml.replace("http://radio.example/live.mp3", url)
    source = tmp / "Listen.qml"
    source.write_text(qml + LISTEN.replace("@TRAIL@", trail))
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(source)))
    if component.isError():
        raise RuntimeError(component.errorString())
    return component


def _reader(path: Path, url: str) -> Callable[[int, str, list[bytes], float], None]:
    # reader.py normally calls main() on import. Supply the ICY bytes directly.
    scope = {}
    with patch.object(sys, "argv", [str(path), url, ""]):
        exec(path.read_text().rpartition("\nmain()")[0], scope)
    return scope["_report"]


def _measure(tmp: Path, version: str, station: Station | None) -> None:
    url = station.url("/live.mp3") if station else "http://127.0.0.1/live.mp3"
    engine = QQmlEngine()
    warnings = []
    engine.warnings.connect(warnings.extend)
    component = _component(tmp, version, url, engine)
    player: Any = component.create()
    reader = tmp / "ui/reader.py"
    report = _reader(reader, url)
    start = time.monotonic()
    count = 0
    delays: dict[int, float | None] = {}
    print(version, flush=True)
    for sec in range(241):
        name = f"Band - Song {(sec + FIRST_AGE) // 20}"
        if station:
            time.sleep(max(0, start + sec - time.monotonic()))
            station.answers["*"] = titled(name.encode())
        command = player.tick(sec)
        heard = player.heard()
        # A question in flight never holds up a press.
        player.gesture(sec)
        shown = time.monotonic()
        if command:
            assert player.property("_icyQueryUrl") == url, "asked the wrong source"
            previous = player.property("trackTitle")
            if station:
                reply = subprocess.check_output(
                    [sys.executable, str(reader), url, ""],
                    text=True,
                    timeout=10,
                    env={
                        **os.environ,
                        "NO_PROXY": "127.0.0.1",
                        "no_proxy": "127.0.0.1",
                    },
                )
                player.setProperty("nowMs", 1000000 + (time.monotonic() - start) * 1000)
            else:
                with redirect_stdout(io.StringIO()) as output:
                    report(200, str(METAINT), [blocks(name.encode())], time.monotonic())
                reply = output.getvalue()
            player.answer(command, reply)
            if player.property("trackTitle") != previous:
                shown = time.monotonic()
            count += 1
        if not sec:
            count = 0
            if station:
                station.asked.clear()
        if heard >= 0:
            song, age = divmod(int(heard) + FIRST_AGE, 20)
            if not age:
                delays[song] = None
            if (
                song in delays
                and delays[song] is None
                and player.property("trackTitle") == f"Song {song}"
            ):
                delays[song] = age + heard % 1 + (shown - start - sec if station else 0)
        if sec in PHASES:
            phase = PHASES[sec]
            assert not warnings and len(delays) == (0 if phase == "pause" else 3), phase
            times = ["missing" if d is None else f"{d:.2f}s" for d in delays.values()]
            if station:
                count = len({n for n, _ in station.asked})
                station.asked.clear()
            print(f"{phase:8} {count:2} ICY/min   {' '.join(times)}", flush=True)
            count = 0
            delays.clear()


def main() -> None:
    """Run the same station and gestures on both versions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true")
    local = parser.parse_args().local
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QGuiApplication([])
    for version in (BASE, "working tree"):
        with (
            tempfile.TemporaryDirectory() as tmp,
            closing(Station()) if local else nullcontext() as station,
        ):
            _measure(Path(tmp), version, station)
    app.quit()


if __name__ == "__main__":
    main()

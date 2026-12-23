# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A media key reaches the widget at once, the second and the third as well.

main.qml's command watcher, with its timer and its gate, runs against the real
executable engine, the real launcher and the real bridge on a session bus of
its own. The keys are pressed the way the desktop presses them, as calls on
that bus.

inotifywait is not there. Up to 2026.45 the widget waited on it, and
without it asked every second and a half: a key answered up to 1.5 s late on
every computer that had not installed the optional inotify-tools.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"


def _lifted(main: str) -> str:
    blocks = []
    for opening in (r"    MprisCommandGate \{\n        id: mprisCmdGate\n",
                    r"    CommandRunner \{\n        id: mprisCmdReader\n",
                    r"    Timer \{\n        id: mprisWatchRearm\n"):
        found = re.search(rf"(?ms)^{opening}.*?^    \}}", main)
        assert found, opening
        blocks.append(found[0])
    return "\n".join(blocks)


HARNESS = """
import QtQuick
import QtTest
import org.kde.plasma.plasma5support as P5Support
import "ui"

TestCase {
    id: root
    name: "MediaKeys"
    readonly property string _mprisStateFile: "@DIR@/arp-mpris-state-7.json"
    readonly property string _mprisCmdFile: "@DIR@/arp-mpris-cmd-7.txt"
    readonly property string daemon: "mpris.py @DIR@/arp-mpris-state-7.json"
    property bool _mprisStarted: false
    property var handled: []
    property int watches: 0
    property var names: ({})
    property int serial: 0
    property var answers: ({})
    function nextSeq() { return ++serial }
    function _handleMprisCommand(cmd) { handled.push({cmd: cmd, at: Date.now()}) }
@BLOCKS@

    P5Support.DataSource {
        id: shell
        engine: "executable"
        connectedSources: []
        onNewData: (name, data) => { disconnectSource(name); root.answers[name] = data["exit code"] }
    }
    Connections {
        target: mprisCmdReader
        function onNewData(sourceName, data) { root.watches++; root.names[sourceName] = true }
    }

    // One shell line, waited for.
    function run(line) {
        var named = line + " # " + nextSeq()
        shell.connectSource(named)
        tryVerify(function() { return root.answers[named] !== undefined }, 5000, line)
        return answers[named]
    }
    // What main.qml does: the launcher, and the first watch when it answers. The bridge itself comes up later.
    function bridge() {
        _mprisStarted = true
        compare(run(mprisCmdGate.startLine("@UI@/start-mpris.sh", _mprisStateFile, _mprisCmdFile)), 0)
        watches = 0
        mprisCmdReader.watchNow()
        compare(run("for i in $(seq 100); do dbus-send --session --print-reply --dest=org.freedesktop.DBus / "
                    + "org.freedesktop.DBus.GetNameOwner string:org.mpris.MediaPlayer2.onair.instance7 >/dev/null 2>&1 "
                    + "&& exit 0; sleep 0.03; done; exit 1"), 0)
        wait(300)
    }
    function send(word) {
        shell.connectSource("dbus-send --session --type=method_call --dest=org.mpris.MediaPlayer2.onair.instance7 "
                            + "/org/mpris/MediaPlayer2 org.mpris.MediaPlayer2.Player." + word + " # " + nextSeq())
    }
    function press(word) {
        var sent = Date.now(), before = handled.length
        send(word)
        tryVerify(function() { return root.handled.length > before }, 3000, word + " was never obeyed")
        compare(handled[handled.length - 1].cmd, word)
        return handled[handled.length - 1].at - sent
    }
    function watching() { return mprisCmdReader.connectedSources.length }

    function init() { failOnWarning(/ReferenceError|TypeError|is not defined/) }
    function cleanup() {
        _mprisStarted = false
        mprisWatchRearm.stop()
        run("pkill -f '^python3 .*" + daemon + "'")
        run("pkill -f 'head -n 1 .*" + _mprisCmdFile + "'")
        wait(200)
        handled = []
    }

    function test_every_key_is_obeyed_at_once() {
        bridge()
        var delays = [press("PlayPause")]
        wait(300); delays.push(press("Next"))
        wait(300); delays.push(press("Previous"))
        wait(300)
        console.log("delays", delays.join(" "), "watches", watches)
        for (var i = 0; i < delays.length; i++)
            verify(delays[i] < 500, "key " + (i + 1) + " waited " + delays[i] + " ms")
        // One answer per key: an old answer handed back again and again is a busy loop.
        verify(watches <= 4, watches + " watch answers for three keys")
    }

    // Two keys a hair apart: the second lands while the first is being handed on.
    function test_a_key_between_two_watches_is_not_left_lying() {
        bridge()
        _mprisStarted = false
        run("pkill -f 'head -n 1 .*" + _mprisCmdFile + "'")
        wait(200)
        compare(watching(), 0)
        run("dbus-send --session --print-reply --dest=org.mpris.MediaPlayer2.onair.instance7 /org/mpris/MediaPlayer2 "
            + "org.mpris.MediaPlayer2.Player.Next >/dev/null")
        _mprisStarted = true
        var asked = Date.now()
        mprisCmdReader.watchNow()
        tryVerify(function() { return root.handled.length === 1 }, 3000, "the key was never obeyed")
        verify(handled[0].at - asked < 500, "it waited " + (handled[0].at - asked) + " ms")
        wait(600)
        compare(handled.length, 1, "obeyed twice")
    }

    function test_one_watch_at_a_time() {
        bridge()
        mprisCmdReader.watchNow()     // a revived bridge asks again while the watch still waits
        wait(100)
        compare(watching(), 1, "two watches on one pipe")
        press("PlayPause")
        wait(300)
        compare(watching(), 1)
    }

    // A bridge that dies lets its watch go, and the next one is not asked for in a circle.
    function test_a_revived_bridge_is_heard_at_once() {
        bridge()
        run("pkill -f '^python3 .*" + daemon + "'")
        wait(1500)
        verify(watches <= 2, watches + " watch answers while no bridge was there")
        compare(watching(), 1, "nobody waits for the next bridge")
        bridge()
        verify(press("Next") < 500)
        compare(watching() <= 1, true, "two watches after the revive")
    }

    // Another widget's start clears away the files of a bridge that died, the pipe with them. The next
    // bridge makes a new pipe, and the watch must not be left waiting on the old one.
    function test_a_pipe_cleared_by_another_widget_costs_no_key() {
        bridge()
        run("touch -d '2 minutes ago' '" + _mprisStateFile + "'")
        run("pkill -f '^python3 .*" + daemon + "'")
        wait(1500)
        compare(watching(), 1, "nobody waits for the next bridge")
        compare(run("bash '@UI@/start-mpris.sh' '@DIR@/arp-mpris-state-8.json' '@DIR@/arp-mpris-cmd-8.txt'"), 0)
        run("pkill -f '^python3 .*mpris.py @DIR@/arp-mpris-state-8.json'")
        compare(run("[ -e '" + _mprisCmdFile + ".wake' ]"), 1, "the other widget left the pipe where it was")
        bridge()
        verify(press("Next") < 500)
        verify(press("PlayPause") < 500)
    }

    // A shell that crashed leaves its watch behind, waiting on the pipe the next session takes over.
    function test_the_watch_of_a_crashed_shell_takes_no_key() {
        run("mkfifo -m 600 '" + _mprisCmdFile + ".wake'")
        run("setsid -f sh -c \\"timeout 900 head -n 1 '" + _mprisCmdFile + ".wake'; :\\" >/dev/null 2>&1 </dev/null")
        compare(run("sleep 0.2; pgrep -f '^head -n 1 .*" + _mprisCmdFile + "'"), 0, "no such watch to begin with")
        bridge()
        verify(press("Next") < 500)
        verify(press("PlayPause") < 500)
    }

    // No pipe to wait on: a key is late, never lost, and the shell is not run in a circle.
    function test_without_the_pipe_the_file_is_read_about_once_a_second_data() {
        return [{tag: "no pipe", spoil: "rm -f"}, {tag: "a plain file in its place", spoil: "f() { rm -f \\"$1\\"; : > \\"$1\\"; }; f"}]
    }
    function test_without_the_pipe_the_file_is_read_about_once_a_second(row) {
        bridge()
        _mprisStarted = false
        run("pkill -f 'head -n 1 .*" + _mprisCmdFile + "'")
        run(row.spoil + " '" + _mprisCmdFile + ".wake'")
        _mprisStarted = true
        watches = 0
        names = {}
        mprisCmdReader.watchNow()
        wait(2500)
        verify(watches >= 2 && watches <= 3, watches + " watches in 2.5 s")
        // The engine keeps every name it was ever given. One a second would be 86,400 a day.
        compare(Object.keys(names).length, 1, "a new name for every look")
        verify(press("Next") < 1500)
    }
}
"""


def test_media_keys(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    for tool in ("dbus-run-session", "dbus-send"):
        if shutil.which(tool) is None:
            pytest.skip(f"no {tool}")
    probe = "import dbus, dbus.mainloop.glib; from gi.repository import GLib"
    if subprocess.run(["python3", "-c", probe], capture_output=True, check=False).returncode != 0:
        pytest.skip("no python-dbus or PyGObject")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    # A computer without inotify-tools: the name answers what a shell answers for a command it cannot find.
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "inotifywait").write_text("#!/bin/sh\nexit 127\n")
    (tools / "inotifywait").chmod(0o755)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    qml = HARNESS.replace("@BLOCKS@", _lifted((UI / "main.qml").read_text(encoding="utf-8")))
    (tmp_path / "tst_keys.qml").write_text(qml.replace("@DIR@", str(run_dir)).replace("@UI@", str(UI)))
    run = subprocess.run(["dbus-run-session", "--", runner, "-input", str(tmp_path / "tst_keys.qml")],
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PATH": f"{tools}{os.pathsep}{os.environ.get('PATH', '/usr/bin')}"},
                         capture_output=True, text=True, errors="replace", timeout=120, check=False)
    if "plasma5support\" is not installed" in run.stdout + run.stderr:
        pytest.skip("no Plasma5Support QML module")
    sys.stdout.write(run.stdout[-4000:])
    assert run.returncode == 0, run.stdout + run.stderr

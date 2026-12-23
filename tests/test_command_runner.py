# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A command's engine lives no longer than the command.

Plasma adds the name of every finished command to every executable DataSource
that is alive and never takes it out again. Measured with 3000 commands of 300
characters, eight idle engines and one in use: 6.7 MB grew to 135 MB, and a
round of 1000 commands from 8 s to 48 s, until the panel was restarted.
CommandRunner makes one engine for one command and lets it go with the answer.
These run it against the real executable engine.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

SHELL = """
    property var codes: ({})
    property int serial: 0
    // Other widgets on the panel hold engines of their own, so an engine of this kind is never alone there.
    P5Support.DataSource {
        id: neighbour
        engine: "executable"
        connectedSources: []
        onNewData: (name, data) => { disconnectSource(name); root.codes[name] = data["exit code"] }
    }
    // One shell line, waited for.
    function shell(line) {
        var named = line + " # " + (++serial)
        neighbour.connectSource(named)
        tryVerify(function() { return root.codes[named] !== undefined }, 5000, line)
        return codes[named]
    }
    // A command that does not end, and writes down which process it is.
    function held(tag) { return "echo $$ > '@DIR@/" + tag + ".pid'; exec sleep 60" }
    function started(tag) {
        tryVerify(function() { return root.shell("[ -s '@DIR@/" + tag + ".pid' ]") === 0 }, 5000, tag + " never started")
    }
    function gone(tag) {
        tryVerify(function() { return root.shell("kill -0 $(cat '@DIR@/" + tag + ".pid')") !== 0 }, 3000,
                  tag + " is still running")
    }
    // A destroyed object is not null to the reference that held it, it only has nothing left to read.
    function released(engine, what) {
        tryVerify(function() { return engine.objectName !== "commandEngine" }, 2000, what)
    }
"""

RUNNER = """
import QtQuick
import QtTest
import org.kde.plasma.plasma5support as P5Support
import "ui"

TestCase {
    id: root
    name: "CommandRunner"
    property var answers: []
    Component { id: another; CommandRunner {} }
    // A widget that says goodbye from its teardown, the way main.qml does.
    Component {
        id: leaving
        Item {
            property string word
            CommandRunner { id: own }
            Component.onDestruction: own.connectSource("echo " + word + " > '@DIR@/farewell'")
        }
    }
    CommandRunner {
        id: runner
        onNewData: (name, data) => root.answers.push({name: name, out: String(data["stdout"]), code: data["exit code"]})
    }
@SHELL@
    function engine(of) { return findChild(of, "commandEngine") }
    function nothingLeft() {
        tryVerify(function() { return root.engine(runner) === null }, 2000, "an engine outlived its command")
        compare(runner.connectedSources.length, 0)
    }

    function init() {
        answers = []
        failOnWarning(/\\.qml:\\d+|QQml|createObject|Cannot create/)
    }

    function test_every_command_is_answered_once_and_leaves_no_engine() {
        for (var i = 0; i < 300; i++) {
            runner.connectSource("printf %s " + i + "; exit " + (i % 4))
            tryVerify(function() { return root.answers.length > i }, 5000, "command " + i + " was never answered")
        }
        wait(100)
        compare(answers.length, 300)
        for (var j = 0; j < 300; j++) {
            compare(answers[j].name, "printf %s " + j + "; exit " + (j % 4))
            compare(answers[j].out, String(j))
            compare(answers[j].code, j % 4)
        }
        nothingLeft()
    }

    function test_forty_at_once_and_one_stopped_before_its_answer() {
        var names = []
        for (var i = 0; i < 40; i++) {
            names.push("sleep 0.3; printf %s " + i)
            runner.connectSource(names[i])
        }
        compare(runner.connectedSources.length, 40)
        verify(engine(runner) !== null, "the engines are not where this test looks for them")
        runner.disconnectSource(names[17])
        compare(runner.connectedSources.length, 39)
        tryVerify(function() { return root.answers.length === 39 }, 10000)
        wait(500)
        var said = answers.map(function(a) { return Number(a.out) }).sort(function(a, b) { return a - b })
        compare(said.length, 39)
        for (var j = 0; j < 39; j++) compare(said[j], j < 17 ? j : j + 1)
        nothingLeft()
    }

    function test_a_command_still_running_is_not_started_again() {
        var line = "echo x >> '@DIR@/once'; sleep 0.3"
        runner.connectSource(line)
        runner.connectSource(line)
        compare(runner.connectedSources.length, 1)
        tryVerify(function() { return root.answers.length === 1 }, 5000)
        wait(400)
        compare(answers.length, 1)
        compare(shell("[ $(wc -l < '@DIR@/once') -eq 1 ]"), 0, "it ran twice")
        nothingLeft()
    }

    // The engine answers a name it has just answered from its cache, inside connectSource itself.
    function test_the_same_command_asked_again_from_the_handler() {
        var line = "printf again", got = 0, inside = false
        var again = function(name, data) {
            if (++got !== 1) return
            runner.connectSource(name)
            inside = got === 2
        }
        runner.newData.connect(again)
        runner.connectSource(line)
        tryVerify(function() { return got === 2 }, 5000, "the second run went away with the first")
        wait(300)
        runner.newData.disconnect(again)
        compare(got, 2)
        verify(inside, "the engine no longer answers inside connectSource: that road is not tested")
        nothingLeft()
    }

    function test_a_name_asked_again_later_runs_again() {
        var line = "date +%s%N"
        runner.connectSource(line)
        tryVerify(function() { return root.answers.length === 1 }, 5000)
        wait(50)
        runner.connectSource(line)
        tryVerify(function() { return root.answers.length === 2 }, 5000)
        verify(answers[0].out !== answers[1].out, "the old answer was handed back")
        nothingLeft()
    }

    function test_a_stopped_command_leaves_no_process() {
        runner.connectSource(held("stopped"))
        started("stopped")
        verify(engine(runner) !== null)
        runner.disconnectSource("a name nobody asked for")
        compare(runner.connectedSources.length, 1)
        runner.disconnectSource(held("stopped"))
        gone("stopped")
        wait(300)
        compare(answers.length, 0, "a stopped command still answered")
        nothingLeft()
    }

    function test_a_runner_destroyed_while_two_run_leaves_nothing() {
        var doomed = another.createObject(root)
        var heard = 0
        doomed.newData.connect(function() { heard++ })
        doomed.connectSource(held("first"))
        doomed.connectSource(held("second"))
        started("first")
        started("second")
        var one = engine(doomed)
        verify(one !== null)
        doomed.destroy()
        gone("first")
        gone("second")
        released(one, "the engine outlived its runner")
        compare(heard, 0)
    }

    function test_a_command_sent_while_the_widget_goes_is_still_run() {
        leaving.createObject(root, {word: "farewell"}).destroy()
        tryVerify(function() { return root.shell("grep -qx farewell '@DIR@/farewell'") === 0 }, 5000,
                  "the command of a teardown was lost")
    }
}
"""

# The settings pages against stand-ins, as tst_stationspage and tst_appearancepage drive them.
PAGES = """
import QtQuick
import QtTest
import org.kde.plasma.plasma5support as P5Support

TestCase {
    id: root
    name: "CommandRunnerPages"
    when: windowShown
    width: 900
    height: 900
    visible: true

    property QtObject plasmoid: QtObject {
        property int formFactor: 0
        property QtObject configuration: QtObject {
            property string servers: "[]"
            property real speedfactor: 1
            property real defaultVolume: 0.5
            function writeConfig() {}
        }
    }
    function i18n(s) {
        var out = s
        for (var i = 1; i < arguments.length; i++) out = out.replace("%" + i, arguments[i])
        return out
    }
    function i18nc(c, s) { return s }
    function i18np(one, many, n) { return (n === 1 ? one : many).replace("%1", n) }
@SHELL@
    function runnersOf(item, found) {
        if (item && item.connectSource !== undefined) found.push(item)
        var kids = item.data || []
        for (var i = 0; i < kids.length; i++)
            if (kids[i]) runnersOf(kids[i], found)
        return found
    }

    function init() { failOnWarning(/ReferenceError|TypeError|createObject|Cannot create/) }

    function test_ten_openings_leave_no_engine_data() {
        return [{tag: "stations", page: "configGeneral.qml", given: {cfg_servers: "[]"}},
                {tag: "appearance", page: "configAppearance.qml", given: {cfg_downloadDir: "/dev/null/x"}}]
    }
    function test_ten_openings_leave_no_engine(row) {
        var made = Qt.createComponent(Qt.resolvedUrl("ui/config/" + row.page))
        compare(made.status, Component.Ready, made.errorString())
        for (var round = 0; round < 10; round++) {
            var page = made.createObject(root, Object.assign({width: 800, height: 850}, row.given))
            verify(page !== null)
            var runners = runnersOf(page, [])
            verify(runners.length > 0, "no runner on the page")
            var engines = []
            for (var i = 0; i < runners.length; i++) {
                var tag = row.tag + round + "-" + i
                runners[i].connectSource(held(tag))
                started(tag)
                engines.push(findChild(runners[i], "commandEngine"))
                verify(engines[i] !== null)
            }
            page.destroy()
            for (var j = 0; j < engines.length; j++) {
                gone(row.tag + round + "-" + j)
                released(engines[j], "an engine outlived its page")
            }
        }
    }
}
"""


def _run(tmp_path: Path, name: str, harness: str) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / name).write_text(harness.replace("@SHELL@", SHELL).replace("@DIR@", str(work)))
    run = subprocess.run([runner, "-input", str(tmp_path / name)],
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=240, check=False)
    missing = re.search(r'module "([\w.]+)" (?:version \S+ )?is not installed', run.stdout + run.stderr)
    if missing:
        pytest.skip(f"no QML module {missing[1]}")
    sys.stdout.write(run.stdout[-4000:])
    assert run.returncode == 0, run.stdout + run.stderr


def test_the_runner_keeps_its_contract(tmp_path: Path) -> None:
    _run(tmp_path, "tst_runner.qml", RUNNER)


def test_settings_pages_leave_no_engine(tmp_path: Path) -> None:
    _run(tmp_path, "tst_pages.qml", PAGES)


def test_only_the_runner_makes_a_command_engine() -> None:
    """One DataSource kept for life anywhere is the whole leak again."""
    holders = [qml.relative_to(UI).as_posix() for qml in sorted((ROOT / "package").rglob("*.qml"))
               if re.search(r"""(?:engine|dataEngine)\s*[:=]\s*["']executable["']""", qml.read_text(encoding="utf-8"))]
    assert holders == ["CommandRunner.qml"], "an executable engine outside the runner: %s" % holders

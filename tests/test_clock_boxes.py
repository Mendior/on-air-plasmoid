# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The wake-up and recording clocks, in the desktop style Plasma draws them with.

The boxes used to change a time behind the typist's back. 25 typed for the hour
left 02 on the dial, 75 for the minute left 07, and no minute past 55 could be
typed at all, so 58 became 05 or 55 and the alarm rang at another time.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest


def declaration(source: str, name: str) -> str:
    """The whole object declared with `id: name`, braces and all."""
    start = source.rfind("\n", 0, source.rfind("{", 0, source.index(f"id: {name}\n"))) + 1
    depth = 0
    for match in re.finditer(r"[{}]", source[start:]):
        depth += 1 if match[0] == "{" else -1
        if depth == 0:
            return source[start:start + match.end()]
    raise AssertionError(f"{name} never closes")


def test_the_clocks_keep_the_time_they_are_given(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    face = (ui / "FullRepresentation.qml").read_text(encoding="utf-8")
    timers = re.search(r"(?ms)^        Flickable \{\n            id: timersPage\b.*?^        \}", face)
    assert timers
    show = declaration(face, "podAlarmHH") + "\n" + declaration(face, "podAlarmMM")
    case = tmp_path / "tst_clockboxes.qml"
    case.write_text("""
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"

Item {
    id: root
    width: 700
    height: 1600
    property color accent: "green"
    property color accentText: "green"
    property var alarms: []
    property var recSchedules: []
    property int sleepRemainingSec: 0
    function _pad2(v) { return String(v).padStart(2, "0") }
    function canRecordUrl(url) { return true }
    function sleepFormatted() { return "" }
    function i18n(s, arg) { return arg === undefined ? s : s.replace("%1", arg) }
    ListModel {
        id: stationsModel
        ListElement { name: "First"; hostname: "https://first.example/" }
    }
""" + timers[0] + """
    Binding { target: timersPage; property: "width"; value: root.width }
    Binding { target: timersPage; property: "height"; value: 1500 }
    // The boxes of "Wake up with this show", out of their popup.
    RowLayout {
        y: 1530
""" + show + """
    }
    TextInput { id: elsewhere; y: 1570; width: 100 }

    TestCase {
        name: "ClockBoxes"
        when: windowShown
        function initTestCase() {
            root.Window.window.requestActivate()
            tryVerify(() => root.Window.window.active)
            compare(timersPage.visible, true)
        }
        function hours() { return { "wake-up": alarmHH, "recording": schedHH, "show": podAlarmHH } }
        function minutes() { return { "wake-up": alarmMM, "recording": schedMM, "show": podAlarmMM } }
        function two(n) { return String(n).padStart(2, "0") }
        // The keyboard comes to the box, the digits go in.
        function enter(box) {
            elsewhere.forceActiveFocus()
            box.contentItem.forceActiveFocus(Qt.TabFocusReason)
            verify(box.activeFocus, "the keyboard did not reach the box")
        }
        function type(keys) { for (const key of keys) keyClick(key) }
        function leave() { elsewhere.forceActiveFocus() }
        // The time is what "Add" and "Set" read, so it counts before the
        // keyboard leaves as well as after.
        function holds(box, n, what) {
            compare(box.value, n, what + ", still in the box")
            leave()
            compare(box.value, n, what + ", after leaving")
            compare(box.contentItem.text, two(n), what + ", as shown")
        }

        function test_every_minute_typed_is_kept_data() {
            return Object.entries(minutes()).map(([name, box]) => ({ tag: name, box: box }))
        }
        function test_every_minute_typed_is_kept(data) {
            for (let n = 0; n < 60; n++) {
                for (const keys of n < 10 ? [String(n), two(n)] : [String(n)]) {
                    data.box.value = n === 30 ? 15 : 30
                    enter(data.box)
                    type(keys)
                    holds(data.box, n, "typed " + keys)
                }
            }
        }
        function test_every_hour_typed_is_kept_data() {
            return Object.entries(hours()).map(([name, box]) => ({ tag: name, box: box }))
        }
        function test_every_hour_typed_is_kept(data) {
            for (let n = 0; n < 24; n++) {
                for (const keys of n < 10 ? [String(n), two(n)] : [String(n)]) {
                    data.box.value = n === 7 ? 9 : 7
                    enter(data.box)
                    type(keys)
                    holds(data.box, n, "typed " + keys)
                }
            }
        }

        function test_a_number_that_is_no_time_changes_nothing_data() {
            const rows = []
            for (const [name, box] of Object.entries(hours()))
                for (const [before, keys] of [[7, "24"], [7, "25"], [7, "99"], [7, "075"], [2, "25"], [23, "30"]])
                    rows.push({ tag: name + " hour " + keys + " over " + before, box: box, before: before, keys: keys })
            for (const [name, box] of Object.entries(minutes()))
                for (const [before, keys] of [[30, "60"], [30, "75"], [30, "99"], [58, "60"], [7, "75"], [0, "90"]])
                    rows.push({ tag: name + " minute " + keys + " over " + before, box: box, before: before, keys: keys })
            return rows
        }
        function test_a_number_that_is_no_time_changes_nothing(data) {
            data.box.value = data.before
            enter(data.box)
            type(data.keys)
            compare(data.box.contentItem.text, two(data.before), "typed " + data.keys + ", on the dial")
            holds(data.box, data.before, "typed " + data.keys)
        }
        // The next digits replace the time the box went back to.
        function test_the_box_takes_a_new_time_after_refusing_one_data() {
            return [{ tag: "hour", box: alarmHH, keys: "25", then: "19" },
                    { tag: "minute", box: alarmMM, keys: "75", then: "47" }]
        }
        function test_the_box_takes_a_new_time_after_refusing_one(data) {
            data.box.value = 8
            enter(data.box)
            type(data.keys)
            wait(0)
            type(data.then)
            holds(data.box, Number(data.then), "typed " + data.keys + " then " + data.then)
        }
        function test_the_dial_follows_the_box_after_refusing() {
            alarmMM.value = 30
            enter(alarmMM)
            type("99")
            keyClick(Qt.Key_Up)
            compare(alarmMM.value, 35)
            compare(alarmMM.contentItem.text, "35")
        }
        // A time typed in full is the one a later slip goes back to.
        function test_a_slip_goes_back_to_the_last_time_typed() {
            alarmMM.value = 10
            enter(alarmMM)
            type("45")
            alarmMM.contentItem.selectAll()
            type("99")
            holds(alarmMM, 45, "45, then 99")
            enter(alarmMM)
            type("5")
            keyClick(Qt.Key_Return)
            alarmMM.contentItem.selectAll()
            type("99")
            holds(alarmMM, 5, "5 and Return, then 99")
        }
        function test_an_emptied_box_keeps_its_time_data() {
            return [{ tag: "hour", box: schedHH, before: 20 }, { tag: "minute", box: schedMM, before: 58 },
                    { tag: "show minute", box: podAlarmMM, before: 45 }]
        }
        function test_an_emptied_box_keeps_its_time(data) {
            data.box.value = data.before
            enter(data.box)
            data.box.contentItem.selectAll()
            keyClick(Qt.Key_Backspace)
            compare(data.box.contentItem.text, "")
            keyClick(Qt.Key_Return)
            holds(data.box, data.before, "emptied")
        }

        // Buttons and arrows walk the five-minute grid from wherever the dial stands.
        function steps() {
            const rows = []
            for (const [name, box] of Object.entries(minutes())) {
                const round = box.wrap
                for (const [from, way, want] of [
                        [30, "up", 35], [30, "down", 25], [53, "up", 55], [53, "down", 50],
                        [58, "down", 55], [2, "down", 0], [2, "up", 5], [56, "up", round ? 0 : 56],
                        [58, "up", round ? 0 : 58], [55, "up", round ? 0 : 55], [0, "down", round ? 55 : 0],
                        [59, "down", 55], [4, "down", 0]])
                    rows.push({ tag: name + " " + from + " " + way, box: box, from: from, way: way, want: want })
            }
            for (const [name, box] of Object.entries(hours())) {
                const round = box.wrap
                rows.push({ tag: name + " hour 23 up", box: box, from: 23, way: "up", want: round ? 0 : 23 })
                rows.push({ tag: name + " hour 0 down", box: box, from: 0, way: "down", want: round ? 23 : 0 })
                rows.push({ tag: name + " hour 9 up", box: box, from: 9, way: "up", want: 10 })
            }
            return rows
        }
        function test_the_arrow_keys_data() { return steps() }
        function test_the_arrow_keys(data) {
            data.box.value = data.from
            enter(data.box)
            keyClick(data.way === "up" ? Qt.Key_Up : Qt.Key_Down)
            compare(data.box.value, data.want)
            compare(data.box.contentItem.text, two(data.want))
        }
        function test_the_buttons_data() { return steps() }
        function test_the_buttons(data) {
            elsewhere.forceActiveFocus()
            data.box.value = data.from
            mouseClick(data.box[data.way].indicator)
            compare(data.box.value, data.want)
        }
        // Held down, the button goes round the grid and never leaves it.
        function test_a_button_held_down_stays_on_the_grid() {
            const seen = []
            const note = () => seen.push(alarmMM.value)
            alarmMM.value = 3
            alarmMM.valueChanged.connect(note)
            mousePress(alarmMM.up.indicator)
            tryVerify(() => seen.length > 4, 3000)
            mouseRelease(alarmMM.up.indicator)
            alarmMM.valueChanged.disconnect(note)
            compare(alarmMM.value % 5, 0, "left on " + alarmMM.value + " by way of " + seen)
        }
        // The dial that does not go round stands at its last five, however long it is held.
        function test_a_button_held_at_the_end_data() {
            return [{ tag: "up", from: 43, way: "up", want: 55 }, { tag: "down", from: 17, way: "down", want: 0 }]
        }
        function test_a_button_held_at_the_end(data) {
            elsewhere.forceActiveFocus()
            podAlarmMM.value = data.from
            mousePress(podAlarmMM[data.way].indicator)
            wait(900)
            mouseRelease(podAlarmMM[data.way].indicator)
            compare(podAlarmMM.value, data.want)
        }
        // A step follows a typed time from where it stands.
        function test_a_step_after_typing() {
            alarmMM.value = 0
            enter(alarmMM)
            type("58")
            keyClick(Qt.Key_Up)
            compare(alarmMM.value, 0)
            keyClick(Qt.Key_Down)
            compare(alarmMM.value, 55)
            alarmMM.contentItem.selectAll()
            type("5")
            keyClick(Qt.Key_Up)
            compare(alarmMM.value, 10)
        }
        // The show's popup is the one clock that the wheel turns.
        function test_the_wheel_data() {
            return [{ tag: "up from 53", from: 53, turn: 120, want: 55 },
                    { tag: "down from 53", from: 53, turn: -120, want: 50 },
                    { tag: "up from 30", from: 30, turn: 120, want: 35 },
                    { tag: "up from 58", from: 58, turn: 120, want: 58 },
                    { tag: "down from 2", from: 2, turn: -120, want: 0 }]
        }
        function test_the_wheel(data) {
            elsewhere.forceActiveFocus()
            podAlarmMM.value = data.from
            mouseWheel(podAlarmMM, podAlarmMM.width / 2, podAlarmMM.height / 2, 0, data.turn)
            compare(podAlarmMM.value, data.want)
        }
        // A touchpad sends a notch in slices. Together they make one step, not one each.
        function test_slices_of_a_notch_make_one_step() {
            elsewhere.forceActiveFocus()
            podAlarmMM.value = 30
            const slice = angle => mouseWheel(podAlarmMM, podAlarmMM.width / 2, podAlarmMM.height / 2, 0, angle)
            slice(24)
            compare(podAlarmMM.value, 30, "one slice")
            for (let i = 0; i < 4; i++) slice(24)
            compare(podAlarmMM.value, 35, "a notch's worth")
            for (let i = 0; i < 5; i++) slice(-24)
            compare(podAlarmMM.value, 30, "and back")
        }
    }
}
""", encoding="utf-8")
    result = subprocess.run(
        [runner, "-input", str(case)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_CONTROLS_STYLE": "org.kde.desktop"},
        capture_output=True, text=True, errors="replace", timeout=90, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

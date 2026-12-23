# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Type a number into the widget's boxes, in the desktop style Plasma draws them with.

The style takes the value on every keystroke that makes a number and writes it
back with its unit, so "90" reaches the box as "9 min0". And a click on a box
reading "60 min" used to leave the old number standing: "60 min90" came out as
the longest recording there is, ten hours.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_minutes_typed_into_a_box_are_the_minutes_it_keeps(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    face = (ui / "FullRepresentation.qml").read_text(encoding="utf-8")
    timers = re.search(r"(?ms)^        Flickable \{\n            id: timersPage\b.*?^        \}", face)
    assert timers
    case = tmp_path / "tst_minutes.qml"
    case.write_text("""
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"
import "ui/RecLogic.js" as RecLogic

Item {
    id: root
    width: 700
    height: 1500
    property color accent: "green"
    property color accentText: "green"
    property var alarms: []
    property var recSchedules: []
    property int sleepRemainingSec: 0
    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property bool syncAutoCare: false
            property var syncManualOnly: false
        }
    }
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
    Binding { target: timersPage; property: "height"; value: root.height }
    TestCase {
        name: "MinuteFields"
        when: windowShown
        property var boxes: ({})
        property var pages: []

        function open(name, facts) {
            var component = Qt.createComponent(Qt.resolvedUrl("ui/config/" + name))
            compare(component.status, Component.Ready, component.errorString())
            var page = component.createObject(root, Object.assign({ width: 700, height: 1500 }, facts))
            verify(page !== null)
            return page
        }
        function find(item, wanted) {
            if (wanted(item)) return item
            var kids = item.children || []
            for (var i = 0; i < kids.length; i++) {
                var hit = find(kids[i], wanted)
                if (hit) return hit
            }
            return null
        }
        function initTestCase() {
            root.Window.window.requestActivate()
            tryVerify(() => root.Window.window.active)
            var automation = open("configAutomation.qml", { cfg_timeshiftEnabled: true, cfg_autoRetry: true })
            var recording = open("configRecording.qml", { cfg_recordFormat: "copy" })
            pages = [timersPage, automation, recording]
            boxes = {
                "Duration": schedDuration,
                "Buffer up to": find(automation, it => it.hasOwnProperty("valueFromText") && it.to === 240),
                "Max length": find(recording, it => it.hasOwnProperty("valueFromText") && it.to === 1440),
                "Start hour": schedHH,
                "Volume": alarmVolume,
                "Tries": find(automation, it => it.hasOwnProperty("valueFromText") && it.to === 10)
            }
            for (const name in boxes) verify(boxes[name], "no box called " + name)
        }
        // Into the box the way a hand gets there, Tab by Tab round the page that
        // holds it.
        function tabInto(box, back) {
            for (const page of pages) page.visible = find(page, it => it === box) !== null
            box.contentItem.nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
            for (let n = 0; n < 40 && !box.activeFocus; n++) {
                if (back) keyClick(Qt.Key_Backtab, Qt.ShiftModifier)
                else keyClick(Qt.Key_Tab)
            }
            verify(box.activeFocus)
        }
        function test_typed_over_the_old_number_data() {
            var rows = []
            for (const name of ["Duration", "Buffer up to", "Max length"])
                for (const minutes of [60, 75, 90, 120, 240, 600])
                    if (minutes <= boxes[name].to)
                        rows.push({ tag: name + " " + minutes, box: boxes[name], minutes: minutes })
            return rows
        }
        function test_typed_over_the_old_number(data) {
            for (const back of [false, true]) {
                data.box.value = data.box.from
                tabInto(data.box, back)
                for (const key of String(data.minutes)) keyClick(key)
                keyClick(Qt.Key_Tab)
                compare(data.box.value, data.minutes, back ? "after Shift+Tab" : "after Tab")
            }
        }
        // A click brings the keyboard as well, wherever in the box it lands.
        function test_typed_after_a_click_data() {
            const typed = { "Duration": 90, "Buffer up to": 90, "Max length": 90,
                            "Start hour": 15, "Volume": 55, "Tries": 7 }
            var rows = []
            for (const spot of [0.02, 0.3, 0.6, 0.95])
                for (const name in typed)
                    rows.push({ tag: name + " at " + spot, box: boxes[name], spot: spot, typed: typed[name] })
            return rows
        }
        function test_typed_after_a_click(data) {
            const field = data.box.contentItem
            for (const page of pages) page.visible = find(page, it => it === data.box) !== null
            // A busy panel can hand over the click and the first digit together.
            for (const together of [false, true]) {
                data.box.value = data.box.to
                field.nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
                verify(!field.activeFocus)
                mouseClick(field, field.width * data.spot, field.height / 2)
                verify(field.activeFocus)
                if (!together) wait(0)
                for (const key of String(data.typed)) keyClick(key)
                keyClick(Qt.Key_Tab)
                compare(data.box.value, data.typed, together ? "in one go" : "after the click")
            }
        }
        // Qt places the cursor and then gives the focus. The other order must do too.
        function test_a_cursor_placed_after_the_focus() {
            const field = schedDuration.contentItem
            for (const page of pages) page.visible = page === timersPage
            schedDuration.value = 60
            field.nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
            field.forceActiveFocus(Qt.MouseFocusReason)
            field.cursorPosition = field.length
            field.deselect()
            wait(0)
            keyClick("9")
            keyClick("0")
            keyClick(Qt.Key_Tab)
            compare(schedDuration.value, 90)
        }
        function test_the_half_rewritten_text_is_read_whole_data() {
            return [{ tag: "Duration" }, { tag: "Buffer up to" }, { tag: "Max length" }]
        }
        function test_the_half_rewritten_text_is_read_whole(data) {
            var box = boxes[data.tag]
            compare(box.valueFromText("9 min0", box.locale), 90)
            compare(box.valueFromText("12 min0", box.locale), 120)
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

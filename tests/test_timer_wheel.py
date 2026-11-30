# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Send wheel events to the controls of the shipped Timers page in Plasma's desktop style."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_scrolling_over_timer_fields_preserves_the_draft(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    face = (ui / "FullRepresentation.qml").read_text()
    page = re.search(r"(?ms)^        Flickable \{\n            id: timersPage\b.*?^        \}", face)
    assert page
    case = tmp_path / "tst_timerwheel.qml"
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
    width: 620
    height: 230
    property color accent: "green"
    property color accentText: "green"
    property var alarms: []
    property var recSchedules: []
    property int sleepRemainingSec: 0
    function _pad2(v) { return String(v).padStart(2, "0") }
    function canRecordUrl(url) { return true }
    function sleepFormatted() { return "" }
    function i18n(s, arg) { return arg === undefined ? s : s.arg(arg) }
    ListModel {
        id: stationsModel
        ListElement { name: "First"; hostname: "https://first.example/" }
        ListElement { name: "Second"; hostname: "https://second.example/" }
        ListElement { name: "Third"; hostname: "https://third.example/" }
    }
""" + page[0] + """
    Binding { target: timersPage; property: "width"; value: root.width }
    Binding { target: timersPage; property: "height"; value: root.height }
    TestCase {
        name: "TimerFormWheel"
        when: windowShown
        function test_scroll_data() {
            return [
                {tag: "Alarm station", field: alarmStation}, {tag: "Recording station", field: schedStation},
                {tag: "Alarm hour", field: alarmHH}, {tag: "Recording hour", field: schedHH},
                {tag: "Alarm minute", field: alarmMM}, {tag: "Recording minute", field: schedMM},
                {tag: "Alarm volume", field: alarmVolume}, {tag: "Recording duration", field: schedDuration},
                {tag: "Alarm repeat", field: alarmRepeat}, {tag: "Recording repeat", field: schedRepeat},
                {tag: "Alarm day", field: alarmWeekday}, {tag: "Recording day", field: schedWeekday}
            ]
        }
        function test_scroll(data) {
            alarmRepeat.currentIndex = schedRepeat.currentIndex = 2
            const field = data.field
            const prop = "currentIndex" in field ? "currentIndex" : "value"
            if (prop === "currentIndex") field.currentIndex = 1
            root.forceActiveFocus()
            waitForPolish(timersCol)
            const limit = timersPage.contentHeight - timersPage.height
            const centre = field.mapToItem(timersPage.contentItem, field.width / 2, field.height / 2)
            timersPage.contentY = Math.max(0, Math.min(limit, centre.y - timersPage.height / 2))
            const start = timersPage.contentY
            const before = field[prop]
            verify(field.visible && !field.activeFocus)
            mouseWheel(field, field.width / 2, field.height / 2, 0, start >= limit ? 120 : -120)
            compare(field[prop], before, "scrolling changed the field")
            tryVerify(() => Math.abs(timersPage.contentY - start) > 1, 1000, "the form did not scroll")
            tryVerify(() => !timersPage.moving)
        }
    }
}
""")
    result = subprocess.run(
        [runner, "-input", str(case)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_CONTROLS_STYLE": "org.kde.desktop"},
        capture_output=True, text=True, timeout=45, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

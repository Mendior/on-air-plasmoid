# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The trash cans that act on a second click, driven by a real mouse."""

import os
import threading
from pathlib import Path

import pytest
from qmlblocks import UI, block, run_qml

HARNESS = """
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import "ui"
import "ui/PathLogic.js" as PathLogic
import "ui/PodcastLogic.js" as PodcastLogic

Item {
    id: root
    width: 200
    height: 80
    property color accent: "green"
    property color accentTextOn: "black"
    property var deleted: []
    property var model: ({name: "Deep House Lounge", hostname: "http://127.0.0.1/live"})
    function i18n(s) { return s }
    function stopWithFade() {}
    function removeStation(row, name, hostname) { deleted.push(name) }
    function deletePodcastDownload(fileName) { deleted.push(fileName) }
    function btForget(mac) { deleted.push(mac) }
    property string _btConnectingMac: ""
    property string _btPairingMac: ""
    QtObject {
        id: executable
        function exec(command) { root.deleted.push(command) }
    }
    Item {
        id: listItem
        property bool hovered: true
        property bool isKeyboardCurrent: false
        property bool revealed: true
        property bool rowEditing: true
        property int targetIndex: 0
    }
    Item {
        id: fileItem
        property string filePath: "/music/Song.mp3"
        property bool isThisPlaying: false
    }
    Item {
        id: fileHover
        property bool hovered: true
    }
    Item {
        id: podDlRow
        property bool hovered: true
        property string fileName: "episode.mp3"
    }
    Item {
        id: btRowHover
        property bool hovered: true
    }
    Item { id: btRowDelegate }
    QtObject {
        id: btRow
        property string mac: "AA:BB:CC:00:00:01"
    }
    RowLayout {
        anchors.centerIn: parent
        BUTTON
    }
    TestCase {
        name: "Trash"
        when: windowShown

        function test_a_double_click_leaves_the_question_standing() {
            const trash = TRASH
            tryVerify(() => trash.visible && trash.width > 0)
            waitForRendering(trash, 150)
            mouseDoubleClickSequence(trash)
            compare(root.deleted.length, 0, "a double click deleted")
            verify(trash.armed, "the first click of the pair asked nothing")
            wait(Qt.styleHints.mouseDoubleClickInterval + 100)
            mouseClick(trash)
            compare(root.deleted.length, 1, "a second, separate click did not delete")
        }

        // One wording everywhere, and it has its translations.
        function test_the_question_is_the_same_everywhere() {
            const trash = TRASH
            tryVerify(() => trash.visible && trash.width > 0)
            waitForRendering(trash, 150)
            wait(Qt.styleHints.mouseDoubleClickInterval + 100)
            trash.armed = false
            mouseClick(trash)
            compare(trash.tooltipText, "Click again to confirm removal")
        }
    }
}
"""


@pytest.mark.parametrize(
    ("source", "button"),
    [("MediaListItem.qml", "removeButton"), ("FullRepresentation.qml", "fileRemoveBtn"),
     ("FullRepresentation.qml", "podDlRemoveBtn"), ("FullRepresentation.qml", "btForgetBtn")],
    ids=["station row", "library file", "downloaded episode", "paired speaker"],
)
def test_a_double_click_deletes_nothing(tmp_path: Path, source: str, button: str) -> None:
    trash = block((UI / source).read_text(encoding="utf-8"), f"id: {button}")
    run_qml(tmp_path, HARNESS.replace("BUTTON", trash).replace("TRASH", button))


# KDE's double-click time can be set to two seconds. Taken as it stood, two
# clicks a second apart were one gesture, and nothing could be deleted.
SLOW_CLICKS = """
        function test_half_a_second_apart_is_two_clicks() {
            if (Qt.styleHints.mouseDoubleClickInterval !== 2000)
                skip("no KDE platform theme here to carry the setting")
            const trash = TRASH
            tryVerify(() => trash.visible && trash.width > 0)
            waitForRendering(trash, 150)
            wait(Qt.styleHints.mouseDoubleClickInterval + 100)
            trash.armed = false
            root.deleted = []
            mouseDoubleClickSequence(trash)
            compare(root.deleted.length, 0, "a double click deleted")
            wait(550)
            mouseClick(trash)
            compare(root.deleted.length, 1, "a separate click did not delete")
        }
"""


@pytest.mark.parametrize(
    ("source", "button"),
    [("MediaListItem.qml", "removeButton"), ("FullRepresentation.qml", "fileRemoveBtn"),
     ("FullRepresentation.qml", "podDlRemoveBtn"), ("FullRepresentation.qml", "btForgetBtn")],
    ids=["station row", "library file", "downloaded episode", "paired speaker"],
)
def test_a_slow_double_click_setting_does_not_stop_the_delete(
    tmp_path: Path, source: str, button: str
) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "kdeglobals").write_text("[KDE]\nDoubleClickInterval=2000\n")
    trash = block((UI / source).read_text(encoding="utf-8"), f"id: {button}")
    harness = HARNESS.replace('name: "Trash"\n        when: windowShown\n',
                              'name: "Trash"\n        when: windowShown\n' + SLOW_CLICKS)
    assert harness != HARNESS
    printed = run_qml(tmp_path, harness.replace("BUTTON", trash).replace("TRASH", button),
                      QT_QPA_PLATFORMTHEME="kde", XDG_CONFIG_HOME=str(tmp_path / "config"))
    if "SKIP" in printed:
        pytest.skip("no KDE platform theme here to carry the setting")


# A list read from a folder keeps its rows when the folder changes and gives
# them other files. A question asked about one file was answered on the next.
FOLDER = """
import QtQuick
import QtQuick.Layouts
import QtTest
import Qt.labs.folderlistmodel
import org.kde.kirigami as Kirigami
import "ui"
import "ui/PathLogic.js" as PathLogic
import "ui/PodcastLogic.js" as PodcastLogic

Item {
    id: root
    width: 200
    height: 400
    property color accent: "green"
    property color accentTextOn: "black"
    property var deleted: []
    function i18n(s) { return s }
    function stopWithFade() {}
    function deletePodcastDownload(fileName) { deleted.push(fileName) }
    QtObject {
        id: executable
        function exec(command) { root.deleted.push(command) }
    }
    FolderListModel {
        id: files
        showDirs: false
        sortField: FolderListModel.SORT
        nameFilters: ["*.mp3"]
        folder: "MUSIC"
    }
    ListView {
        id: view
        anchors.fill: parent
        model: files
        delegate: Item {
            id: DELEGATE
            required property string fileName
            required property string filePath
            readonly property bool isThisPlaying: false
            property bool hovered: true
            property alias trash: BUTTONID
            width: view.width
            height: 50
            RowLayout {
                anchors.fill: parent
                BUTTON
            }
            Item {
                id: fileHover
                property bool hovered: true
            }
        }
    }
    TestCase {
        name: "Folder"
        when: windowShown

        function ask(name) {
            const request = new XMLHttpRequest()
            request.open("PUT", "SIGNAL" + name, false)
            request.send("1")
        }
        function named(command, file) { return String(command).indexOf(file) !== -1 }

        function test_the_question_is_about_the_file_and_not_the_row_data() {
            return [CASES]
        }
        function test_the_question_is_about_the_file_and_not_the_row(data) {
            tryCompare(files, "count", 3, 5000)
            tryVerify(() => view.itemAtIndex(1) !== null && view.itemAtIndex(1).trash.width > 0)
            waitForRendering(view, 150)
            const row = view.itemAtIndex(1)
            const asked = row.fileName
            const at = row.trash.mapToItem(root, row.trash.width / 2, row.trash.height / 2)
            mouseClick(root, at.x, at.y)
            verify(row.trash.armed, "the first click asked nothing")
            ask(data.tag)
            tryVerify(() => files.count === data.count && view.itemAtIndex(1) !== null
                            && view.itemAtIndex(1).fileName !== asked, 5000)
            const now = view.itemAtIndex(1)
            wait(Qt.styleHints.mouseDoubleClickInterval + 100)
            mouseClick(root, at.x, at.y)
            compare(root.deleted.length, 0, "one click deleted " + now.fileName)
            verify(now.trash.armed, "no new question for " + now.fileName)
            wait(Qt.styleHints.mouseDoubleClickInterval + 100)
            mouseClick(root, at.x, at.y)
            compare(root.deleted.length, 1)
            verify(named(root.deleted[0], now.fileName), root.deleted[0])
            verify(!named(root.deleted[0], asked), root.deleted[0])
        }
    }
}
"""


class _Folder:
    """Three files, and a hand that changes them when the test asks: a file
    XHR writes beside the folder is the request."""

    def __init__(self, tmp: Path, top: str) -> None:
        self.path = tmp / "Music"
        self.path.mkdir()
        for age, name in enumerate(("c.mp3", "b.mp3", "a.mp3")):
            self.put(name, 1_700_000_000 - 100 * age)
        self.changes = {
            # A recording that has just ended, newest of all and first by name.
            "added": lambda: self.put("0.mp3", 1_700_000_100),
            "removed": lambda: (self.path / top).unlink(),
            # The oldest file written again: the same names in another order.
            "touched": lambda: self.put("a.mp3", 1_700_000_100),
            # One gone and one come: as many rows as before.
            "swapped": lambda: (self.put("d.mp3", 1_699_999_000), (self.path / top).unlink()),
        }
        self.done = threading.Event()
        self.hand = threading.Thread(target=self._watch, args=(tmp,))

    def put(self, name: str, when: int) -> None:
        (self.path / name).write_bytes(b"x")
        os.utime(self.path / name, (when, when))

    def _watch(self, tmp: Path) -> None:
        while not self.done.wait(0.02):
            for name, change in self.changes.items():
                request = tmp / ("ask-" + name)
                if request.exists():
                    request.unlink()
                    change()


@pytest.mark.parametrize(
    ("button", "delegate", "sort", "change", "count"),
    [
        ("fileRemoveBtn", "fileItem", "Time", "added", 4),
        ("fileRemoveBtn", "fileItem", "Time", "removed", 2),
        ("fileRemoveBtn", "fileItem", "Time", "touched", 3),
        ("fileRemoveBtn", "fileItem", "Time", "swapped", 3),
        ("podDlRemoveBtn", "podDlRow", "Name", "added", 4),
        ("podDlRemoveBtn", "podDlRow", "Name", "removed", 2),
        ("podDlRemoveBtn", "podDlRow", "Name", "swapped", 3),
    ],
)
def test_a_question_does_not_pass_to_the_file_that_takes_the_row(
    tmp_path: Path, button: str, delegate: str, sort: str, change: str, count: int
) -> None:
    trash = block((UI / "FullRepresentation.qml").read_text(encoding="utf-8"), f"id: {button}")
    # The first row is the newest file in My Music, the first name in Podcasts.
    folder = _Folder(tmp_path, "c.mp3" if sort == "Time" else "a.mp3")
    folder.hand.start()
    try:
        run_qml(
            tmp_path,
            FOLDER.replace("BUTTONID", button).replace("BUTTON", trash).replace("DELEGATE", delegate)
            .replace("MUSIC", folder.path.as_uri()).replace("SIGNAL", (tmp_path / "ask-").as_uri())
            .replace("SORT", sort).replace("CASES", '{ tag: "%s", count: %d }' % (change, count)),
            QML_XHR_ALLOW_FILE_WRITE="1",
        )
    finally:
        folder.done.set()
        folder.hand.join()


# The alarm and schedule rows and the show's wake-up button, on the Timers and
# podcast pages. All three removed a time somebody had set, on one click.
TIMES = """
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"

Item {
    id: root
    width: 600
    height: 200
    property color accent: "green"
    property color accentTextOn: "black"
    property color accentText: "green"
    property var removed: []
    property var alarms: []
    property var recSchedules: []
    property string podcastEpisodesFor: "https://one.example/feed"
    function i18n(s, a) { return a === undefined ? s : s.replace("%1", a) }
    function _pad2(v) { return String(v).padStart(2, "0") }
    function removeAlarm(i) { removed.push("alarm " + i); alarms = alarms.filter((a, n) => n !== i) }
    function removeRecSchedule(i) { removed.push("schedule " + i); recSchedules = recSchedules.filter((a, n) => n !== i) }
    function time(hh, url) {
        return { hh: hh, mm: 30, repeat: "daily", weekday: 1, volumePct: 40, durationMin: 60,
                 station: "Station " + hh, url: url, nextRun: 1797912000000 }
    }
    QtObject { id: podcastPage; property bool showingEpisodes: true }
    QtObject {
        id: podAlarmPopup
        property int opened: 0
        function open() { opened++ }
    }
    ColumnLayout {
        width: parent.width
        ALARMS
        SCHEDULES
        SHOW
    }
    TestCase {
        name: "Times"
        when: windowShown

        readonly property int clickTime: Qt.styleHints.mouseDoubleClickInterval

        function init() {
            root.alarms = [root.time(6, "podcast:https://one.example/feed"),
                           root.time(7, "podcast:https://two.example/feed")]
            root.recSchedules = [root.time(20, "http://127.0.0.1/a"), root.time(21, "http://127.0.0.1/b")]
            root.podcastEpisodesFor = "https://one.example/feed"
            root.removed = []
            podAlarmPopup.opened = 0
            wait(clickTime + 50)
        }
        function rowTrash(repeater, n) {
            tryVerify(() => repeater.itemAt(n) !== null && repeater.itemAt(n).width > 0)
            const row = repeater.itemAt(n)
            for (let i = 0; i < row.children.length; i++)
                if (row.children[i].iconName === "edit-delete") return row.children[i]
            fail("no trash on row " + n)
        }
        function button(which) {
            const found = which === "alarm" ? rowTrash(ALARMREPEATER, 1)
                        : which === "schedule" ? rowTrash(SCHEDULEREPEATER, 1) : podAlarmBtn
            waitForRendering(found, 150)
            return found
        }
        function test_one_click_asks_and_a_second_removes_data() {
            return [{ tag: "alarm", want: "alarm 1" }, { tag: "schedule", want: "schedule 1" },
                    { tag: "show", want: "alarm 0" }]
        }
        function test_one_click_asks_and_a_second_removes(data) {
            const trash = button(data.tag)
            mouseDoubleClickSequence(trash)
            compare(root.removed.join(), "", "a double click removed it")
            compare(trash.tooltipText, "Click again to confirm removal")
            compare(podAlarmPopup.opened, 0)
            wait(clickTime + 100)
            mouseClick(trash)
            compare(root.removed.join(), data.want)
        }
        // Setting the show's alarm takes nothing away and needs no question.
        function test_a_show_without_an_alarm_opens_on_one_click() {
            root.podcastEpisodesFor = "https://three.example/feed"
            mouseClick(button("show"))
            compare(podAlarmPopup.opened, 1)
            compare(root.removed.join(), "")
        }
        // A question about one show is not answered on the next.
        function test_the_question_does_not_follow_to_another_show() {
            const clock = button("show")
            mouseClick(clock)
            verify(clock.armed)
            root.podcastEpisodesFor = "https://two.example/feed"
            verify(!clock.armed)
            wait(clickTime + 100)
            mouseClick(clock)
            compare(root.removed.join(), "")
        }
    }
}
"""


def test_an_alarm_or_a_schedule_is_removed_on_the_second_click(tmp_path: Path) -> None:
    face = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")
    alarms = block(face, "model: root.alarms").replace("Repeater {", "Repeater {\n            id: alarmRows", 1)
    schedules = block(face, "model: root.recSchedules").replace("Repeater {", "Repeater {\n            id: schedRows", 1)
    run_qml(tmp_path, TIMES.replace("ALARMS", alarms).replace("SCHEDULES", schedules)
            .replace("SHOW", block(face, "id: podAlarmBtn"))
            .replace("ALARMREPEATER", "alarmRows").replace("SCHEDULEREPEATER", "schedRows"))

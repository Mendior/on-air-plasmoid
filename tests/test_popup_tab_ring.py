# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Walk Tab round the popup, with its five pages side by side as they are.

The pages are stand-ins with two buttons each, but the line that names each page
and the one that names the view holding them are taken from
FullRepresentation.qml, and with them whatever they say about keys and input.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

PAGES = ("listPage", "nowPlayingFlick", "libraryPage", "podcastPage", "timersPage")


def test_only_what_is_on_screen_takes_keys(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    face = (ui / "FullRepresentation.qml").read_text(encoding="utf-8")
    head = {}
    for name in PAGES:
        found = re.findall(r"(?m)^            id: %s\b.*$" % name, face)
        assert len(found) == 1, "the page %s is not where it was" % name
        head[name] = found[0].strip()
    view = re.findall(r"(?m)^        id: swipeView\b.*$", face)
    assert len(view) == 1, "the view of the pages is not where it was"
    extra = {
        "listPage": "Item { id: stationView; property bool dragActive: false }",
        "libraryPage": "MouseArea { id: histGrip; Layout.fillWidth: true; implicitHeight: 40; preventStealing: true }",
    }
    pages = "".join(
        '            ColumnLayout {\n                %s\n                objectName: "page %s"\n'
        '                Stop { objectName: "%s" }\n                Round { objectName: "%s round" }\n'
        '                %s\n            }\n'
        % (head[name], name, name, name, extra.get(name, ""))
        for name in PAGES
    )
    case = tmp_path / "tst_tabring.qml"
    case.write_text("""
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.extras as PlasmaExtras
import "ui"
import "ui/ViewLogic.js" as ViewLogic

Item {
    id: root
    width: 400
    height: 300
    property var pressed: []
    property var heard: []    // keys that came up to the popup's own handler
    property color accent: "green"
    property color accentTextOn: "black"
    component Stop: PlasmaComponents3.Button { onClicked: root.pressed.push(objectName) }
    // The popup's own round button, which answers Enter as well as Space.
    component Round: CircleButton { onClicked: root.pressed.push(objectName) }
    // Seated as PopupFace seats the face, itself a focus scope.
    FocusScope {
        anchors.fill: parent
        focus: true
        PlasmaExtras.Representation {
            anchors.fill: parent
            focus: true
            Keys.onPressed: event => root.heard.push(event.key)
            ColumnLayout {
                anchors.fill: parent
                Stop { id: tab; objectName: "tab" }
                // The tab bar as the header has it, outside the pages.
                PlasmaComponents3.TabBar {
                    id: tabs
                    Layout.fillWidth: true
                    onCurrentIndexChanged: if (swipeView.currentIndex !== currentIndex) swipeView.currentIndex = currentIndex
                    Connections {
                        target: swipeView
                        function onCurrentIndexChanged() { tabs.currentIndex = swipeView.currentIndex }
                    }
                    Repeater {
                        model: 5
                        PlasmaComponents3.TabButton { focusPolicy: Qt.TabFocus }
                    }
                }
                PlasmaComponents3.SwipeView {
                    """ + view[0].strip() + """
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
""" + pages + """
                }
                Stop { objectName: "footer" }
            }
        }
    }
    TestCase {
        name: "TabRing"
        when: windowShown
        readonly property var pages: [listPage, nowPlayingFlick, libraryPage, podcastPage, timersPage]
        readonly property var names: ["listPage", "nowPlayingFlick", "libraryPage", "podcastPage", "timersPage"]

        function initTestCase() {
            root.Window.window.requestActivate()
            tryVerify(() => root.Window.window.active)
        }
        function show(index) {
            swipeView.currentIndex = index
            tryVerify(() => Math.abs(swipeView.contentItem.contentX - index * swipeView.width) < 1)
        }
        // A button still held, or a flick still landing, would take the next
        // test's page away from it.
        function cleanup() {
            mouseRelease(root, 1, 1, Qt.LeftButton)
            tryVerify(() => !swipeView.contentItem.moving)
        }
        function init() {
            stationView.dragActive = false
            show(0)
            root.pressed = []
        }
        function test_the_ring_holds_the_page_on_screen_data() {
            return names.map((name, i) => ({ tag: name, index: i }))
        }
        function test_the_ring_holds_the_page_on_screen(data) {
            show(data.index)
            tab.forceActiveFocus(Qt.TabFocusReason)
            var seen = []
            for (let n = 0; n < 16; n++) {
                keyClick(Qt.Key_Tab)
                const name = root.Window.window.activeFocusItem.objectName
                if (name && !name.startsWith("page ") && seen.indexOf(name) < 0) seen.push(name)
                verify(!name.startsWith("page ") || name === "page " + data.tag, "Tab went to " + name)
            }
            compare(seen.sort(), [data.tag, data.tag + " round", "footer", "tab"].sort())
        }
        // From the tab button round to it again.
        function turn() {
            const stops = []
            do {
                keyClick(Qt.Key_Tab)
                stops.push(root.Window.window.activeFocusItem)
            } while (stops[stops.length - 1] !== tab && stops.length < 40)
            return stops
        }
        function test_every_turn_stops_in_the_same_places_data() {
            return test_the_ring_holds_the_page_on_screen_data()
        }
        // The view of the pages is a focus scope. As a stop of its own it gave
        // the keys back to the button they had last left from, and from the
        // second turn on that one button was all of the page.
        function test_every_turn_stops_in_the_same_places(data) {
            show(data.index)
            tab.forceActiveFocus(Qt.TabFocusReason)
            const first = turn(), second = turn(), third = turn()
            compare(second.map(String), first.map(String))
            compare(third.map(String), first.map(String))
            compare(first.indexOf(swipeView), -1, "the view of the pages was a stop")
            const names = first.map(item => item.objectName)
            // Landing on the view hands the keys on, so it can show as its page.
            verify(!names.some(name => name.startsWith("page ")), names.join())
            verify(names.indexOf(data.tag) >= 0, names.join())
            verify(names.indexOf(data.tag + " round") >= 0, names.join())
        }
        function test_space_and_enter_press_what_the_keys_stand_on() {
            tab.forceActiveFocus(Qt.TabFocusReason)
            turn()
            turn()
            for (let n = 0; n < 16 && root.Window.window.activeFocusItem.objectName !== "listPage round"; n++)
                keyClick(Qt.Key_Tab)
            compare(root.Window.window.activeFocusItem.objectName, "listPage round")
            keyClick(Qt.Key_Return)
            keyClick(Qt.Key_Enter)
            keyClick(Qt.Key_Space)
            compare(root.pressed, ["listPage round", "listPage round", "listPage round"])
        }
        function test_only_the_page_at_rest_is_live() {
            for (let at = 0; at < 5; at++) {
                show(at)
                compare(pages.map(p => p.enabled), [0, 1, 2, 3, 4].map(i => i === at))
            }
        }
        function test_a_slide_greys_nothing_it_is_showing() {
            const list = swipeView.contentItem
            var seen = []
            const look = () => {
                if (list.contentX > 20 && list.contentX < swipeView.width - 20)
                    seen.push(listPage.enabled && nowPlayingFlick.enabled)
            }
            list.contentXChanged.connect(look)
            show(1)
            list.contentXChanged.disconnect(look)
            verify(seen.length > 0, "the slide was never seen on its way")
            compare(seen.indexOf(false), -1)
        }
        function test_a_swipe_greys_nothing_it_is_showing() {
            const y = swipeView.height - 20
            mousePress(swipeView, 300, y, Qt.LeftButton)
            for (let x = 290; x >= 100; x -= 10) mouseMove(swipeView, x, y, -1, Qt.LeftButton)
            verify(swipeView.contentItem.contentX > 20, "the drag did not move the pages")
            verify(listPage.enabled && nowPlayingFlick.enabled)
            verify(!libraryPage.enabled)
            mouseRelease(swipeView, 100, y, Qt.LeftButton)
        }
        function test_a_page_left_behind_keeps_no_keys() {
            findChild(listPage, "listPage").forceActiveFocus(Qt.TabFocusReason)
            keyClick(Qt.Key_Space)
            compare(root.pressed, ["listPage"])
            show(2)
            root.heard = []
            keyClick(Qt.Key_Space)
            keyClick(Qt.Key_Down)
            compare(root.pressed, ["listPage"], "Space pressed a button nobody can see")
            compare(root.heard, [Qt.Key_Space, Qt.Key_Down], "the keys did not come back to the popup")
        }
        function test_arrow_keys_on_the_tab_bar_turn_the_pages() {
            tabs.itemAt(0).forceActiveFocus(Qt.TabFocusReason)
            for (const [key, at] of [[Qt.Key_Right, 1], [Qt.Key_Right, 2], [Qt.Key_Left, 1]]) {
                keyClick(key)
                tryCompare(swipeView, "currentIndex", at)
                tryCompare(pages[at], "enabled", true)
            }
        }
        function test_a_row_being_dragged_keeps_its_page_live() {
            stationView.dragActive = true
            show(2)
            verify(listPage.enabled, "the drag would be cancelled under the hand")
            stationView.dragActive = false
            verify(!listPage.enabled)
        }
        function test_a_held_divider_keeps_its_page_live() {
            show(2)
            mousePress(histGrip, 5, 5)
            show(0)
            verify(libraryPage.enabled, "the drag would be cancelled under the hand")
            mouseRelease(histGrip, 5, 5)
            verify(!libraryPage.enabled)
        }
    }
}
""", encoding="utf-8")
    result = subprocess.run(
        [runner, "-input", str(case)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_CONTROLS_STYLE": "org.kde.desktop"},
        capture_output=True, text=True, errors="replace", timeout=240, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

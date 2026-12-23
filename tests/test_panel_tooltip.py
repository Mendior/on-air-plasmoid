# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The panel icon's tooltip: against an open and a closed popup, and what it
makes of the names it is given."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from qmlblocks import UI, block, run_qml


def test_no_tooltip_stays_over_the_open_popup(tmp_path: Path) -> None:
    panel = (UI / "CompactRepresentation.qml").read_text(encoding="utf-8")
    panel = panel.replace("import org.kde.plasma.plasmoid\n", 'import "ui"\n')
    panel = panel.replace('import "', 'import "ui/').replace('import "ui/ui"', 'import "ui"')
    (tmp_path / "Panel.qml").write_text(panel.replace("Plasmoid.", "shell."))
    run_qml(tmp_path, """
import QtQuick
import QtTest

Item {
    id: root
    width: 200
    height: 40
    property bool expanded: false
    property string title: "Radio"
    property string currentStation: "Station"
    property string trackArtist: ""
    property string trackTitle: ""
    property bool recording: false
    property bool thrifty: true
    property bool _casting: false
    property bool _wantsPlaying: false
    property bool _tsPaused: false
    property bool tsShifted: false
    property var _pausedFile: null
    property color accent: "green"
    property color accentBright: "green"
    function i18n(s, a, b) { return String(s).replace("%1", a).replace("%2", b) }
    function isPlaying() { return false }
    QtObject {
        id: shell
        property int formFactor: 2
        property string title: "On Air"
        property QtObject metaData: QtObject { property string description: "Internet radio" }
        property QtObject configuration: QtObject {
            property bool panelShowTrack: false
            property int panelTextWidth: 10
            property string icon: "audio-radio-symbolic"
            property string iconFallback: "radio-symbolic"
        }
    }
    Panel { id: panel; width: 40; height: 40 }

    TestCase {
        name: "PanelTip"
        when: windowShown
        property bool shown: false

        function hover() {
            mouseMove(root, 150, 20)
            mouseMove(panel, 10, 10)
        }

        function test_the_tip_follows_the_popup() {
            let tip = null
            for (const child of panel.children)
                if (child.toolTipVisibleChanged !== undefined)
                    tip = child
            tip.toolTipVisibleChanged.connect(visible => shown = visible)
            hover()
            tryVerify(() => shown, 3000, "no tip with the popup closed")
            root.expanded = true
            tryVerify(() => !shown, 3000, "the tip stayed over the open popup")
            hover()
            wait(1000)
            verify(!shown, "hovering the panel icon put a tip over the open popup")
            root.expanded = false
            hover()
            tryVerify(() => shown, 3000, "the tip did not come back")
            tip.hideImmediately()
        }
    }
}
""")


def test_the_tip_shows_a_name_as_it_is_written(tmp_path: Path) -> None:
    """The names go through main.qml's own two lines into Plasma's own tip. A
    name can look like markup, and the tip has to show it as text."""
    asked: list[str] = []

    class Pictures(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Pictures)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    main = (UI / "main.qml").read_text(encoding="utf-8")
    lines = "\n".join(block(main, marker) for marker in ("toolTipMainText: {", "toolTipSubText: {"))
    lines = lines.replace("Plasmoid.", "shell.")
    for name in ("toolTipMainText", "toolTipSubText"):
        lines = lines.replace(name + ": {", "readonly property string " + name + ": {")
    try:
        run_qml(tmp_path, """
import QtQuick
import QtTest
import org.kde.plasma.core as PlasmaCore
import "ui/NameGuard.js" as NameGuard

Item {
    id: root
    width: 600
    height: 400
    property bool onOrKept: true
    property var _pausedFile: null
    property bool _casting: false
    property string _castName: ""
    property string title: "On Air"
    property string currentStation: ""
    property string trackArtist: ""
    property string trackTitle: ""
    function i18n(s, a) { return String(s).replace("%1", a) }
    QtObject {
        id: shell
        property string title: "On Air"
        property QtObject metaData: QtObject { property string description: "Internet radio" }
    }
LINES
    // The part of a ToolTipArea that Plasma's tip reads.
    Item {
        id: area
        property string mainText: root.toolTipMainText
        property string subText: root.toolTipSubText
        property int textFormat: Text.PlainText
        property string icon: ""
        property string image: ""
    }
    PlasmaCore.DefaultToolTip { id: tip }
    // Shows that pictures are asked for at all while this runs.
    Text { textFormat: Text.AutoText; text: '<img src="BASE/control">' }

    TestCase {
        name: "PanelTipText"
        when: windowShown
        function test_the_names_are_shown_as_written_data() {
            return [
                {tag: "station", station: 'Radio <img src="BASE/station">', song: ""},
                {tag: "casting", station: '<img src="BASE/casting">', song: "", cast: "Kitchen"},
                {tag: "blank after the bracket", station: '&lt; < img src="BASE/blank">', song: ""},
                {tag: "song", station: "Station", song: '<img src="BASE/song">'}]
        }
        function test_the_names_are_shown_as_written(data) {
            tip.toolTip = null
            root.currentStation = data.station
            root.trackTitle = data.song
            root._casting = !!data.cast
            root._castName = data.cast || ""
            tip.toolTip = area
            wait(300)
            const second = data.station + (data.cast ? " \u00b7 Casting to " + data.cast : "")
            compare(area.subText.split("\u200b").join(""), second)
            compare(area.mainText.split("\u200b").join(""), data.song !== "" ? data.song : data.station)
        }
    }
}
""".replace("LINES", lines).replace("BASE", "http://127.0.0.1:%d" % server.server_address[1]))
    finally:
        server.shutdown()
    assert asked == ["/control"], asked

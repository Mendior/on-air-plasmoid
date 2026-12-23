# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The panel icon's recording dot, which is on screen for as long as a
recording runs, popup open or not."""

from pathlib import Path

from qmlblocks import UI, run_qml


def test_the_recording_dot_blinks_and_rests_full(tmp_path: Path) -> None:
    panel = (UI / "CompactRepresentation.qml").read_text(encoding="utf-8")
    panel = panel.replace("import org.kde.plasma.plasmoid\n", 'import "ui"\n')
    panel = panel.replace('import "', 'import "ui/').replace('import "ui/ui"', 'import "ui"')
    # The system's animation speed cannot be set from a test.
    panel = panel.replace("Kirigami.Units.longDuration", "shell.longDuration")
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
    property bool thrifty: false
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
        property int longDuration: 200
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
        name: "RecordingDot"
        when: windowShown

        function dotIn(item) {
            for (const child of item.children) {
                if (child.radius !== undefined && child.color !== undefined && Qt.colorEqual(child.color, "#E0463C"))
                    return child
                const inner = dotIn(child)
                if (inner) return inner
            }
            return null
        }
        function full(dot) { return Math.abs(dot.opacity - 1) < 0.001 }
        function init() {
            root.recording = false
            root.thrifty = false
            shell.longDuration = 200
        }
        // Every change of opacity repaints the panel: 60 a second while it
        // breathed, about one a second as a blink.
        function test_the_dot_blinks_between_two_shades() {
            const dot = dotIn(panel)
            verify(dot !== null, "the dot was not found")
            const steps = []
            const note = () => steps.push(dot.opacity)
            dot.opacityChanged.connect(note)
            root.recording = true
            wait(2300)
            dot.opacityChanged.disconnect(note)
            verify(steps.length >= 2 && steps.length <= 3, "the dot changed " + steps.length + " times")
            compare(steps.map(at => Math.round(at * 100)), [35, 100, 35].slice(0, steps.length))
        }
        function test_the_dot_rests_full_data() {
            return [{tag: "on battery", thrifty: true, motion: 200, recording: true},
                    {tag: "animations off", thrifty: false, motion: 0, recording: true},
                    {tag: "recording over", thrifty: false, motion: 200, recording: false}]
        }
        function test_the_dot_rests_full(data) {
            const dot = dotIn(panel)
            root.recording = true
            tryVerify(() => dot.opacity < 0.9, 3000, "the dot never dimmed")
            root.thrifty = data.thrifty
            shell.longDuration = data.motion
            root.recording = data.recording
            tryVerify(() => full(dot), 100, "left dim at " + dot.opacity)
            wait(1200)
            verify(full(dot), "it blinked again, to " + dot.opacity)
        }
    }
}
""")

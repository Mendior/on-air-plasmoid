# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The state file for the media keys is written each time the widget asks for it.

A write says more than its words do. The bridge counts an episode's position
on from the moment of the last write, so a chapter touched twice needs two of
them, though both say the same. The shell that writes also looks whether the
bridge is still alive. main.qml's own start, stop, throttle and writer run
here, only the shell is a stand-in.
"""

from pathlib import Path

from qmlblocks import block, run_qml

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def _function(main: str, name: str) -> str:
    return block(main, f"    function {name}(")


HARNESS = """
import QtQuick
import QtTest
import QtMultimedia
import "ui/TransportLogic.js" as TransportLogic

TestCase {
    id: root
    name: "MprisStateWrite"

    property var sent: []
    QtObject { id: executable; function exec(cmd) { root.sent.push(String(cmd)) } }

    // What the writer reads.
    property bool on: true
    function isOn() { return on }
    property bool _casting: false
    property bool _tsPaused: false
    property var _pausedFile: null
    property var _nowPlays: ({ audible: true, preview: false, source: "http://radio.example/live", episode: "",
                               tone: "", bufferPath: "", shifted: false, casting: false, stopping: false })
    property string currentStation: "Radio Example"
    property string trackArtist: "Artist"
    property string trackTitle: "First song"
    property string trackArtUrl: ""
    property string imageurl: ""
    property string currentStationFavicon: ""
    function faviconSrc(url) { return url }
    property bool canPlay: true
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _podPlayingArt: ""
    QtObject { id: timeshift; property bool shifted: false }
    QtObject {
        id: playMusic
        property int playbackState: MediaPlayer.PlayingState
        property bool seekable: false
        property double position: 1000
        property double duration: 0
        property real playbackRate: 1
        property url source: "http://radio.example/live"
    }
    QtObject { id: playMusicOutput; property real volume: 0.5 }
    QtObject { id: stationsModel; property int count: 3 }

    // What the start and the stop need.
    property string _mprisStateFile: "/run/user/1000/arp-mpris-state-7.json"
    property string _mprisCmdFile: "/run/user/1000/arp-mpris-cmd-7.txt"
    property string _icyUrlFile: "/run/user/1000/arp-icy-src-7"
    property string _podUrlFile: "/run/user/1000/arp-pod-url-7"
    property string _icyUrlFileFor: ""
    property bool _mprisStarted: false
    QtObject { id: standInPlasmoid; property var configuration: ({ mprisEnabled: true }) }
    QtObject { id: mprisCmdGate; function arm(now) {} function startLine(a, b, c) { return ": MPRIS_START;" } }
    QtObject { id: mprisDeferredStart; property int interval: 0; function restart() {} function stop() {} }
    QtObject { id: mprisWatchRearm; function stop() {} }

@PROPS@
@FUNCTIONS@
@TIMER@

    function writes() { return root.sent.filter(cmd => cmd.indexOf(": MPRIS_WRITE;") === 0) }
    function settle() { wait(mprisStateDebounce.interval + 100) }

    function init() {
        root._mprisStop()
        root._mprisStopAtMs = 0
        root.sent = []
        root.trackTitle = "First song"
        root.on = true
        root._tsPaused = false
        root._podPlayingKey = ""
        playMusic.position = 1000
        playMusicOutput.volume = 0.5
        root._mprisStart()
        settle()
        compare(writes().length, 1, "a fresh bridge is told the state")
    }

    // The same chapter touched twice: the needle stands where it stood the first
    // time, and the desk has counted on from there since.
    function test_the_same_words_move_the_needle_again() {
        root._podPlayingKey = "episode"
        playMusic.position = 90000
        root._mprisQueueWrite()
        settle()
        root._mprisQueueWrite()
        settle()
        compare(writes().length, 3, "the second touch never reached the desk")
        compare(writes()[2], writes()[1])
    }

    // The desk is asked for by every edit of the list, playing or not, and that
    // is how a bridge that died in silence is found before a key is pressed.
    function test_an_unchanged_state_still_asks_after_the_bridge() {
        root.on = false
        root._mprisQueueWrite()
        settle()
        root._mprisQueueWrite()
        settle()
        compare(writes().length, 3, "nobody looked whether the bridge is alive")
        verify(writes()[2].indexOf("__MPRIS_GONE__") !== -1, writes()[2])
    }

    // A fade changes the volume on every frame: they share one write.
    function test_a_burst_is_one_write() {
        for (let i = 0; i < 20; i++) {
            playMusicOutput.volume = 0.5 - i / 100
            root._mprisQueueWrite()
        }
        settle()
        compare(writes().length, 2, "a fade wrote more than once")
        verify(writes()[1].indexOf('"volume":0.31') !== -1, writes()[1])
    }

    function test_what_changes_is_written_data() {
        return [
            { tag: "song", change: () => root.trackTitle = "Second song", says: '"title":"Second song"' },
            { tag: "status", change: () => { root.on = false; root._tsPaused = true }, says: '"status":"Paused"' },
            { tag: "position", change: () => playMusic.position = 90000, says: '"positionMs":90000' },
            { tag: "volume", change: () => playMusicOutput.volume = 0.25, says: '"volume":0.25' },
        ]
    }
    function test_what_changes_is_written(data) {
        data.change()
        root._mprisQueueWrite()
        settle()
        compare(writes().length, 2, "a changed " + data.tag + " was not written")
        verify(writes()[1].indexOf(data.says) !== -1, writes()[1])
    }

    // A bridge that is started again has no state file to read: the stop took
    // it away, or the bridge died and whoever cleaned up after it did.
    function test_a_bridge_started_again_is_told_again() {
        const first = writes()[0]
        root._mprisStop()
        root._mprisStopAtMs = 0
        root._mprisStart()
        settle()
        compare(writes().length, 2, "the new bridge was left without a state")
        compare(writes()[1], first)
        // As the reply handler revives one that died.
        root._mprisStarted = false
        root._mprisStart()
        settle()
        compare(writes().length, 3, "the revived bridge was left without a state")
    }
}
"""


def test_the_state_is_written_when_it_is_asked_for(tmp_path):
    main = (UI / "main.qml").read_text(encoding="utf-8")
    functions = "\n".join(_function(main, name).replace("Plasmoid.", "standInPlasmoid.")
                          for name in ("_mprisStart", "_mprisStop", "_mprisQueueWrite", "_mprisWriteState"))
    props = "\n".join(line for line in main.split("\n")
                      if line.startswith("    property double _mprisStopAtMs:"))
    timer = block(main, "        id: mprisStateDebounce")
    qml = HARNESS.replace("@PROPS@", props).replace("@FUNCTIONS@", functions).replace("@TIMER@", timer)
    run_qml(tmp_path, qml)

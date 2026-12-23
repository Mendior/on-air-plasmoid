# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""What the widget repeats on its own takes its names from a ring.

Every engine on the panel, those of other widgets too, keeps every command name
it is handed. The title read, the bitrate read, the volume read, the Bluetooth
list, the cast status question and the media key watch run for as long as
something plays or a menu stands open, so each of them may come to at most 64
names. The widget's own senders run here, only the shell is a stand-in.
"""

import re
from pathlib import Path

from qmlblocks import block, run_qml

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def _function(main: str, name: str) -> str:
    start = main.index(f"    function {name}(")
    end = main.index("\n", start)
    if main[start:end].rstrip().endswith("}"):
        return main[start:end]
    return main[start:main.index("\n    }", start) + len("\n    }")]


HARNESS = """
import QtQuick
import QtTest
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/SeqLogic.js" as SeqLogic
import "ui/TransportLogic.js" as TransportLogic

TestCase {
    id: root
    name: "PeriodicNames"

    property var sent: []
@SEQ@

    // main.qml's shell, taking down the names it is asked for.
    QtObject { id: executable; function exec(cmd) { root.sent.push(String(cmd)) } }

    // Volume and Bluetooth.
    property bool outputMenuShown: false
    property bool _casting: false
    property bool _btAvailable: true
    property bool _btListing: false
    property bool _btListAgain: false
    QtObject { id: playerWindow; property bool faceWatched: false }
    function masterRoadOf(x) { return "" }
@SINKPOLL@
@BTLIST@

    // The cast status question, from the watcher that asks it to the command.
    function _castScript() { return "/usr/share/onair/cast.py" }
@CASTEXEC@
    CastPlaybackWatcher {
        id: castPlayback
        interval: 3600000
        enabled: true
        station: "http://radio.example/live"
        targets: [{uuid: "tv", name: "TV"}]
        confirmed: ({tv: true})
@ONPROBE@
    }

    // The title read.
    property string _icyUrlFile: "/run/user/1000/arp-icy-7"
    property string _icyUrlFileFor: "http://radio.example/live"
    property string _icyQueryUrl: ""
    property string _podPlayingUrl: ""
    property string _noIcySource: ""
    property string _icyAtTitle: ""
    property string title: "Song"
    property bool _icyInFlight: false
    property int _icyUrlGen: 3
    property bool _stationPlaylist: false
    property var _titleTurn: ({})
    property bool thrifty: false
    property alias bufferRate: meter
    StandInBitrate { id: meter }
    QtObject {
        id: timeshift
        property bool shifted: false
        property string bufPath: "/run/user/1000/arp-ts-7.ogg"
        property bool fromBuffer: false
        function titlesInBuffer(url) { return fromBuffer }
    }
    QtObject { id: hitMixClock; property bool tap: false; function options(position, now) { return "" } }
    QtObject { id: playMusic; property double position: 0 }
    QtObject { id: infoTimer; function stop() {} }
    function _icyStreamTarget(url) { return url }
@TITLE@

    // The watch for media keys, on a stand-in that only takes down the names.
    property bool _mprisStarted: true
    readonly property string _mprisCmdFile: "/run/user/1000/arp-mpris-cmd-7.txt"
    function _handleMprisCommand(cmd) {}
    MprisCommandGate { id: mprisCmdGate }
@MPRIS@

    // Every name, at least twice round: no more than 64 of them, and never the same one twice in a row.
    function ringed(what, names) {
        verify(names.length >= 200, what + " sent only " + names.length)
        var seen = ({})
        for (var i = 0; i < names.length; i++) {
            seen[names[i]] = true
            if (i > 0) verify(names[i] !== names[i - 1], what + " repeated a name at once: " + names[i])
        }
        verify(Object.keys(seen).length <= 64, what + " came to " + Object.keys(seen).length + " names")
    }
    function collected(send) {
        sent = []
        for (var i = 0; i < 200; i++) send(i)
        return sent
    }
    // The global numbers move on between the reads, as they do with everything else the widget runs.
    function elsewhere() { nextSeq() }

    function test_the_volume_read() {
        ringed("the volume read", collected(function(i) { sinkMasterPoll.triggered(); elsewhere() }))
    }

    function test_the_bluetooth_list() {
        ringed("the Bluetooth list", collected(function(i) { _btListing = false; btList(); elsewhere() }))
    }

    function test_the_cast_status_question() {
        var names = collected(function(i) { castPlayback.check(); elsewhere() })
        ringed("the cast status question", names)
        // The answer is still found by the number in the name.
        var last = names[names.length - 1]
        var reply = /^: CAST_SLEEP ([0-9]+);/.exec(last)
        verify(reply !== null, last)
        compare(Number(reply[1]), castPlayback.pending)
        castPlayback.answer(Number(reply[1]), "__CAST_PLAYING__\\n")
        verify(castPlayback.playing)
    }

    function test_the_title_read_data() {
        return [{tag: "from the station", buffer: false}, {tag: "from the buffer", buffer: true}]
    }
    function test_the_title_read(data) {
        timeshift.fromBuffer = data.buffer
        var names = collected(function(i) {
            _icyInFlight = false
            _titleTurn = ({})
            getStreamInfo("http://radio.example/live", "", true)
            elsewhere()
        })
        ringed("the title read", names)
        for (var i = 0; i < names.length; i++) {
            var tag = /# ICYGEN 3 ([0-9]+)$/.exec(names[i])
            verify(tag !== null, names[i])
            verify(Number(tag[1]) < 64, names[i])
        }
    }

    // The player's progress asks for it, each half minute that no title read has done it instead.
    function test_the_bitrate_read() {
        meter.path = timeshift.bufPath
        meter.asked = []
        for (var i = 0; i < 200; i++) {
            meter._due = 0
            meter._probe = ""
            meter.refreshIfDue()
        }
        ringed("the bitrate read", meter.asked)
        verify(/ --oggbuf-info .* # bitrate [0-9]+$/.test(meter.asked[0]), meter.asked[0])
    }

    function test_the_media_key_watch() {
        sent = []
        mprisCmdReader.asked = []
        mprisCmdReader.watchNow()
        for (var i = 0; i < 200; i++) {
            tryVerify(function() { return mprisCmdReader.asked.length === i + 1 }, 2000, "no watch after answer " + i)
            mprisCmdReader.newData(mprisCmdReader.asked[i], {"stdout": "", "exit code": 0})
        }
        tryVerify(function() { return mprisCmdReader.asked.length === 201 }, 2000)
        ringed("the media key watch", mprisCmdReader.asked)
    }
}
"""

STAND_IN = """
import QtQuick

QtObject {
    property var asked: []
    signal newData(string sourceName, var data)
    function connectSource(cmd) { asked.push(cmd) }
    function disconnectSource(cmd) {}
}
"""


def test_repeated_commands_take_their_names_from_a_ring(tmp_path: Path) -> None:
    main = (UI / "main.qml").read_text(encoding="utf-8")
    rings = re.findall(r"^    property var _rings.*$", main, re.M)
    seq = "\n".join(["    property int _execSeq: 0", *rings, _function(main, "nextSeq")])
    watch = "\n".join([block(main, "id: mprisCmdReader"), block(main, "id: mprisWatchRearm")])
    watch = watch.replace("CommandRunner {", "WatchStandIn {", 1)
    meter = (UI / "BufferBitrate.qml").read_text(encoding="utf-8").replace("CommandRunner {", "WatchStandIn {", 1)
    (tmp_path / "StandInBitrate.qml").write_text(meter.replace('import "PodcastLogic.js"', 'import "ui/PodcastLogic.js"'))
    onprobe = next(line for line in main.split("\n") if line.strip().startswith("onProbe: (serial, url, devices)"))
    qml = (HARNESS.replace("@SEQ@", seq)
           .replace("@SINKPOLL@", block(main, "id: sinkMasterPoll"))
           .replace("@BTLIST@", _function(main, "btList"))
           .replace("@CASTEXEC@", _function(main, "_castExec"))
           .replace("@ONPROBE@", onprobe)
           .replace("@TITLE@", _function(main, "getStreamInfo"))
           .replace("@MPRIS@", watch))
    (tmp_path / "WatchStandIn.qml").write_text(STAND_IN)
    run_qml(tmp_path, qml)

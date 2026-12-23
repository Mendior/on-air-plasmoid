# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""When the widget asks a station for the song's name.

main.qml's player handlers, its reader commands and answers and its name poll,
run around a player that only keeps its state. The commands are recorded where
a shell would run them.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

HANDLERS = ("onSourceChanged", "onPlayingChanged", "onPositionChanged", "onMediaStatusChanged")


def _block(main: str, opening: str) -> str:
    found = re.search(rf"(?ms)^( +){opening}\n.*?^\1\}}", main)
    assert found, opening
    return found[0]


def _name_poll(main: str) -> str:
    """The instance main.qml declares, with the names it keeps for the timers."""
    lines = re.findall(r"(?m)^    (?:NamePoll \{.*\}|readonly property alias \w+: namePoll\.\w+)$", main)
    assert len(lines) == 4, lines
    return "\n".join(lines)


def _lifted(main: str) -> dict[str, str]:
    """main.qml's text for the harness, with the config behind `cfg`."""
    functions = [_block(main, rf"function {name}\([^\n]*")
                 for name in ("getStreamInfo", "_icyStreamTarget", "_routeChange", "tsPlayRelay")]
    release = re.search(r"(?m)^ +function tsReleaseDirect\(\) \{.*\}$", main)
    assert release, "tsReleaseDirect"
    functions.append(release[0])
    ack = main[main.index('            if (cmd.indexOf(": ICY_SRC;") === 0) {'):]
    ack = ack[:ack.index("\n            }\n") + len("\n            }")]
    reply = main[main.index('            if (cmd.indexOf("reader.py") < 0) return;'):]
    reply = reply[:reply.index("\n        }\n        target: executable")]
    parts = {
        "functions": "\n".join(functions),
        "handlers": "\n".join(_block(main, rf"{name}: \{{") for name in HANDLERS),
        "answer": ack + "\n" + reply,
        "timers": _name_poll(main),
    }
    return {key: text.replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle")
            for key, text in parts.items()}


HARNESS = """
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/CoverLogic.js" as CoverLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TimeshiftLogic.js" as TimeshiftLogic
import "ui/TitlePollLogic.js" as TitlePollLogic

TestCase {
    id: root
    name: "NameRoads"
    readonly property string station: "http://radio.example/live.mp3"
    readonly property string other: "http://radio.example/backup.mp3"
    readonly property string tap: "http://127.0.0.1:34567/"
    property string widgetTitle: "On Air"
    property var cfg: ({autoSwitchToPlaying: false, stationFailures: []})
    property var bufferRate: ({titleCommand: function(file, gen, serial) {
                                   return "python3 reader.py --oggbuf-info " + file + " # ICYGEN " + gen + " " + serial },
                               readInfo: function(cmd, text) { return text }})
    property var sent: []
    property int serial: 0
    property string title: "On Air"
    property string metadata: ""
    property string trackTitle: ""
    property string currentStation: "Radio"
    property bool isError: false
    property bool fadeStopInProgress: false
    property bool thrifty: false
    property int view: 0
    property bool _tsPaused: false
    property var _pausedFile: null
    property bool _qtMetaWorks: false
    property string _noIcySource: ""
    property string _icyQueryUrl: ""
    property string _icyUrlFile: "/run/x/arp-icy-src-1"
    property string _icyUrlFileFor: ""
    property int _icyUrlGen: 0
    property int _icyRouteFrom: -1
    property bool _rerouting: false
    property bool _icyInFlight: false
    property string _currentResolvedUrl: station
    property string _tsPendingSeekUrl: ""
    property bool _stationPlaylist: false
    property string _icyAtTitle: ""
    property int _icyEmptyCount: 0
    property string _icyTitled: ""
    property string _podPlayingUrl: ""
    property string _localArtForSource: ""
    property string _castFailedName: ""
    property bool _checkStationProgress: false
    property bool _favSyncedOnPlay: true
    property bool _wantsPlaying: true
    property bool _casting: false
    property string _previewUrl: ""
    property bool _alarmStandingOrder: false
    property string _healPendingUrl: ""
    property string _healBackupFor: ""
    property var _healDeadSince: ({})
    property int _healRetryAttempts: 0
    property string _currentOrigUrl: station
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property int _stallAttempts: 0
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    function nextSeq() { return ++serial }
    function _mprisQueueWrite() {}
    function _maybeSendClick() {}
    function syncFavicons() {}
    function _healCommit() {}
    function _outageOver() {}
    function _stationPlays() {}
    function i18n(s) { return s }
    QtObject { id: executable; function exec(cmd) { root.sent.push(String(cmd)) } }
    QtObject { id: artworkEngine; function artClear() {} }
    QtObject { id: podcastEngine; function upNextHeard(source) {} }
    QtObject { id: stationCare; property var problem: null; function heard(name, url) {} }
    QtObject { id: kinHunt; function advanced(pending, source, playing, position) { return false } }
    QtObject {
        id: hitMixClock
        property bool tap: false
        property real songEnd: -1
        function open(url, file, now) {}
        function options(position, now) { return tap ? " --air-delay 12.000 34.000" : "" }
        function finishSong() {}
    }
    QtObject {
        id: timeshift
        property bool shifted: false
        property bool relay: false
        property bool waitingForTap: false
        property string relayUrl: ""
        property string streamUrl: ""
        property string bufPath: ""
        property bool buffered: false
        property int _bufTitleMisses: 0
        function titlesInBuffer(url) { return buffered }
        function titleAnswer(fromBuffer, text, url) {
            if (fromBuffer) _bufTitleMisses = text === "" ? _bufTitleMisses + 1 : 0
            return false
        }
        function liveTitleSeen() {}
        function partTurned(now) { return false }
        function partEnds(now) { return false }
        function sleeveKept(now) { return false }
    }
    component Clock: QtObject {
        property bool running: false
        function stop() { running = false }
        function restart() { running = true }
    }
    Clock { id: connectWatchdog }
    Clock { id: stallTimer }
    Clock { id: healRetryTimer }
    Clock { id: autoPlayingTimer }
    Clock { id: fadeOutAnimation }
    Clock { id: relayRescue }
    Clock { id: bitrateFallbackTimer; property string fallbackUrl: "" }
    QtObject {
        id: playMusic
        property string source: ""
        property int playbackState: MediaPlayer.StoppedState
        readonly property bool playing: playbackState === MediaPlayer.PlayingState
        property int mediaStatus: MediaPlayer.LoadingMedia
        property real position: 0
        property int loops: 1
        function play() { playbackState = MediaPlayer.PlayingState }
        function stop() { playbackState = MediaPlayer.StoppedState }
@HANDLERS@
    }
@FUNCTIONS@
    function answer(cmd, stdout) {
@ANSWER@
    }
@TIMERS@

    // What a shell would have been asked, the file write answered as it goes.
    function commands(word) {
        var found = []
        for (var i = 0; i < sent.length; i++) {
            if (sent[i].indexOf(": ICY_SRC;") === 0 && sent[i] !== "answered") {
                var write = sent[i]
                sent[i] = "answered"
                answer(write, "__ICY_SRC_OK__")
            }
        }
        return sent.filter(function(c) { return c.indexOf(word) >= 0 })
    }
    function asked() { return commands("reader.py").length }

    // The order startWithFade takes: the poll is armed, the player is pointed and told to play.
    function start(url) {
        playMusic.stop(); playMusic.source = ""; playMusic.position = 0
        playMusic.mediaStatus = MediaPlayer.LoadingMedia
        playMusic.source = url
        infoTimer.restart()
        playMusic.play()
    }
    function init() {
        failOnWarning(/.?/)
        playMusic.stop(); playMusic.source = ""; playMusic.position = 0
        timeshift.shifted = false; timeshift.relay = false; timeshift.relayUrl = ""; timeshift.streamUrl = ""
        timeshift.waitingForTap = false; _currentResolvedUrl = station; currentStation = "Radio"; _icyRouteFrom = -1
        timeshift.buffered = false; timeshift._bufTitleMisses = 0; hitMixClock.tap = false
        infoTimer.stop(); fastRetryTimer.stop(); noIcyRecheck.stop()
        _qtMetaWorks = false; _noIcySource = ""; _podPlayingUrl = ""; isError = false; metadata = ""
        _icyEmptyCount = 0; _icyTitled = ""; trackTitle = ""
        sent = []
    }

    function test_the_name_is_asked_for_when_the_clock_first_moves() {
        start(station)
        compare(asked(), 0, "asked before anything played")
        playMusic.position = 40
        compare(asked(), 1, "the player plays and nobody has asked for the name")
        playMusic.position = 90; playMusic.position = 2500
        compare(asked(), 1, "every step of the clock asks again")
    }

    // Answered in between: a reader still out would hide a second question.
    function test_the_buffer_filling_after_that_asks_no_second_time() {
        start(station)
        playMusic.position = 40
        compare(asked(), 1)
        answer(commands("reader.py")[0], "Artist - Song\\t")
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        compare(asked(), 1, "one start, two questions")
    }

    function test_a_buffer_that_fills_first_asks_once() {
        start(station)
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        compare(asked(), 1)
        answer(commands("reader.py")[0], "Artist - Song\\t")
        playMusic.position = 40
        compare(asked(), 1, "one start, two questions")
    }

    function test_the_next_question_comes_a_full_step_later() {
        infoTimer.interval = 900
        start(station)
        wait(500)
        playMusic.position = 40
        compare(asked(), 1)
        answer(commands("reader.py")[0], "Artist - Song\\t")
        wait(600)                   // 1.1 s after the start, 0.6 s after the question
        compare(asked(), 1, "the start's own tick came right behind the first question")
        tryVerify(function() { return root.asked() === 2 }, 900, "the poll stopped")
    }

    function test_each_new_source_asks_once_data() {
        return [{tag: "reconnect", url: station}, {tag: "backup address", url: other}, {tag: "relay", url: tap}]
    }
    function test_each_new_source_asks_once(data) {
        start(station)
        playMusic.position = 40
        compare(asked(), 1, "the first start asks nothing")
        answer(commands("reader.py")[0], "Artist - Song\\t")
        if (data.url === tap) { timeshift.relay = true; timeshift.relayUrl = tap; timeshift.streamUrl = station }
        sent = []
        start(data.url)
        compare(asked(), 0)
        playMusic.position = 40; playMusic.position = 80
        compare(asked(), 1, "the new source waits for the poll's tick")
    }

    // The stall watchdog restarts the player on the address it already has.
    function test_a_restart_of_the_same_address_asks_again() {
        start(station)
        playMusic.position = 40
        compare(asked(), 1, "the first start asks nothing")
        answer(commands("reader.py")[0], "Artist - Song\\t")
        playMusic.stop(); playMusic.position = 0
        playMusic.source = station; playMusic.play()
        compare(asked(), 1)
        playMusic.position = 40
        compare(asked(), 2, "a new connection, and its name waits for the poll's tick")
    }

    function test_a_pause_brings_no_extra_question() {
        start(station)
        playMusic.position = 40
        compare(asked(), 1, "the first start asks nothing")
        answer(commands("reader.py")[0], "Artist - Song\\t")
        playMusic.playbackState = MediaPlayer.PausedState
        playMusic.play(); playMusic.position = 90
        compare(asked(), 1, "resuming asks anew")
    }

    function test_no_question_where_none_is_asked_now_data() {
        return [{tag: "Qt brings the titles"}, {tag: "behind live"}, {tag: "an episode"}, {tag: "a file"},
                {tag: "a failed player"}, {tag: "a station with no titles"}]
    }
    function test_no_question_where_none_is_asked_now(data) {
        start(data.tag === "a file" ? "file:///home/x/Music/song.mp3" : station)
        if (data.tag === "Qt brings the titles") _qtMetaWorks = true
        else if (data.tag === "behind live") timeshift.shifted = true
        else if (data.tag === "an episode") _podPlayingUrl = station
        else if (data.tag === "a failed player") isError = true
        else if (data.tag === "a station with no titles") { _noIcySource = station; infoTimer.stop() }
        playMusic.position = 40
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        compare(asked(), 0)
        if (data.tag === "a station with no titles") verify(!infoTimer.running, "the poll came back for it")
    }

    // HitMix keeps its poll behind live: its tap knows the air time of what is decoded.
    function test_hitmix_behind_live_is_still_asked() {
        start(station)
        timeshift.shifted = true; hitMixClock.tap = true
        playMusic.position = 40
        compare(asked(), 1)
        verify(sent[sent.length - 1].indexOf(" --air-delay 12.000") > 0)
    }

    // The stream gives way to the tap (a FLAC station's first seconds) while its answer is out.
    function release() {
        timeshift.relay = true; timeshift.relayUrl = tap; timeshift.streamUrl = station
        timeshift.waitingForTap = true
        tsReleaseDirect()
    }
    // A new source starts the player's clock from nothing.
    function tapUp() { timeshift.waitingForTap = false; playMusic.position = 0; tsPlayRelay(tap); playMusic.position = 40 }

    function test_the_answer_on_its_way_still_names_the_station_data() {
        return [{tag: "while the tap comes up"}, {tag: "after the tap plays"}]
    }
    function test_the_answer_on_its_way_still_names_the_station(data) {
        start(station)
        playMusic.position = 40
        compare(asked(), 1)
        var direct = commands("reader.py")[0]
        release()
        if (data.tag === "after the tap plays") tapUp()
        answer(direct, "Artist - Song\\t")
        compare(metadata, "Artist - Song\\t", "the name in hand was thrown away with the road")
    }

    // The tap can be up before the direct stream's reader is back, and that
    // reader's answer is this station's: a second one is a second connection.
    function test_a_change_of_road_opens_no_second_reader() {
        start(station)
        playMusic.position = 40
        var direct = commands("reader.py")[0]
        release(); tapUp()
        compare(asked(), 1, "two readers on the station at once")
        answer(direct, "Artist - Song\\t")
        infoTimer.triggered()
        compare(asked(), 2, "the poll waits for a reader that has answered")
    }

    // The writer died and nothing took over: the answer names nothing, and must
    // not be waited for either.
    function test_a_reader_kept_over_a_change_that_came_to_nothing_is_let_go() {
        start(station)
        playMusic.position = 40
        var direct = commands("reader.py")[0]
        release()
        timeshift.waitingForTap = false; timeshift.relay = false
        answer(direct, "Artist - Song\\t")
        compare(metadata, "", "a silent player was named")
        verify(!_icyInFlight, "the next question waits for an answer that has come")
    }

    function test_the_name_stays_while_the_road_changes() {
        start(station)
        playMusic.position = 40
        answer(commands("reader.py")[0], "Artist - Song\\t")
        release()
        compare(metadata, "Artist - Song\\t", "the switch to the tap took the name down")
        tapUp()
        compare(metadata, "Artist - Song\\t")
    }

    function test_a_station_chosen_while_the_tap_comes_up_takes_nothing_from_the_last() {
        start(station)
        playMusic.position = 40
        var direct = commands("reader.py")[0]
        release()
        // What the start of another station does before its own tap is up.
        _currentResolvedUrl = other; currentStation = "Other"; _icyRouteFrom = -1; metadata = ""
        timeshift.streamUrl = other; timeshift.relayUrl = "http://127.0.0.1:34568/"; timeshift.waitingForTap = false
        tsPlayRelay(timeshift.relayUrl)
        playMusic.position = 40
        answer(direct, "Artist - Song\\t")
        compare(metadata, "", "the last station named this one")
    }

    function test_the_old_stations_late_answer_names_nothing() {
        start(station)
        playMusic.position = 40
        compare(asked(), 1, "nothing was asked of the first station")
        var first = commands("reader.py")[0]
        start(other)
        playMusic.position = 40
        answer(first, "Old Artist - Old Song\\t")
        compare(metadata, "", "the station just left named the new one")
        compare(asked(), 2)
    }
}
"""


def test_a_new_start_ends_the_run_of_road_changes() -> None:
    """A station chosen while the last one's tap was coming up keeps an empty
    source, so no source change ends the run or forgets the reader out."""
    start = _block((UI / "main.qml").read_text(encoding="utf-8"), r"function startWithFade\([^\n]*")
    assert re.search(r"root\._icyRouteFrom = -1; root\._icyInFlight = false;[^\n]*\n"
                     r"        playMusic\.stop\(\);\n        playMusic\.source = \"\";", start)


def test_name_roads(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    qml = HARNESS
    for key, text in _lifted((UI / "main.qml").read_text(encoding="utf-8")).items():
        qml = qml.replace(f"@{key.upper()}@", text)
    (tmp_path / "tst_names.qml").write_text(qml)
    run = subprocess.run([runner, "-input", str(tmp_path / "tst_names.qml")],
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=60, check=False)
    assert run.returncode == 0, run.stdout + run.stderr

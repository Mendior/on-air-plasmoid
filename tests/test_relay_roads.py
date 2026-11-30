# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The applet's own start, stop, pause and live roads around the real timeshift engine.

tst_timeshiftengine holds the engine behind a mock of the applet. This is the
other half of the seam: main.qml's functions as they are written, the engine
as it is, and a player that only keeps its state. A station that plays
through the loopback tap is walked through what a listener does to it.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

FUNCTIONS = (
    "tsStationFull", "startWithFade", "stopWithFade", "tsPlayRelay", "tsPlayDirect", "tsPlayLive",
    "timeshiftPause", "timeshiftResume", "timeshiftBackToLive", "_icyStreamTarget", "_orderGiven",
    "setUserVolume", "targetVolume", "_abortSleepFade", "tsPlayBuffer",
)
ONE_LINERS = ("_orderDated", "_tsSessionOver")


def _own(main: str) -> list[str]:
    """main.qml's text for everything the cases drive, with the config behind `cfg`."""
    parts = []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        parts.append(body[0])
    for name in ONE_LINERS:
        line = re.search(rf"(?m)^ +function {name}\(.*\}}$", main)
        assert line, name
        parts.append(line[0])
    tap = re.search(r"(?m)^    readonly property bool tsOnPausableTap: .*", main)
    persist = re.search(r"(?ms)^( +)Timer \{\n +id: volumePersistTimer\n.*?^\1}", main)
    assert tap and persist
    parts += [tap[0], persist[0]]
    return [p.replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle") for p in parts]


def test_relay_roads(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    main = (UI / "main.qml").read_text()
    edge = re.search(r"(?ms)^( +)onPlayingChanged: \{.*?^\1}", main)
    assert edge
    edge_text = edge[0].replace("Plasmoid.configuration.", "cfg.")
    # The tap names its next part in a file beside its port file; the engine's own tests keep one.
    named = json.dumps(str(ROOT / "tests" / "qml" / "relay-test-port"))
    suite = tmp_path / "tst_roads.qml"
    suite.write_text("""
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/TimeshiftLogic.js" as TimeshiftLogic
import "ui/CastLogic.js" as CastLogic
import "ui/TransportLogic.js" as TransportLogic

TestCase {
    id: root
    name: "RelayRoads"
    property var cfg: ({fadeEnabled: false, fadeDuration: 0, timeshiftEnabled: true, timeshiftWindowMin: 60,
                        defaultVolume: 60, autoSwitchToPlaying: true})
    readonly property string flac: "http://s1.radio.ee/gold.flac"
    readonly property string named: """ + named + """
    property string widgetTitle: "On Air"
    property bool isError: false
    property string _friendlyError: ""
    property string _previewUrl: ""
    property string _previewCodec: ""
    property string _previewUuid: ""
    property string _previewRawUrl: ""
    property var _lastAudition: null
    property var _pausedFile: null
    property var _orphanOrder: null
    property bool recording: false
    property bool _recScheduled: false
    property bool _podStarting: false
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _podPlayingRawUrl: ""
    property string _podPlayingArt: ""
    property string _podPlayingShow: ""
    property var _castTargets: []
    property bool _casting: false
    property bool _castJoinLocal: false
    property bool _castLocalPlay: false
    property string _castCurrentUrl: ""
    property string _castFailedName: ""
    property string _noIcySource: ""
    property int _icyEmptyCount: 0
    property int _icyUrlGen: 0
    property bool _icyInFlight: false
    property bool _qtMetaWorks: false
    property string _qtMetaFirstTitle: ""
    property int _stallAttempts: 0
    property bool _tsPaused: false
    property string _tsPendingSeekUrl: ""
    property real _tsPendingSeekMs: 0
    property string title: ""
    property string currentStation: "Gold"
    property string currentStationFavicon: ""
    property string metadata: ""
    property string _alarmToneUrl: "file:///tone.ogg"
    property string _currentResolvedUrl: flac
    property bool _wantsPlaying: true
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property int _healRetryAttempts: 0
    property int _volumeOverridePct: -1
    property int _pendingUserVolumePct: -1
    property bool _pendingUserVolumeStep: false
    property real _volumeBeforeSleepFade: -1
    property bool _ownMuted: false
    property int _healSeq: 0
    property int _previewSeq: 0
    property int _resolveCallSeq: 0
    property int lastPlay: 0
    property int view: 0
    property bool fadeStopInProgress: false
    property bool ogg: true
    property var execLog: []
    property int seqN: 0
    function i18n(s) { return s }
    function exec(cmd) { execLog.push(String(cmd)) }
    function nextSeq() { return ++seqN }
    function notify(t, x, i) {}
    function tsBufferDir() { return "/home/x/.cache/onair/timeshift" }
    function tsServeScriptPath() { return "/opt/onair/relayserve.py" }
    function tsKnownKind(u) { return "" }
    function _orderLapsed() { return false }
    function _healClearPending() {}
    function _healArmRetry() {}
    function _stampPodPosition() {}
    function _flushPodPositions() {}
    function _castStopAll() {}
    function _castEnd() {}
    function castMaster() { return 0 }
    function _castSetVolume(v) {}
    function _mprisQueueWrite() {}
    function recStop() {}
    function refreshServer(i) {}
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    QtObject {
        id: playMusic
        property string source: ""
        property int playbackState: MediaPlayer.StoppedState
        readonly property bool playing: playbackState === MediaPlayer.PlayingState
        property real position: 0
        property int loops: 1
        function play() { if (source !== "") playbackState = MediaPlayer.PlayingState }
        function pause() { playbackState = MediaPlayer.PausedState }
        function stop() { playbackState = MediaPlayer.StoppedState }
""" + edge_text + """
    }
    QtObject { id: playMusicOutput; property real volume: 0.6 }
    NumberAnimation { id: sleepFadeAnimation; target: playMusicOutput; property: "volume"; to: 0; duration: 30000 }
    property var fadeOutAnimation: ({running: false, stop: function() {}})
    property var fadeInAnimation: ({stop: function() {}, restart: function() {}})
    component Clock: QtObject {
        property int interval: 0
        property bool running: false
        property int restarts: 0
        property string fallbackUrl: ""
        function stop() { running = false }
        function start() { running = true }
        function restart() { running = true; restarts++ }
    }
    Clock { id: connectWatchdog }
    Clock { id: stallTimer }
    Clock { id: relayRescue }
    Clock { id: healTimer }
    Clock { id: healRetryTimer }
    Clock { id: netResumeTimer }
    Clock { id: errorTimer }
    Clock { id: infoTimer }
    Clock { id: bitrateFallbackTimer }
    Clock { id: autoPlayingTimer }
    property var hitMixClock: ({tap: false, options: function() { return "" }})
    property var alarmEngine: ({standDown: function() {}})
    property var stationsModel: ({count: 1})
    property var streamKind: ({start: function() { return root.ogg }, proven: function() { return false }})
    TimeshiftEngine { id: timeshift; app: root; cfg: root.cfg; slideOff: true }
""" + "\n".join(_own(main)) + """
    function answer(word, out) {
        var hit = execLog.filter(function(c) { return c.indexOf(word) === 0 })
        timeshift.handleExec(hit[hit.length - 1], out, Date.now(), 0)
    }
    // A FLAC station from its row to sound: the start arms the relay, the
    // address is written, the tap answers and the player is sent to it.
    function listen(port) {
        startWithFade({name: "Gold", hostname: flac})
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=" + (port || 34567))
        verify(isPlaying()); verify(tsOnPausableTap)
    }
    // The tap ends a part's body: the player is no longer playing, and says
    // EndOfMedia in the same breath, which main.qml hands to the engine.
    function songBoundary(position) {
        timeshift.srvPortPath = named
        playMusic.stop()
        return timeshift.relayPlaybackFell(Date.now(), position || 0)
    }
    function init() {
        _tsSessionOver(); playMusic.stop(); playMusic.source = ""; sleepFadeAnimation.stop()
        timeshift.liveTitleSeen()                           // the header's keep over a return to live outlasts a disarm
        execLog = []; isError = false; _friendlyError = ""; _previewUrl = ""; _wantsPlaying = true
        ogg = true; metadata = ""; view = 0; playMusicOutput.volume = 0.6
        _pendingUserVolumePct = -1; _volumeBeforeSleepFade = -1; currentStation = "Gold"
        for (const clock of [connectWatchdog, stallTimer, relayRescue, healTimer, healRetryTimer, netResumeTimer,
                             errorTimer, infoTimer, bitrateFallbackTimer, autoPlayingTimer]) {
            clock.running = false; clock.restarts = 0
        }
    }

    function test_a_listener_who_ran_out_of_buffer_has_the_order_back() {
        listen()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        verify(timeshiftPause()); verify(!_wantsPlaying)
        verify(timeshiftResume()); verify(timeshift.shifted); verify(!_wantsPlaying)
        // The writer's window is full and the tap has nothing left to send.
        answer(": TS_RUN;", "__TS_EXIT__ rc=0 bytes=8441039")
        timeshift.srvPortPath = "/nonexistent/none"
        playMusic.stop()
        verify(timeshift.relayPlaybackFell(Date.now(), 5000))
        verify(_wantsPlaying, "back on the broadcast with nobody's order")
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=40000")
        verify(isPlaying()); compare(playMusic.source, "http://127.0.0.1:40000/")
        verify(songBoundary(), "the next song ends the station")
        compare(playMusic.source, "http://127.0.0.1:40000/?chain=1"); verify(isPlaying())
    }

    function test_a_start_or_a_stop_ends_a_full_stations_refusal() {
        ogg = false
        startWithFade({name: "A", hostname: "http://radio.example/a.mp3"})
        tsStationFull()
        verify(isError); verify(!errorTimer.running)        // the refusal is shown until something else is asked for
        startWithFade({name: "B", hostname: "http://radio.example/b.mp3"})
        verify(isPlaying())
        compare(isError, false, "a healthy start still counts as an error")
        tsStationFull()
        verify(isError)
        stopWithFade()
        compare(isError, false, "a stop leaves the refusal standing")
        verify(!errorTimer.running)
    }

    function test_a_mute_holds_across_a_song_boundary() {
        listen()
        setUserVolume(0)
        volumePersistTimer.triggered()                      // a second on: zero is never the saved level
        volumePersistTimer.stop()
        compare(playMusicOutput.volume, 0)
        verify(songBoundary())
        verify(isPlaying()); compare(playMusic.source, "http://127.0.0.1:34567/?chain=1")
        compare(playMusicOutput.volume, 0, "the next song brings the sound back")
    }

    function test_a_sleep_fade_runs_on_across_a_song_boundary() {
        listen()
        _volumeBeforeSleepFade = 0.6
        sleepFadeAnimation.from = 0.6; sleepFadeAnimation.restart()
        verify(songBoundary())
        verify(sleepFadeAnimation.running, "the next song stops the fade and puts the level back")
        compare(_volumeBeforeSleepFade, 0.6)
    }

    function test_the_end_of_a_part_is_not_a_stop_and_a_start() {
        listen()
        compare(autoPlayingTimer.restarts, 1)               // a station that starts arms the jump to Playing
        metadata = "Artist - Song\\t"
        timeshift.srvPortPath = named
        playMusic.stop()                                    // the part's body has ended
        compare(metadata, "Artist - Song\\t", "the end of a part wipes title and cover")
        verify(timeshift.relayPlaybackFell(Date.now(), 0))
        verify(isPlaying())
        wait(20)
        compare(metadata, "Artist - Song\\t")
        compare(autoPlayingTimer.restarts, 1, "the next part arms the jump to the Playing page again")
        // A stop is still a stop, and the start after it a start.
        stopWithFade()
        compare(metadata, "")
        listen()
        compare(autoPlayingTimer.restarts, 2)
    }

    function test_a_stop_in_a_parts_last_seconds_still_clears_the_header() {
        // The tap has named the next part and the player still has seconds
        // of the old one to play: a station switch in there stops it too.
        listen()
        metadata = "Artist - Song\\t"
        timeshift.srvPortPath = named
        ogg = false
        startWithFade({name: "B", hostname: "http://radio.example/b.mp3"})
        tryCompare(root, "metadata", "")
    }

    function test_live_from_a_park_is_a_return_to_the_broadcast_data() {
        return [{tag: "saved station", preview: "", order: true}, {tag: "audition", preview: flac, order: false}]
    }

    function test_live_from_a_park_is_a_return_to_the_broadcast(data) {
        listen()
        _previewUrl = data.preview
        timeshift.bufStartMs = Date.now() - 30000; playMusic.position = 29000
        verify(timeshiftPause()); verify(_tsPaused)
        compare(playMusic.playbackState, MediaPlayer.PausedState)
        timeshiftBackToLive()                               // the pill: "Paused · 0:01 behind live"
        verify(!_tsPaused, "the park outlives the listener's Live")
        compare(_wantsPlaying, data.order)
        answer(": TS_URL;", "__TS_URL_OK__"); answer(": TS_SRV;", "__TS_SRV_UP__ port=40000")
        verify(isPlaying(), "the fresh tap answered and nothing plays")
        compare(playMusic.source, "http://127.0.0.1:40000/")
    }

    function test_live_pressed_with_nothing_parked_changes_nothing() {
        listen()
        _wantsPlaying = false; _tsPaused = true             // a park the engine holds no place for
        timeshift.shiftPosMs = -1
        var commands = execLog.length
        timeshiftBackToLive()
        verify(_tsPaused); verify(!_wantsPlaying)
        compare(execLog.length, commands)
    }

    // Behind live on a single buffer file the player comes to the end it
    // knew of when it opened the file, and the engine opens the file again
    // further on. Nobody pressed anything there.
    function behindLive() {
        listen()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        verify(timeshiftPause()); verify(timeshiftResume()); verify(timeshift.shifted); verify(isPlaying())
    }
    function horizon() {
        playMusic.stop()
        verify(timeshift.playerEndOfMedia(310000, Date.now()), "the buffer was not opened again")
        verify(isPlaying()); verify(timeshift.shifted)
        compare(playMusic.source.indexOf("file:///home/x/.cache/onair/timeshift/"), 0)
    }

    function test_a_mute_holds_where_the_buffer_is_opened_again() {
        behindLive()
        setUserVolume(0)
        volumePersistTimer.triggered()                      // a second on: zero is never the saved level
        volumePersistTimer.stop()
        compare(playMusicOutput.volume, 0)
        horizon()
        compare(playMusicOutput.volume, 0, "opening the buffer again brings the sound back")
    }

    function test_a_sleep_fade_runs_on_where_the_buffer_is_opened_again() {
        behindLive()
        _volumeBeforeSleepFade = 0.6
        sleepFadeAnimation.from = 0.6; sleepFadeAnimation.restart()
        horizon()
        verify(sleepFadeAnimation.running, "opening the buffer again stops the fade and puts the level back")
        compare(_volumeBeforeSleepFade, 0.6)
    }

    function test_a_listener_behind_live_is_not_polled_at_a_song_boundary() {
        listen()
        timeshift.bufStartMs = Date.now() - 600000; playMusic.position = 300000
        verify(timeshiftPause()); verify(timeshiftResume())
        verify(timeshift.shifted); verify(isPlaying()); verify(!infoTimer.running)
        verify(songBoundary(180000))
        verify(isPlaying())
        verify(!infoTimer.running, "the title poll, which reads the live edge, runs for a listener behind live")
        // On the broadcast the same boundary brings the poll back.
        init(); listen()
        verify(songBoundary()); verify(!timeshift.shifted)
        verify(infoTimer.running)
    }
}
""")
    run = subprocess.run([runner, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=120, check=False)
    assert run.returncode == 0, run.stdout + run.stderr

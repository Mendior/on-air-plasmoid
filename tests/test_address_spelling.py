# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A station address the player spells its own way.

MediaPlayer.source is a url, and Qt rewrites what it is given: %3d reads back
as %3D and %20 as a space. The BBC's stations are saved that way. main.qml's
row click, player handlers and bitrate fallback run here around a player whose
source is a real url.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"

FUNCTIONS = ("_icyStreamTarget", "refreshServer", "_retryLowerBitrate", "_bitrateCachePut",
             "_retrySavedDoor", "_healClearPending", "_outageOver", "_stationPlays", "isOn")
HANDLERS = ("onErrorOccurred", "onPositionChanged", "onMediaStatusChanged")


def _own(main: str) -> tuple[str, str]:
    """main.qml's text for the root and for the player, with the config behind `cfg`."""
    root, player = [], []
    for name in FUNCTIONS:
        body = re.search(rf"(?ms)^( +)function {name}\(.*?^\1}}", main)
        assert body, name
        root.append(body[0])
    for name in HANDLERS:
        block = re.search(rf"(?ms)^( +){name}: \{{.*?^\1}}", main)
        assert block, name
        player.append(block[0])
    def swap(parts: list[str]) -> str:
        return "\n".join(parts).replace("Plasmoid.configuration.", "cfg.")

    return swap(root), swap(player)


def test_address_spelling(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    root_text, player_text = _own((UI / "main.qml").read_text())
    suite = tmp_path / "tst_spelling.qml"
    suite.write_text("""
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/TableLogic.js" as TableLogic

TestCase {
    id: root
    name: "AddressSpelling"
    readonly property string plain: "http://radio.example/live.mp3"
    readonly property string bbc: "http://as-hls.example/bbc_6music.isml/bbc_6music-audio%3d128000.norewind.m3u8"
    readonly property string spaced: "http://radio.example/live/Radio%20Metal"
    readonly property string gone: "http://radio.example/moved-away"
    property var done: []
    property var cfg: ({stationFailures: [], autoBitrate: true})
    property string row: ""
    property var stationsModel: ({count: 1, get: function(i) { return {name: "Station", hostname: root.row, favicon: ""} }})
    property int lastPlay: 0
    property bool isError: false
    property bool _casting: false
    property bool _tsPaused: false
    property bool _wantsPlaying: true
    property string currentStation: "Station"
    property string currentStationFavicon: ""
    property string metadata: ""
    property string _currentOrigUrl: ""
    property string _currentUnwrappedUrl: ""
    property string _currentResolvedUrl: ""
    property string _healPendingUrl: ""
    property string _healOrigUrl: ""
    property string _healBackupFor: ""
    property bool _healByUuid: false
    property bool _healPendingExact: false
    property string _healPendingFavicon: ""
    property string _healPendingWho: ""
    property bool _healProven: false
    property var _healLater: null
    property var _healTried: ({})
    property var _healDeadSince: ({})
    property int _healRetryAttempts: 0
    property int _resolveCallSeq: 0
    property int _stallAttempts: 0
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property bool _checkStationProgress: false
    property bool _favSyncedOnPlay: true
    property bool _qtMetaWorks: false
    property string _noIcySource: ""
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _previewUrl: ""
    property string _previewCodec: ""
    property string _previewUuid: ""
    property var _lastAudition: null
    property var _orphanOrder: null
    property var _bitrateCache: ({})
    property var _bitrateCacheKeys: []
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    function _recoveryWanted() { return true }
    function _replayOrder() { done.push("saved address replayed") }
    function _healAdvance() { done.push("next backup") }
    function _healCommit() { done.push("backup confirmed") }
    function stopWithFade() { done.push("stopped"); playMusic.stop() }
    function _playStation(station) { done.push("started again") }
    function timeshiftResume() {}
    function _orderDated() {}
    function _previewRetryByIdentity() {}
    function _maybeSendClick() {}
    function _mprisQueueWrite() {}
    function syncFavicons() {}
    function getStreamInfo() {}
    function _hostOf(url) { return StreamLogic.hostOf(url) }
    component Clock: QtObject {
        property bool running: false
        property string fallbackUrl: ""
        function stop() { running = false }
        function start() { running = true }
        function restart() { running = true }
    }
    Clock { id: connectWatchdog }
    Clock { id: stallTimer }
    Clock { id: healTimer }
    Clock { id: healRetryTimer }
    Clock { id: healProofTimer }
    Clock { id: errorTimer }
    Clock { id: infoTimer }
    Clock { id: bitrateFallbackTimer }
    QtObject { id: logoBook; function forgive(url) {} }
    KinHunt { id: kinHunt; app: root }
    QtObject {
        id: timeshift
        property bool relay: false
        property string relayUrl: ""
        property string streamUrl: ""
        property bool waitingForTap: false
        property bool shifted: false
        property string bufPath: ""
        function listPlaybackFell(nowMs) { return false }
    }
    property var podcastEngine: ({upNextHeard: function() {}})
    property var stationCare: ({problem: null, heard: function() {}})
    property var hitMixClock: ({songEnd: -1, tap: false})
    property var fadeOutAnimation: ({running: false})
    QtObject {
        id: playMusic
        property url source
        property int playbackState: MediaPlayer.StoppedState
        property int mediaStatus: MediaPlayer.NoMedia
        property real position: 0
        signal errorOccurred(int error, string errorString)
        function play() { playbackState = MediaPlayer.PlayingState }
        function stop() { playbackState = MediaPlayer.StoppedState; position = 0 }
""" + player_text + """
    }
""" + root_text + """

    function init() {
        playMusic.stop(); playMusic.mediaStatus = MediaPlayer.NoMedia; playMusic.source = ""
        _healClearPending()
        _currentOrigUrl = ""; _currentUnwrappedUrl = ""; _currentResolvedUrl = ""; row = ""
        _bitrateCache = ({}); _bitrateCacheKeys = []
        for (const t of [healTimer, errorTimer, bitrateFallbackTimer]) { t.running = false; t.fallbackUrl = "" }
        timeshift.relay = false; timeshift.relayUrl = ""; timeshift.streamUrl = ""; timeshift.waitingForTap = false
        done = []; isError = false
    }

    function addresses() {
        return [{tag: "plain", address: plain}, {tag: "BBC %3d", address: bbc}, {tag: "a space", address: spaced}]
    }
    // As a station start leaves things: one address all round, and the player given it.
    function open(address, saved) {
        row = saved === undefined ? address : saved
        _currentOrigUrl = row; _currentUnwrappedUrl = row; _currentResolvedUrl = address
        playMusic.source = address
        playMusic.play()
    }
    // As the heal ladder leaves an audition.
    function audition(address) {
        _currentOrigUrl = gone; _currentUnwrappedUrl = address; _currentResolvedUrl = address
        _healOrigUrl = gone; _healPendingUrl = address
        playMusic.source = address
        playMusic.play()
    }
    function fail() {
        playMusic.mediaStatus = MediaPlayer.InvalidMedia
        playMusic.errorOccurred(1, "Server returned 404 Not Found")
    }

    function test_a_second_click_stops_the_station_data() { return addresses() }
    function test_a_second_click_stops_the_station(d) {
        open(d.address)
        refreshServer(0)
        compare(done.join(), "stopped")
    }

    // The buffer switched on over a playing station hands the engine the player's spelling.
    function test_a_second_click_stops_a_station_behind_the_tap_data() { return addresses() }
    function test_a_second_click_stops_a_station_behind_the_tap(d) {
        open(d.address)
        timeshift.streamUrl = String(playMusic.source)
        timeshift.relay = true
        timeshift.relayUrl = "http://127.0.0.1:34567/"
        playMusic.source = timeshift.relayUrl
        refreshServer(0)
        compare(done.join(), "stopped")
    }

    function test_a_backup_address_that_buffers_is_confirmed_data() { return addresses() }
    function test_a_backup_address_that_buffers_is_confirmed(d) {
        audition(d.address)
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        compare(done.join(), "backup confirmed")
    }

    // Qt may read BufferingMedia for the whole listen; then the running clock is the proof.
    function test_a_backup_address_that_plays_on_is_confirmed_data() { return addresses() }
    function test_a_backup_address_that_plays_on_is_confirmed(d) {
        audition(d.address)
        playMusic.mediaStatus = MediaPlayer.BufferingMedia
        playMusic.position = 5000
        compare(done.join(), "backup confirmed")
    }

    function test_a_dead_backup_address_gives_the_next_its_turn_data() { return addresses() }
    function test_a_dead_backup_address_gives_the_next_its_turn(d) {
        audition(d.address)
        fail()
        compare(done.join(), "next backup")
        verify(!healTimer.running, "the dead backup was looked up as if it were the saved station")
    }

    function test_a_dead_backup_door_hands_back_the_saved_address_data() { return addresses() }
    function test_a_dead_backup_door_hands_back_the_saved_address(d) {
        open(d.address, gone)
        kinHunt.playingDoor = d.address
        fail()
        tryVerify(function() { return root.done.join() === "saved address replayed" }, 1000,
                  "the saved address was not tried again: " + done.join())
    }

    function test_a_better_bitrate_that_will_not_open_hands_back_the_saved_address_data() {
        return [{tag: "upgrade respelled", upgraded: bbc, saved: plain},
                {tag: "upgrade with a space", upgraded: spaced, saved: plain},
                {tag: "saved one respelled", upgraded: plain, saved: bbc}]
    }
    function test_a_better_bitrate_that_will_not_open_hands_back_the_saved_address(d) {
        open(d.upgraded, d.saved)
        _bitrateCachePut(d.saved, d.upgraded)
        fail()
        verify(bitrateFallbackTimer.running, "the better bitrate was never given up")
        compare(bitrateFallbackTimer.fallbackUrl, d.saved)
        compare(_bitrateCache[d.saved], d.saved)
        verify(!healTimer.running)
    }

    // The saved address itself is nobody's better bitrate: it is looked up.
    function test_a_saved_address_that_will_not_open_is_looked_up_data() { return addresses() }
    function test_a_saved_address_that_will_not_open_is_looked_up(d) {
        open(d.address)
        fail()
        verify(!bitrateFallbackTimer.running)
        verify(healTimer.running)
    }
}
""")
    run = subprocess.run([runner, "-input", str(suite)],
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_FORCE_STDERR_LOGGING": "1"},
                         capture_output=True, text=True, errors="replace", timeout=60, check=False)
    assert run.returncode == 0, run.stdout + run.stderr

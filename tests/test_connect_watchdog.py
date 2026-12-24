# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the actual connection deadline and the text shown while retrying."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_connect_watchdog(tmp_path: Path) -> None:
    """Run the timer at the Qt FFmpeg state observed on a silent connection."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    face = (ui / "FullRepresentation.qml").read_text()
    start = main.index("    Timer {\n        id: connectWatchdog")
    watch = main[start : main.index("\n    }", start) + 6]
    start = main.index("    Timer {\n        id: stallTimer")
    stall = main[start : main.index("\n    }", start) + 6]
    methods = re.findall(
        r"(?ms)^    function (?:_streamDied|_retrySavedDoor|_retryLowerBitrate|_playStation|isPlaying)\(.*?^    }",
        main,
    )
    checking = re.search(
        r"(?m)^    readonly property bool checkingDirectory: .*?(?:\n +&& .*)*$",
        main,
    )
    assert checking
    methods.append(checking[0])
    start = face.index("text: {", face.index("id: subtext"))
    footer = face[start : face.index("\n                }", start) + 18]
    qml = """
import QtQuick
import QtTest
import QtMultimedia
import "ui/RetryLogic.js" as RetryLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/ViewLogic.js" as ViewLogic

TestCase {
    id: root
    name: "ConnectWatchdog"
    readonly property string url: "https://radio.example/live"
    property var playMusic
    property var kinHunt
    property var fadeOutAnimation: ({ running: false })
    property var podcastEngine: ({ clearPlaying: function() { route = "podcast" } })
    property var errorTimer: ({ restart: function() {} })
    property var healTimer: ({ restart: function() { route = "heal" }, stop: function() {} })
    // StandWatch's word on whether the player reported an error before the verdict.
    property var standWatch
    property var bitrateFallbackTimer: ({ restart: function() { route = "bitrate" }, stop: function() {} })
    property var streamKind: ({ holdDirectAudio: false })
    Timer { id: relayRescue }
    property int _playingStationBitrate: 0
    property int _healSeq: 0
    property var _healRun: null
    QtObject { id: recovery; property bool requested: false }
    property var playlistReply: null
    function _podHandoff() {}
    function tsReleaseDirect() { playMusic.stop(); playMusic.source = "" }
    function _unwrapPlaylist(address, reply) { playlistReply = reply }
    property bool isError: false
    property string route: ""
    property string _healPendingUrl: ""
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _previewUrl: ""
    property string _currentOrigUrl: url
    property string _currentUnwrappedUrl: url
    property string _currentResolvedUrl: url
    property int _resolveCallSeq: 0
    property string _lookingUp: ""
    property bool _wantsPlaying: true
    property bool _tsPaused: false
    property var _pausedFile: null
    property int _healRetryAttempts: 0
    property double _orderQuietSince: 0
    property string _friendlyError: ""
    property string _castFailedName: ""
    property bool isConnected: true
    property var fullRepresentation: ({ _localPlayback: false, _streamActive: false, _awaitingStation: true })
    function i18n(s) { return s }
    function _icyStreamTarget(x) { return x }
    property var timeshift: ({ hlsRelay: false })
    function _hostOf(x) { return "radio.example" }
    function _bitrateCachePut(key, value) { compare(key, url); compare(value, url) }
    function _healClearPending() { _healPendingUrl = "" }
    function _healAdvance() { route = "audition" }
    function _previewRetryByIdentity() { route = "preview" }
    function _tryHealStation() { route = "knock" }
    function _recoveryWanted() { return _wantsPlaying }
    function _replayOrder() { route = "saved" }
    function _orderLapsed() { return false }
    property int _stallAttempts: 0
    function footer() FOOTER
    METHODS
    WATCH
    STALL

    function init() {
        playMusic = { source: url, playbackState: MediaPlayer.StoppedState,
                      mediaStatus: MediaPlayer.LoadingMedia, stop: function() {} }
        kinHunt = { playingDoor: "", routeFailed: function() {} }
        standWatch = { erred: false }
        _currentResolvedUrl = url
        route = _previewUrl = _healPendingUrl = _podPlayingKey = _podPlayingUrl = ""
        isError = _tsPaused = fadeOutAnimation.running = false
        isConnected = _wantsPlaying = true
        recovery.requested = false
        _healRun = null
        _orderQuietSince = _healRetryAttempts = 0
    }

    function test_deadline_data() {
        return ["heal", "audition", "preview", "saved", "podcast", "bitrate"].map(function(tag) {
            return { tag: tag }
        })
    }
    function test_deadline(data) {
        switch (data.tag) {
        case "audition": _healPendingUrl = url; break
        case "preview": _previewUrl = url; break
        case "saved": kinHunt.playingDoor = url; break
        case "podcast": _podPlayingUrl = url; _podPlayingKey = "episode"; break
        case "bitrate": playMusic.source = _currentResolvedUrl = url + "-hd"; break
        }
        connectWatchdog.triggered()
        compare(playMusic.source, "", "stop() alone leaves the FFmpeg connection pending")
        tryCompare(root, "route", data.tag, 500)
        if (data.tag === "bitrate") compare(bitrateFallbackTimer.fallbackUrl, url)
    }
    function test_a_death_the_player_reported_is_knocked_on_at_once() {
        // The heal timer's beat lets the bitrate fallback go first. The
        // player's own error has been through that fallback already.
        standWatch = { erred: true }
        _streamDied()
        tryCompare(root, "route", "knock", 500)
        // An audition and a preview keep the roads they had.
        init(); standWatch = { erred: true }; _healPendingUrl = url
        _streamDied()
        compare(route, "audition")
        init(); standWatch = { erred: true }; _previewUrl = url
        _streamDied()
        compare(route, "preview")
    }
    // A player in the middle of a station. As Qt's own does, it takes the
    // address it already holds for no change at all, and opens nothing.
    property var opened: []
    function sounding(status) {
        let held = url
        opened = []
        const player = { mediaStatus: status, playbackState: MediaPlayer.PlayingState,
                         stop: function() { player.playbackState = MediaPlayer.StoppedState },
                         play: function() { player.playbackState = MediaPlayer.PlayingState } }
        Object.defineProperty(player, "source", {
            get: function() { return held },
            set: function(next) {
                if (String(next) === held) return
                held = String(next)
                opened.push(held)
            } })
        playMusic = player
    }
    // A station that goes silent keeps its connection open. Stopped on one, Qt waits for it on
    // Plasma's own thread until the read gives up: 14 s of a panel that answers nobody (bench,
    // 2026-12-24). A change of source in the same step ends the read.
    function test_a_silent_station_is_let_go_as_it_is_stopped_data() {
        return ["heal", "knock", "audition", "preview", "saved"].map(function(tag) {
            return { tag: tag }
        })
    }
    function test_a_silent_station_is_let_go_as_it_is_stopped(data) {
        sounding(MediaPlayer.BufferingMedia)
        switch (data.tag) {
        case "knock": standWatch = { erred: true }; break
        case "audition": _healPendingUrl = url; break
        case "preview": _previewUrl = url; break
        case "saved": kinHunt.playingDoor = url; break
        }
        _streamDied()
        compare(playMusic.playbackState, MediaPlayer.StoppedState)
        compare(playMusic.source, "", "the player was stopped and still holds the silent connection")
        tryCompare(root, "route", data.tag, 500)
    }
    function test_a_stalled_station_is_opened_again() {
        sounding(MediaPlayer.StalledMedia)
        _stallAttempts = 0
        stallTimer.triggered()
        const deadline = connectWatchdog.running
        connectWatchdog.stop()
        compare(opened, ["", url], "the retry left the player on the connection that had stalled")
        compare(playMusic.playbackState, MediaPlayer.PlayingState)
        compare(_stallAttempts, 1)
        verify(deadline, "nothing watches the new connection")
    }
    function test_leave_alone_data() {
        return ["stopped", "pause", "fade", "buffering", "buffered", "empty", "file"].map(function(tag) {
            return { tag: tag }
        })
    }
    function test_leave_alone(data) {
        switch (data.tag) {
        case "stopped": playMusic.mediaStatus = MediaPlayer.LoadedMedia; break
        case "pause": _tsPaused = true; break
        case "fade": fadeOutAnimation.running = true; break
        case "buffering": playMusic.mediaStatus = MediaPlayer.BufferingMedia; break
        case "buffered": playMusic.mediaStatus = MediaPlayer.BufferedMedia; break
        case "empty": playMusic.source = ""; break
        case "file": playMusic.source = "file:///song.flac"; break
        }
        let before = playMusic.source
        connectWatchdog.triggered()
        compare(route, "")
        compare(playMusic.source, before)
    }
    function test_slow_playlist_replaces_a_loading_station() {
        connectWatchdog.start()
        relayRescue.start()
        _playStation({ name: "New", hostname: url + ".pls" }, true, true)
        verify(playlistReply !== null)
        compare(playMusic.source, "", "the old connection must be cancelled before the playlist answers")
        verify(!connectWatchdog.running)
        verify(!relayRescue.running)
    }
    function test_footer() {
        compare(footer(), "Connecting…")
        _orderQuietSince = 100
        compare(footer(), "Reconnecting…")
        _healRetryAttempts = 1
        compare(footer(), "Reconnecting…")
        playMusic.mediaStatus = MediaPlayer.NoMedia
        compare(footer(), "Reconnecting…")
    }
    function test_footer_during_recovery() {
        recovery.requested = true
        compare(footer(), "Reconnecting…")
        _healRun = {seq:_healSeq}
        compare(footer(), "Checking the station directory…")
        isConnected = false
        compare(footer(), "Check internet connection…")
        _tsPaused = true
        compare(footer(), "Paused")
        isConnected = true; _tsPaused = false
        _healPendingUrl = url + "/alternative"
        compare(footer(), "Reconnecting…")
        _healPendingUrl = ""
        _healSeq++
        compare(footer(), "Reconnecting…")
        _wantsPlaying = false
        compare(footer(), "Station unavailable")
    }
}
"""
    suite = tmp_path / "tst_connect.qml"
    suite.write_text(
        qml.replace("WATCH", watch)
        .replace("STALL", stall)
        .replace("METHODS", "\n".join(methods))
        .replace("FOOTER", footer.removeprefix("text: "))
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr

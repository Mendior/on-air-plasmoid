# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""What a station has to do before it counts as playing, and an outage as over.

main.qml's position and buffer handlers, its stall watchdog and its retry ladder
run around a player that only keeps its state, with a clock the test turns.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"


def _block(main: str, opening: str) -> str:
    found = re.search(rf"(?ms)^( +){opening}\n.*?^\1\}}", main)
    assert found, opening
    return found[0]


def _lifted(main: str) -> dict[str, str]:
    """main.qml's text for the harness, with the config behind `cfg`."""
    functions = [_block(main, r"function _healArmRetry\([^\n]*")]
    for name in ("_stationPlays", "_outageOver"):
        if re.search(rf"(?m)^ +function {name}\(", main):
            functions.append(_block(main, rf"function {name}\([^\n]*"))
    watchdog = re.search(r"(?ms)^    Timer \{\n +id: stallTimer\n.*?^    \}", main)
    assert watchdog, "stallTimer"
    proof = re.findall(r"(?m)^    PlayProof \{.*\}$", main)
    parts = {
        "functions": "\n".join(functions),
        "handlers": "\n".join(_block(main, rf"{name}: \{{") for name in ("onPositionChanged",
                                                                          "onMediaStatusChanged")),
        "watchdog": watchdog[0],
        # The harness turns the clock the component reads.
        "proof": "\n".join(line[:-1] + "; nowMs: function() { return root.clock } }" for line in proof),
    }
    return {key: text.replace("Plasmoid.configuration.", "cfg.").replace("Plasmoid.title", "widgetTitle")
            for key, text in parts.items()}


HARNESS = """
import QtQuick
import QtTest
import QtMultimedia
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TableLogic.js" as TableLogic

TestCase {
    id: root
    name: "PlayProof"
    readonly property string station: "http://radio.example/live.mp3"
    property string widgetTitle: "On Air"
    property var cfg: ({stationFailures: "[[\\"Old\\", \\"u\\"]]", autoRetry: true})
    property real clock: 1000000
    property bool _checkStationProgress: false
    property bool _favSyncedOnPlay: false
    property bool _wantsPlaying: true
    property bool _casting: false
    property string _previewUrl: ""
    property bool _alarmStandingOrder: false
    property string _healPendingUrl: ""
    property string _healBackupFor: ""
    property var _healDeadSince: ({})
    property int _healRetryAttempts: 0
    property double _healRungAt: 0
    property string _currentOrigUrl: station
    property string currentStation: "Radio"
    property double _orderQuietSince: 0
    property double _orderHeardAt: 0
    property int _stallAttempts: 0
    property bool _tsPaused: false
    property var _pausedFile: null
    property string _podPlayingKey: ""
    property string _podPlayingUrl: ""
    property string _currentEpisodeFeed: ""
    property string _podPendingSeekUrl: ""
    property int _podPendingSeekSec: 0
    property var calls: ({})
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    function syncFavicons() { calls.favicons++ }
    function _maybeSendClick() { calls.clicks++ }
    function _healCommit() { calls.commits++; _healPendingUrl = "" }
    function _icyStreamTarget(source) { return String(source) }
    function _mayKnock(attempts) { return true }
    function _orderSpent() {}
    function _orderLapsed() { return false }
    function _streamDied() { calls.died++ }
    function _alarmRings(now) { return false }
    function getStreamInfo() {}
    component Clock: QtObject {
        property bool running: false
        property int interval: 0
        function stop() { running = false }
        function restart() { running = true }
    }
    Clock { id: connectWatchdog }
    Clock { id: healRetryTimer }
    Clock { id: healTimer }
    Clock { id: errorTimer }
    Clock { id: infoTimer }
    Clock { id: podPositionsPersist }
    QtObject { id: fadeOutAnimation; property bool running: false }
    QtObject {
        id: podcastEngine
        function upNextHeard(source) {}
        function rememberPosition(key, feed, at, duration) {}
    }
    QtObject { id: stationCare; property var problem: null; function heard(name, url) { root.calls.heard++ } }
    QtObject { id: kinHunt; function advanced(pending, source, playing, position) { return false } }
    QtObject { id: hitMixClock; property real songEnd: -1; function finishSong() {} }
    QtObject {
        id: timeshift
        property bool shifted: false
        property bool relay: false
        property string relayUrl: ""
        property string bufPath: ""
        function disarm() { root.calls.disarmed++ }
    }
    QtObject {
        id: playMusic
        property string source: ""
        property int playbackState: MediaPlayer.StoppedState
        readonly property bool playing: playbackState === MediaPlayer.PlayingState
        property int mediaStatus: MediaPlayer.NoMedia
        property real position: 0
        property real duration: 0
        // Both backends name the tracks before the clock first moves (measured 2026-12-24).
        property bool hasAudio: true
        // Qt 6.12's GStreamer player reports a filled buffer the moment it is paused, before its state
        // follows and whatever it was doing; a stop that comes first leaves it stopped.
        property bool gstreamer: false
        function play() { playbackState = MediaPlayer.PlayingState }
        function stop() { playbackState = MediaPlayer.StoppedState; position = 0; if (gstreamer) mediaStatus = MediaPlayer.LoadedMedia }
        function pause() { if (gstreamer) mediaStatus = MediaPlayer.BufferedMedia; else playbackState = MediaPlayer.PausedState }
@HANDLERS@
    }
@FUNCTIONS@
@WATCHDOG@
@PROOF@
    StandWatch { id: standWatch; app: root; engine: timeshift; player: playMusic }

    function init() {
        failOnWarning(/.?/)
        playMusic.gstreamer = false; playMusic.hasAudio = true
        playMusic.stop(); playMusic.source = ""; playMusic.mediaStatus = MediaPlayer.NoMedia
        stallTimer.stop(); healRetryTimer.stop()
        _healPendingUrl = ""; _healBackupFor = ""; _healDeadSince = ({}); _healRetryAttempts = 0
        _orderQuietSince = 0; _orderHeardAt = 0; _stallAttempts = 0; _healRungAt = 0
        _favSyncedOnPlay = false; _checkStationProgress = false
        timeshift.shifted = false
        calls = ({favicons: 0, clicks: 0, commits: 0, heard: 0, died: 0, disarmed: 0})
    }

    // A Qt 6.12 live station: it plays and never leaves BufferingMedia.
    function start(url) {
        playMusic.stop(); playMusic.source = ""; playMusic.source = url || station
        playMusic.mediaStatus = MediaPlayer.BufferingMedia
        playMusic.play()
        clock += 400; playMusic.position = 40
    }
    function advance(ms) {
        for (var t = 0; t < ms; t += 250) { clock += 250; playMusic.position += 250 }
    }
    function stall() { clock += 4000; playMusic.mediaStatus = MediaPlayer.StalledMedia }

    function test_ten_seconds_of_unbroken_audio_end_the_outage() {
        start()
        _healRetryAttempts = 3; _healDeadSince[station] = 5; _orderQuietSince = 5; _stallAttempts = 2
        advance(9500)
        compare(_healRetryAttempts, 3, "the outage ended before ten seconds of audio")
        compare(_stallAttempts, 2)
        advance(750)
        compare(_healRetryAttempts, 0, "ten seconds of audio and the outage still counts")
        compare(_healDeadSince[station], undefined)
        compare(_orderQuietSince, 0)
        verify(_orderHeardAt > 0)
        compare(_stallAttempts, 0)
    }

    function test_the_next_outage_starts_from_the_short_wait_again() {
        start()
        _healRetryAttempts = 3
        advance(11000)
        _healArmRetry()
        compare(healRetryTimer.interval, RetryLogic.nextKnock(0, 0, 0).waitMs,
                "the next outage waits as long as the fourth")
    }

    // A station that gives less than ten seconds per connection stays on the ladder.
    function test_short_plays_keep_the_ladder() {
        for (var i = 0; i < 3; i++) {
            _healRetryAttempts = i + 1
            start()
            advance(8000)
            playMusic.stop()
            compare(_healRetryAttempts, i + 1, "eight seconds of audio ended the outage")
        }
    }

    function test_a_break_starts_the_ten_seconds_over() {
        start()
        _healRetryAttempts = 2
        advance(7000)
        clock += 5000; playMusic.position += 250       // the decoder sat for five seconds
        advance(7000)
        compare(_healRetryAttempts, 2, "two halves were added up to one run")
    }

    function test_two_seconds_of_audio_count_as_playing_once() {
        start()
        _healPendingUrl = station
        advance(1500)
        compare(calls.clicks, 0, "counted before two seconds of audio")
        advance(750)
        compare(calls.favicons, 1, "the station plays and its logo is not looked up")
        compare(calls.clicks, 1)
        compare(calls.commits, 1)
        advance(20000)
        compare(calls.favicons, 1)
        compare(calls.clicks, 1)
        compare(calls.commits, 1)
        compare(calls.heard, 1, "the station's failure note stays")
    }

    function test_a_buffer_that_fills_first_counts_once() {
        start()
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        compare(calls.clicks, 1)
        advance(5000)
        compare(calls.clicks, 1, "one start was counted twice")
    }

    // GStreamer's player stops without a word when its station is gone, and has to be paused before a stop
    // counts there. That pause reports a filled buffer, and nothing plays.
    function test_a_buffer_nobody_hears_is_no_station_data() {
        return [{tag: "stopped", state: MediaPlayer.StoppedState}, {tag: "paused", state: MediaPlayer.PausedState}]
    }
    function test_a_buffer_nobody_hears_is_no_station(data) {
        start()
        advance(3000)
        _healRetryAttempts = 2; _healDeadSince[station] = 5; _orderQuietSince = 5; _orderHeardAt = 5
        healRetryTimer.restart()
        _healPendingUrl = station
        playMusic.playbackState = data.state
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        compare(_healRetryAttempts, 2, "silence ended the outage")
        compare([_healDeadSince[station], _orderQuietSince, _orderHeardAt], [5, 5, 5])
        verify(healRetryTimer.running, "the next knock was called off")
        compare(calls.commits, 0, "an address that does not play was saved")
    }

    // The address the directory gave: it opens, plays nothing and is gone (bench, 2026-12-24).
    function test_an_address_that_never_played_is_not_saved() {
        playMusic.gstreamer = true
        playMusic.source = "http://moved.example/live.mp3"
        playMusic.mediaStatus = MediaPlayer.BufferingMedia
        playMusic.play()
        _healPendingUrl = playMusic.source; _healRetryAttempts = 2
        playMusic.playbackState = MediaPlayer.StoppedState
        verify(standWatch._lookStopped())
        compare(calls.died, 1)
        compare(calls.commits, 0, "an address that never played was saved over the station's own")
        compare(_healRetryAttempts, 2, "the ladder starts over at every knock and never ends")
    }

    // A buffer that filled ahead of the first sound is no proof, and must not use up the one that follows.
    function test_a_buffer_that_fills_before_it_plays_counts_once_it_is_heard() {
        playMusic.source = station
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        playMusic.play(); clock += 400; playMusic.position = 40
        _healPendingUrl = station
        advance(1500)
        compare(calls.clicks, 0)
        advance(750)
        compare(calls.clicks, 1, "the station plays and is never counted")
        compare(calls.commits, 1)
    }

    function test_nothing_counts_without_audio_data() {
        return [{tag: "a file", url: "file:///home/x/Music/song.mp3"}, {tag: "a pause"}, {tag: "behind live"}]
    }
    function test_nothing_counts_without_audio(data) {
        start(data.url)
        _healRetryAttempts = 2
        // Behind live the clock runs on kept audio, whatever the station is doing.
        timeshift.shifted = data.tag === "behind live"
        if (data.tag === "a pause") { advance(1000); playMusic.pause(); clock += 60000; playMusic.play(); advance(500) }
        else advance(12000)
        compare(calls.clicks, 0)
        compare(_healRetryAttempts, 2)
    }

    // An alarm hands its saved address to the player as it is, and so does a lookup that got no answer. FFmpeg
    // takes a playlist's own text for a medium without a sound in it and plays that (bench, 2026-12-24).
    function test_a_playlist_played_as_it_is_goes_to_the_heal_road_data() {
        return [{tag: "pls", url: "http://radio.example/live.pls"},
                {tag: "m3u behind a query", url: "http://radio.example/LIVE.M3U?sid=7"}]
    }
    function test_a_playlist_played_as_it_is_goes_to_the_heal_road(data) {
        playMusic.hasAudio = false
        start(data.url)
        _healPendingUrl = data.url; _healRetryAttempts = 2
        advance(12000)
        compare(calls.died, 0, "the player was stopped from inside its own signal")
        wait(20)
        compare(calls.died, 1, "a list nobody can hear passes for the station")
        compare(calls.disarmed, 1, "the list is kept as if it were sound")
        compare([calls.clicks, calls.commits, calls.heard], [0, 0, 0], "silence counted as the station playing")
        compare(_healRetryAttempts, 2, "silence ended the outage")
    }

    // Many a .pls or .m3u address answers with the stream itself.
    function test_a_station_that_only_looks_like_a_list_plays_on_data() {
        return [{tag: "it sounds", url: "http://radio.example/live.m3u"},
                {tag: "its track goes away later", url: "http://radio.example/live.m3u", lost: true},
                {tag: "no list", url: station, silent: true},
                {tag: "still opening", url: "http://radio.example/live.pls", silent: true, opening: true},
                {tag: "stopped meanwhile", url: "http://radio.example/live.pls", silent: true, stopped: true},
                {tag: "another one opened meanwhile", url: "http://radio.example/live.pls", silent: true, next: station},
                {tag: "its sound was found meanwhile", url: "http://radio.example/live.pls", silent: true, found: true}]
    }
    function test_a_station_that_only_looks_like_a_list_plays_on(data) {
        playMusic.hasAudio = data.silent !== true
        if (data.opening) {
            // The clock goes back to nothing as the next address opens.
            start(); playMusic.position = 5000
            playMusic.source = data.url; playMusic.position = 0
        } else start(data.url)
        if (data.lost) { advance(1000); playMusic.hasAudio = false; advance(3000) }
        if (data.silent && !data.opening) advance(1000)
        if (data.stopped) playMusic.playbackState = MediaPlayer.StoppedState
        if (data.next) playMusic.source = data.next
        if (data.found) playMusic.hasAudio = true
        wait(20)
        compare([calls.died, calls.disarmed], [0, 0], "a station that plays was given up")
    }

    // Every couple of seconds of audio, then silence: the fourth stall goes to the heal road.
    function test_a_station_that_keeps_stalling_reaches_the_heal_road() {
        start()
        for (var i = 0; i < 4; i++) {
            advance(3000)
            stall()
            verify(stallTimer.running, "the watchdog is not waiting")
            stallTimer.stop(); stallTimer.triggered()
            if (calls.died > 0) break
            playMusic.mediaStatus = MediaPlayer.BufferingMedia
            clock += 400; playMusic.position = 40
        }
        compare(i, 3, "the stall count was cleared between stalls")
        compare(calls.died, 1)
    }

    function test_ten_seconds_after_a_stall_clear_the_count() {
        start()
        advance(3000); stall(); stallTimer.stop(); stallTimer.triggered()
        compare(_stallAttempts, 1)
        playMusic.mediaStatus = MediaPlayer.BufferingMedia
        clock += 400; playMusic.position = 40
        advance(10500)
        compare(_stallAttempts, 0, "ten seconds of audio after the stall and it still counts")
    }
}
"""


def test_play_proof(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    qml = HARNESS
    for key, text in _lifted((UI / "main.qml").read_text(encoding="utf-8")).items():
        qml = qml.replace(f"@{key.upper()}@", text)
    (tmp_path / "tst_proof.qml").write_text(qml)
    run = subprocess.run([runner, "-input", str(tmp_path / "tst_proof.qml")],
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=60, check=False)
    assert run.returncode == 0, run.stdout + run.stderr

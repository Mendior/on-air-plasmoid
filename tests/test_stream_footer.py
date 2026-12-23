# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the footer's live bindings against the states a streaming decoder reports."""

import os
import subprocess
from pathlib import Path

import pytest


def test_loaded_live_stream_in_the_open_footer(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    source = (ui / "FullRepresentation.qml").read_text()
    start = source.index("    readonly property bool _streamActive:")
    end = source.index("\n    // ── Global search", start)
    bindings = source[start:end]
    badge_start = source.index("text:", source.index("id: brLabel", end)) + len("text:")
    badge_end = source.index("\n                            font.", badge_start)
    badge = source[badge_start:badge_end].strip()
    start = source.index("                    else if (fullRepresentation._streamActive) {", end)
    last = 'return i18n("Choose a station to start listening")'
    label = source[start:source.index(last, start) + len(last)]
    (tmp_path / "tst_footer.qml").write_text("""
import QtQuick
import QtMultimedia
import QtTest
import "ui"
import "ui/RetryLogic.js" as RetryLogic
import "ui/StreamLogic.js" as StreamLogic
import "ui/ViewLogic.js" as ViewLogic
TestCase {
    id: fullRepresentation
    name: "LiveStreamFooter"
    QtObject {
        id: root
        property bool faceShown: true
        property bool _casting: false
        property bool tsShifted: false
        property bool tsListHasAudioAhead: false
        property string _podPlayingKey: ""
        property string _podPlayingUrl: ""
        property string _friendlyError: ""
        property bool _wantsPlaying: true
        property bool _previewComing: false
        property double _orderQuietSince: 0
        property int _healRetryAttempts: 0
        property int _playingStationBitrate: 0
        property QtObject bufferRate: QtObject {
            property int kbps: 0
            property string path: ""
            function refreshIfDue() {}
        }
        function upstreamSourceString() { return playMusic.source.toString() }
    }
    QtObject {
        id: playMusic
        property string source: "https://radio.example/live"
        property int mediaStatus: MediaPlayer.LoadedMedia
        property int playbackState: MediaPlayer.PlayingState
        property real position: 0
        property real duration: 0
        property int audioRate: 0
        property QtObject metaData: QtObject {
            function value(key) { return key === MediaMetaData.AudioBitRate ? playMusic.audioRate : 0 }
        }
    }
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }
    function i18n(message, arg) { return arg === undefined ? message : message.arg(arg) }
""" + bindings + "\n    readonly property string badge: " + badge + """
    readonly property string footer: {
        if (false) return ""
""" + label + """
        return "Idle"
    }
    function test_sound_on_a_stream_that_stays_loaded() {
        compare(footer, "Connecting…")
        playMusic.position = 1100
        if (streamProgress.running) streamProgress.triggered()
        compare(footer, "♪ Playing")
        root._playingStationBitrate = 192
        compare(footer, "192 kb/s (catalog)")
        playMusic.audioRate = 192000
        compare(footer, "Bitrate: 192 kb/s", "The decoder can report the same number as the catalog")
        playMusic.audioRate = 256000
        compare(footer, "Bitrate: 256 kb/s")
        for (var i = 0; i < 3; i++) streamProgress.triggered()
        compare(footer, "Connecting…")
        playMusic.position += 1000
        streamProgress.triggered()
        compare(footer, "Bitrate: 256 kb/s")
        root.faceShown = false
        compare(streamProgress.running, false)
        root.faceShown = true
        compare(footer, "Connecting…")
        playMusic.position += 1000
        streamProgress.triggered()
        compare(footer, "Bitrate: 256 kb/s")
        playMusic.source = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        playMusic.audioRate = 0
        root._playingStationBitrate = 320
        playMusic.position += 1000
        streamProgress.triggered()
        compare(footer, "Bitrate: 256 kb/s")
        compare(badge, "256 kb/s", "The selected Finnish rendition takes precedence")
        root._playingStationBitrate = 0
        compare(footer, "Bitrate: 256 kb/s")
        playMusic.source = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist.m3u8"
        playMusic.position += 1000
        streamProgress.triggered()
        compare(footer, "♪ Playing")
        playMusic.source = "https://radio.example/next"
        compare(footer, "Connecting…")
        playMusic.playbackState = MediaPlayer.StoppedState
        compare(streamProgress.running, false)
    }
    // A bare stop() leaves the source loaded, so the player's status proves nothing.
    function test_a_stopped_radio_says_nothing_of_connecting_data() {
        return [{tag: "loaded", status: MediaPlayer.LoadedMedia}, {tag: "loading", status: MediaPlayer.LoadingMedia}]
    }
    function test_a_stopped_radio_says_nothing_of_connecting(data) {
        playMusic.playbackState = MediaPlayer.StoppedState
        playMusic.mediaStatus = data.status
        root._wantsPlaying = false
        compare(footer, "Choose a station to start listening")
        root._friendlyError = "That station did not answer"
        compare(footer, "That station did not answer")
        root._friendlyError = ""
        root._previewComing = true
        compare(footer, "Connecting…")
        root._previewComing = false
        root._wantsPlaying = true
        compare(footer, "Connecting…")
        root._orderQuietSince = 1
        compare(footer, "Reconnecting…")
        // A file being opened is started by the player itself.
        root._wantsPlaying = false
        playMusic.source = "file:///music/song.flac"
        playMusic.playbackState = MediaPlayer.PlayingState
        playMusic.mediaStatus = MediaPlayer.LoadingMedia
        compare(footer, "Connecting…")
    }
    // A seek leaves the decoder Loaded for the rest of the file (measured on
    // Qt 6.12), so only the position says that it sounds.
    function test_a_file_left_loaded_by_a_seek_reports_its_rate_data() {
        return [
            {tag: "downloaded episode", source: "file:///music/OnAir/Podcasts/show.mp3", key: "", url: ""},
            {tag: "own recording", source: "file:///music/OnAir/Recordings/HitMix.mka", key: "", url: ""},
            {tag: "streamed episode", source: "https://cdn.example/show.mp3", key: "ep-1",
             url: "https://cdn.example/show.mp3"}]
    }
    function test_a_file_left_loaded_by_a_seek_reports_its_rate(data) {
        root._wantsPlaying = false
        root._podPlayingKey = data.key
        root._podPlayingUrl = data.url
        playMusic.source = data.source
        playMusic.audioRate = 128000
        compare(footer, "Connecting…", "Nothing has moved yet")
        playMusic.position = 465000
        streamProgress.triggered()
        compare(footer, "Bitrate: 128 kb/s")
        playMusic.position = 420000
        streamProgress.triggered()
        playMusic.position += 500
        streamProgress.triggered()
        compare(footer, "Bitrate: 128 kb/s", "The position moves on after a step back")
        for (var i = 0; i < 3; i++) streamProgress.triggered()
        compare(footer, "Connecting…", "A position that stands still is not sound")
    }
    function test_a_file_is_watched_only_while_it_plays_in_front() {
        playMusic.source = "file:///music/OnAir/Podcasts/show.mp3"
        compare(streamProgress.running, true)
        root.faceShown = false
        compare(streamProgress.running, false)
        root.faceShown = true
        playMusic.playbackState = MediaPlayer.PausedState
        compare(streamProgress.running, false)
        playMusic.playbackState = MediaPlayer.StoppedState
        compare(streamProgress.running, false)
    }
    function cleanup() {
        root.faceShown = true
        root._podPlayingKey = ""
        root._podPlayingUrl = ""
        playMusic.audioRate = 0
        playMusic.position = 0
        playMusic.source = "https://radio.example/live"
        playMusic.playbackState = MediaPlayer.PlayingState
        playMusic.mediaStatus = MediaPlayer.LoadedMedia
        root._wantsPlaying = true
        root._previewComing = false
        root._friendlyError = ""
        root._orderQuietSince = 0
        root.bufferRate.kbps = 0
        root.tsShifted = false
        root.tsListHasAudioAhead = false
        streamProgress.reset()
    }
    function test_viewing_a_flac_station_with_only_a_catalog_rate() {
        playMusic.source = "https://radio.example/trance.flac"
        playMusic.playbackState = MediaPlayer.PlayingState
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        playMusic.audioRate = 0
        root._playingStationBitrate = 6144
        compare(badge, "6144 kb/s (catalog)")
        root.bufferRate.kbps = 4877
        compare(badge, "4877 kb/s (average)")
        playMusic.position += 1000
        streamProgress.triggered()
        compare(footer, "4877 kb/s (average)")
        root.bufferRate.kbps = 0
        compare(badge, "6144 kb/s (catalog)")
        playMusic.audioRate = 4877000
        compare(badge, "4877 kb/s")
        playMusic.audioRate = 0
        root._playingStationBitrate = 0
        compare(_nowBitrate, 0, "An unknown rate leaves the badge hidden")
    }
    function test_the_growing_pause_list_keeps_playing_past_its_first_duration() {
        root.tsShifted = true
        root.tsListHasAudioAhead = true
        playMusic.source = "file:///buffer/play-1.m3u8"
        playMusic.audioRate = 128000
        playMusic.playbackState = MediaPlayer.PlayingState
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        playMusic.duration = 12000
        playMusic.position = 12000
        for (var i = 0; i < 4; i++) streamProgress.triggered()
        compare(footer, "Bitrate: 128 kb/s", "Already decoding the next segment")
        root.tsListHasAudioAhead = false
        compare(footer, "Connecting…", "A frozen single file is not a growing list")
        root.tsListHasAudioAhead = true
        playMusic.position = 4000
        compare(footer, "Connecting…", "The decoder stopped before the published duration")
        playMusic.mediaStatus = MediaPlayer.StalledMedia
        playMusic.position = 12000
        verify(footer.indexOf("128") < 0, "A stalled decoder cannot confirm playback")
    }
    function test_the_recording_uses_only_its_own_rate() {
        playMusic.playbackState = MediaPlayer.PlayingState
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        playMusic.audioRate = 0
        root._playingStationBitrate = 1411
        playMusic.source = "file:///music/REC%20HitMix.mka"
        compare(footer, "♪ Playing", "Unknown recording bitrate after live FLAC")
        playMusic.audioRate = 256000
        compare(footer, "Bitrate: 256 kb/s", "Decoder identified the file's own bitrate")
        playMusic.audioRate = 0
        root.tsShifted = true
        compare(_nowBitrate, 1411, "The live station still owns a timeshift buffer")
    }
}
""")
    result = subprocess.run(
        [runner, "-input", str(tmp_path)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, timeout=20, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

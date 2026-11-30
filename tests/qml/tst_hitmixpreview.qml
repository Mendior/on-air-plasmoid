// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtMultimedia
import QtTest
import "../../package/contents/ui"

TestCase {
    id: tc
    name: "HitMixPreview"
    readonly property string station: "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
    property var calls: []
    QtObject {
        id: player
        property string source: tc.station
        property int duration: 0
        property int position: 0
        property bool seekable: true
        property int playbackState: MediaPlayer.PlayingState
        property int mediaStatus: MediaPlayer.LoadingMedia
    }
    HitMixPreview {
        id: preview
        player: player
        requestOffset: function(cmd) { tc.calls = tc.calls.concat(cmd); }
    }
    function init() {
        preview.cancel();
        calls = [];
        player.source = station;
        player.position = 0;
        player.duration = 0;
        player.seekable = true;
        player.mediaStatus = MediaPlayer.LoadingMedia;
        player.playbackState = MediaPlayer.PlayingState;
    }
    function test_the_clock_waits_for_the_player_and_seeks_only_once() {
        preview.open(player.source);
        compare(calls.length, 1);
        preview.accept(calls[0], "15250\n");
        compare(player.position, 0);
        player.mediaStatus = MediaPlayer.BufferedMedia;
        compare(player.position, 15250);
        player.position = 6500;
        player.mediaStatus = MediaPlayer.LoadingMedia;
        player.mediaStatus = MediaPlayer.BufferedMedia;
        compare(player.position, 6500);
    }
    function test_ready_audio_uses_the_newest_request_only() {
        preview.open(station);
        player.playbackState = MediaPlayer.StoppedState;
        preview.open(station);
        player.playbackState = MediaPlayer.PlayingState;
        player.mediaStatus = MediaPlayer.BufferedMedia;
        preview.accept(calls[0], "5012");
        compare(player.position, 0);
        preview.accept(calls[1], "17984");
        compare(player.position, 17984);
    }
    function test_stop_and_station_switch_drop_the_delayed_answer() {
        preview.open(station);
        player.playbackState = MediaPlayer.StoppedState;
        preview.accept(calls[0], "17984");
        player.mediaStatus = MediaPlayer.BufferedMedia;
        player.playbackState = MediaPlayer.PlayingState;
        compare(player.position, 0);
        preview.open(station);
        player.source = "https://example.org/hitmix";
        preview.accept(calls[1], "17984");
        preview.open(player.source);
        compare(player.position, 0);
        compare(calls.length, 2);
    }
    function test_audible_streams_files_and_invalid_clocks_keep_their_position_data() {
        return [{tag: "started", at: 340, ms: "17984"}, {tag: "file", duration: 40000, ms: "17984"},
                {tag: "unseekable", seekable: false, ms: "17984"}, {tag: "empty", ms: ""},
                {tag: "non-number", ms: "unknown"}, {tag: "expired", expired: true, ms: "17984"}];
    }
    function test_audible_streams_files_and_invalid_clocks_keep_their_position(data) {
        player.mediaStatus = MediaPlayer.BufferedMedia;
        player.position = data.at || 0;
        player.duration = data.duration || 0;
        player.seekable = data.seekable !== false;
        preview.open(station);
        if (data.expired) preview.expires = Date.now() - 1;
        preview.accept(calls[0], data.ms);
        compare(player.position, data.at || 0);
    }
}

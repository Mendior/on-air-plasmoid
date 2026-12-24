// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// StandWatch against stand-ins for the widget, the timeshift engine and the
// player: when its timer runs, what a standing position is handed to, and
// what is asked first. The rule itself is tst_standlogic's.
import QtQuick
import QtMultimedia
import QtTest

import "../../package/contents/ui" as Ui

TestCase {
    id: tc
    name: "StandWatch"

    Component { id: watchComp; Ui.StandWatch {} }

    Component {
        id: appComp
        QtObject {
            property bool playing: false
            property bool _wantsPlaying: true
            property bool fadeStopInProgress: false
            property bool tsOnPausableTap: false
            function isPlaying() { return playing; }
            property bool _tsPaused: false
            property bool _casting: false
            property string _podPlayingKey: ""
            property string _previewUrl: ""
            // main.qml's asks the alarm engine; here an alarm rings up to this moment.
            property double ringsUntil: 0
            function _alarmRings(nowMs) { return nowMs <= ringsUntil; }
            property bool lapsed: false
            property var said: []
            function _orderLapsed() { said.push("asked"); return lapsed; }
            // main.qml's stops the player, and that ends the watch.
            function _streamDied() { said.push("died"); playing = false; }
        }
    }

    Component {
        id: engineComp
        QtObject {
            property bool relay: false
            property string relayUrl: ""
            property bool hlsRelay: false
            property bool standIn: false
            property bool windowFull: false
            property bool retry: true
            property int outputTimeout: -1
            property int probes: 0
            function probeOutput() { return ++probes; }
            function relayPlaybackFell(nowMs, positionMs) {
                app.said.push("relay " + positionMs);
                if (windowFull || !retry) return false;
                app.tsOnPausableTap = false;
                return true;
            }
            property bool shifted: false
            property var app: null
            function disarm() { app.said.push("disarmed"); }
        }
    }

    Component {
        id: playerComp
        QtObject {
            property url source
            property real position: 0
            property bool seekable: true
            property real duration: 0
            property var seeks: []
            function setPosition(ms) { seeks.push(ms); position = ms; }
            property int mediaStatus: MediaPlayer.BufferingMedia
            property int playbackState: MediaPlayer.StoppedState
            property var app: null
            // As Qt 6.12's GStreamer player answers one that stopped by itself: a pause reports a filled
            // buffer at once, its state still stopped, and the stop after it leaves the source loaded.
            function pause() { app.said.push("paused"); mediaStatus = MediaPlayer.BufferedMedia; }
            function stop() { app.said.push("stopped"); playbackState = MediaPlayer.StoppedState; mediaStatus = MediaPlayer.LoadedMedia; }
            signal errorOccurred()
        }
    }

    function rig() {
        var app = appComp.createObject(tc), engine = engineComp.createObject(tc, { app: app }), player = playerComp.createObject(tc, { app: app });
        return { w: watchComp.createObject(tc, { app: app, engine: engine, player: player }), app: app, engine: engine, player: player };
    }

    function test_the_first_buffered_supla_playlists_start_at_zero_data() {
        return ["saved", "loop", "suomipop", "audition", "next-open", "other-channel", "query", "fragment", "credentials",
                "port", "http", "other-path", "master", "wrong-host", "not-seekable", "file-length",
                "already-moving", "left", "replaced", "stopped", "fading-out", "parked", "casting", "episode"].map(function(tag) { return { tag: tag }; });
    }

    function test_the_first_buffered_supla_playlists_start_at_zero(data) {
        var r = rig(), tag = data.tag;
        var url = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8";
        r.app.playing = true;
        var addresses = {
            "loop": url.replace("hitmix", "loop"), "suomipop": url.replace("hitmix", "suomipop"),
            "other-channel": url.replace("hitmix", "radiorock"), "query": url + "?other=1", "fragment": url + "#next",
            "credentials": url.replace("https://", "https://user@"), "port": url.replace(".fi/", ".fi:8443/"),
            "http": url.replace("https://", "http://"), "other-path": url.replace("/playlist", "/other/playlist"),
            "master": url.replace("playlist-256000.m3u8", "playlist.m3u8"),
            "wrong-host": url.replace("nelonenmedia.fi", "nelonenmedia.fi.example.org")
        };
        r.player.source = addresses[tag] || url;
        if (tag === "not-seekable") r.player.seekable = false;
        if (tag === "file-length") r.player.duration = 60000;
        if (tag === "already-moving") r.player.position = 5;
        if (tag === "audition") { r.app._previewUrl = url; r.app._wantsPlaying = false; }
        r.player.mediaStatus = MediaPlayer.BufferedMedia;
        compare(r.player.seeks.length, 0);  // finish Qt's buffer notification first
        if (tag === "left" || tag === "replaced") r.player.source = "";
        if (tag === "replaced") r.player.source = url;
        if (tag === "stopped") r.app.playing = false;
        if (tag === "fading-out") r.app._wantsPlaying = false;
        if (tag === "parked") r.app._tsPaused = true;
        if (tag === "casting") r.app._casting = true;
        if (tag === "episode") r.app._podPlayingKey = "show|1";
        wait(5);
        if (["saved", "loop", "suomipop", "audition", "next-open"].indexOf(tag) < 0) {
            compare(r.player.seeks.length, 0);
            return;
        }
        compare(r.player.seeks, [0], "release the ready audio without advancing the broadcast");
        r.player.mediaStatus = MediaPlayer.BufferingMedia;
        r.player.mediaStatus = MediaPlayer.BufferedMedia;
        wait(5);
        compare(r.player.seeks, [0], "a rebuffer is the same listening session");
        if (tag === "next-open") {
            r.player.source = "";
            r.player.source = url;
            r.player.mediaStatus = MediaPlayer.BufferingMedia;
            r.player.mediaStatus = MediaPlayer.BufferedMedia;
            wait(5);
            compare(r.player.seeks, [0, 0]);
        }
    }

    // A saved station starts to play; the clock the looks are given starts here.
    function plays(r) {
        r.player.position = 0;
        r.player.source = "http://s1.radio.ee/live.mp3";
        r.app.playing = true;
        return Date.now();
    }

    // The stream plays to stopMs at the clock's pace and stands from there;
    // one look every five seconds up to untilMs. Returns the second the
    // watch handed the stream over at, -1 when it did not.
    function run(r, t0, stopMs, untilMs, fromMs) {
        for (var t = fromMs || 5000; t <= untilMs; t += 5000) {
            r.player.position = Math.min(t, stopMs);
            if (r.w._look(t0 + t)) return t / 1000;
        }
        return -1;
    }

    function test_nothing_ticks_until_a_live_stream_plays() {
        var r = rig();
        verify(!r.w.watching)
        verify(!r.w.ticking)
        plays(r);
        verify(r.w.watching)
        verify(r.w.ticking)
        r.app.playing = false;
        verify(!r.w.ticking)
    }

    function test_what_is_not_the_broadcast_stops_the_timer_data() {
        return [
            { tag: "a parked station", on: function(r) { r.app._tsPaused = true; }, off: function(r) { r.app._tsPaused = false; } },
            { tag: "a listener in the buffer", on: function(r) { r.engine.shifted = true; }, off: function(r) { r.engine.shifted = false; } },
            { tag: "a relayed station", on: function(r) { r.engine.relay = true; }, off: function(r) { r.engine.relay = false; } },
            { tag: "a cast", on: function(r) { r.app._casting = true; }, off: function(r) { r.app._casting = false; } },
            { tag: "a podcast episode", on: function(r) { r.app._podPlayingKey = "feed|guid"; }, off: function(r) { r.app._podPlayingKey = ""; } },
            { tag: "an audition", on: function(r) { r.app._previewUrl = "http://s1.radio.ee/live.mp3"; }, off: function(r) { r.app._previewUrl = ""; } },
            { tag: "a file", on: function(r) { r.player.source = "file:///home/egon/Music/song.mp3"; }, off: function(r) { r.player.source = "http://s1.radio.ee/live.mp3"; } },
            { tag: "the buffer's file", on: function(r) { r.player.source = "file:///home/egon/.cache/x/buffer-7.mka"; }, off: function(r) { r.player.source = "http://s1.radio.ee/live.mp3"; } },
            { tag: "the tap", on: function(r) { r.engine.relayUrl = "http://127.0.0.1:34567/"; r.player.source = "http://127.0.0.1:34567/"; },
              off: function(r) { r.player.source = "http://s1.radio.ee/live.mp3"; } },
            { tag: "no source", on: function(r) { r.player.source = ""; }, off: function(r) { r.player.source = "http://s1.radio.ee/live.mp3"; } }
        ];
    }

    function test_what_is_not_the_broadcast_stops_the_timer(data) {
        var r = rig();
        plays(r);
        verify(r.w.ticking)
        data.on(r);
        verify(!r.w.watching, data.tag)
        verify(!r.w.ticking, data.tag)
        data.off(r);
        verify(r.w.ticking, data.tag + ", over")
    }

    function test_a_watch_without_its_three_does_not_tick_or_fail() {
        var w = watchComp.createObject(tc);
        verify(!w.watching)
        verify(!w.ticking)
        verify(!w._look(Date.now()))
    }

    // The watch's own timer.
    function beat(w) {
        for (var i = 0; i < w.resources.length; i++)
            if (w.resources[i].hasOwnProperty("interval")) return w.resources[i];
        return null;
    }

    function test_the_timer_is_one_look_every_five_seconds() {
        var r = rig(), found = beat(r.w);
        verify(found !== null)
        compare(found.interval, 5000)
        compare(found.repeat, true)
    }

    function test_after_the_players_error_the_timer_looks_four_times_a_second() {
        var r = rig(), t0 = plays(r), timer = beat(r.w);
        compare(run(r, t0, 3600000, 30000), -1)
        compare(timer.interval, 5000)
        verify(!r.w.erred)
        r.w._erred(t0 + 30100);
        compare(timer.interval, 250)
        verify(r.w.erred)
        verify(timer.running)
        // The stream plays on: ten seconds after the error it is forgotten and the timer is slow again.
        for (var t = 30250; t <= 40000; t += 250) {
            r.player.position = t;
            verify(!r.w._look(t0 + t))
        }
        compare(timer.interval, 250)
        r.player.position = 40250;
        verify(!r.w._look(t0 + 40250))
        compare(timer.interval, 5000)
        verify(!r.w.erred)
        compare(r.app.said.length, 0)
    }

    function test_a_watch_that_ends_takes_the_quick_beat_and_the_error_with_it() {
        var r = rig(), t0 = plays(r), timer = beat(r.w);
        compare(run(r, t0, 3600000, 30000), -1)
        r.w._erred(t0 + 30100);
        compare(timer.interval, 250)
        // The listener parks the station: nothing is watched, and the next watch starts slow and clean.
        r.app._tsPaused = true;
        compare(timer.interval, 5000)
        verify(!r.w.erred)
        verify(!timer.running)
        r.app._tsPaused = false;
        compare(timer.interval, 5000)
        verify(!r.w.erred)
        // An error with nothing watched sets no beat either.
        var idle = rig();
        idle.w._erred(Date.now());
        compare(beat(idle.w).interval, 5000)
        verify(!idle.w.erred)
    }

    function test_a_position_that_stands_hands_the_stream_over_once() {
        var r = rig(), t0 = plays(r);
        // The measured stall: sound to 29976 ms, standing from the look at 30 s.
        compare(run(r, t0, 29976, 45000), -1)
        compare(r.app.said.length, 0)
        compare(run(r, t0, 29976, 600000, 50000), 50)
        // The buffer's writer drinks from the same station. It goes before
        // the stream is handed over, so the start that follows arms a new
        // one: on the bench the old writer ended while that start was still
        // waiting for the station, and the station played on with no buffer.
        compare(r.app.said, ["asked", "disarmed", "died"])
        // The player was stopped: the watch is over and nothing ticks.
        verify(!r.w.ticking)
        verify(!r.w._look(t0 + 55000))
        compare(r.app.said.length, 3)
    }

    function test_a_stream_that_plays_is_left_alone() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 3600000, 3600000), -1)
        compare(r.app.said.length, 0)
        verify(r.w.ticking)
    }

    function liveTap(r) {
        r.engine.relay = true;
        r.engine.relayUrl = "http://127.0.0.1:34567/";
        r.player.source = r.engine.relayUrl;
        r.app.tsOnPausableTap = true;
        r.app.playing = true;
        return Date.now();
    }

    // An HLS station with the pause buffer off plays through the relay, and a
    // station that stalls there shows what it showed on the direct player: a
    // position that stands. The verdict is passed while the tap still names the
    // station, and the relay's writer goes after it.
    function test_a_stand_in_relay_is_watched_as_the_direct_stream_was_data() {
        return [{tag: "pause buffer off", standIn: true}, {tag: "pause buffer on", standIn: false}];
    }
    function test_a_stand_in_relay_is_watched_as_the_direct_stream_was(data) {
        var r = rig();
        r.engine.relay = true;
        r.engine.hlsRelay = true;
        r.engine.standIn = data.standIn;
        r.engine.relayUrl = "http://127.0.0.1:34567/";
        r.player.source = r.engine.relayUrl;
        r.app.tsOnPausableTap = true;
        r.app.playing = true;
        var t0 = Date.now();
        compare(r.w.ticking, data.standIn);
        compare(run(r, t0, 29976, 45000), -1);
        compare(run(r, t0, 29976, 600000, 50000), data.standIn ? 50 : -1);
        compare(r.app.said, data.standIn ? ["asked", "died", "disarmed"] : []);
    }

    function test_a_live_ogg_relay_recovers_without_an_end_signal_data() {
        return [
            { tag: "four FLAC frames", pos: 85, ended: true, retry: true },
            { tag: "no first frame", pos: 0, ended: true, retry: true },
            { tag: "slow writer", pos: 6848, ended: false, retry: true },
            { tag: "relay retries spent", pos: 60000, ended: false, retry: false }
        ];
    }

    function test_a_live_ogg_relay_recovers_without_an_end_signal(data) {
        var r = rig(), t0 = liveTap(r);
        r.engine.windowFull = data.ended;
        r.engine.retry = data.retry;
        r.player.position = data.pos;
        verify(!r.w._look(t0 + 5000));
        verify(!r.w._look(t0 + 10000));
        compare(r.app.said, []);
        verify(r.w._look(t0 + 15000), "recover even if Qt still reports Playing");
        var expected = ["asked", "relay " + data.pos];
        if (data.ended || !data.retry) expected.push("died", "disarmed");
        verify(!r.w._look(t0 + 25000));
        compare(r.app.said, expected);
    }

    function test_an_unresponsive_audio_server_spares_a_healthy_station() {
        var r = rig(), t0 = liveTap(r);
        r.player.position = 8900;
        verify(!r.w._look(t0 + 5000));
        compare(r.engine.probes, 0);
        verify(!r.w._look(t0 + 10000));
        r.engine.outputTimeout = 1;
        verify(!r.w._look(t0 + 15000));
        compare(r.engine.probes, 2);
        compare(r.app.said, []);
        r.player.position += 5000;
        verify(!r.w._look(t0 + 20000));
        compare(r.engine.probes, 2);
        verify(!r.w._look(t0 + 25000));
        r.engine.outputTimeout = 2;
        verify(r.w._look(t0 + 30000));
        compare(r.app.said, ["asked", "relay 13900"]);
    }

    function test_trickling_audio_cannot_keep_a_dead_station_playing() {
        var r = rig(), t0 = liveTap(r);
        r.player.position = 90000;
        verify(!r.w._look(t0 + 5000));
        r.player.position += 100;
        verify(!r.w._look(t0 + 10000));
        r.player.position += 100;
        verify(r.w._look(t0 + 15000));
        compare(r.app.said, ["asked", "relay 90200"]);
    }

    function test_a_live_tap_never_spends_an_old_stall_on_a_new_choice_data() {
        return ["pause", "stop", "fade", "shift", "cast", "episode", "preview", "another source",
                "HLS", "lapsed", "moving", "new chain"].map(function(tag) { return { tag: tag }; });
    }

    function test_a_live_tap_never_spends_an_old_stall_on_a_new_choice(data) {
        var r = rig(), t0 = liveTap(r);
        verify(r.w.ticking);
        r.player.position = 85;
        verify(!r.w._look(t0 + 5000));
        verify(!r.w._look(t0 + 10000));
        switch (data.tag) {
        case "pause": r.app._tsPaused = true; break;
        case "stop": r.app._wantsPlaying = false; break;
        case "fade": r.app.fadeStopInProgress = true; break;
        case "shift": r.engine.shifted = true; break;
        case "cast": r.app._casting = true; break;
        case "episode": r.app._podPlayingKey = "episode"; break;
        case "preview": r.app._previewUrl = "https://radio.example/test"; break;
        case "another source": r.app.tsOnPausableTap = false; break;
        case "HLS": r.engine.hlsRelay = true; break;
        case "lapsed": r.app.lapsed = true; break;
        case "moving": r.player.position += 5000; break;
        case "new chain": r.player.source = r.engine.relayUrl + "?chain=2"; break;
        }
        verify(!r.w._look(t0 + 15000));
        compare(r.app.said, data.tag === "lapsed" ? ["asked"] : []);
    }

    function test_only_a_blocked_preview_that_really_stalls_is_retried() {
        var r = rig(), t0 = plays(r);
        var calls = [];
        r.w.kind = { blockedPreview: true, retryStalledPreview: function(at) { calls.push(at); return true; } };
        r.app._previewUrl = String(r.player.source);
        compare(run(r, t0, 10000, 25000), -1)
        compare(calls.length, 0)
        compare(run(r, t0, 10000, 35000, 30000), 30)
        compare(calls, [t0 + 30000])
        verify(!r.app.said.includes("died"))
        r.w.kind = { blockedPreview: false };
        verify(!r.w.ticking)
    }

    function test_leaving_a_stalled_preview_does_not_spend_its_verdict_on_the_next_choice() {
        var r = rig(), t0 = plays(r);
        r.w.kind = { blockedPreview: true, retryStalledPreview: function() { return false; } };
        r.app._previewUrl = String(r.player.source);
        compare(run(r, t0, 10000, 30000), -1)
        r.app._previewUrl = "";
        verify(!r.w._look(t0 + 35000))
        verify(!r.app.said.includes("died"))
    }

    function test_a_position_that_never_moved_is_left_to_the_relays_rescue() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 278, 3600000), -1)
        compare(r.app.said.length, 0)
    }

    function test_the_watch_begins_where_the_player_stands_when_it_begins() {
        // A station that has played a while when the watch starts looking
        // (a cast ended): what it played before vouches for nothing.
        var r = rig();
        r.player.source = "http://s1.radio.ee/live.mp3";
        r.player.position = 480000;
        r.app._casting = true;
        r.app.playing = true;
        verify(!r.w.ticking)
        r.app._casting = false;
        var t0 = Date.now();
        r.player.position = 482999;
        for (var t = 5000; t <= 600000; t += 5000) verify(!r.w._look(t0 + t));
        compare(r.app.said.length, 0)
        r.player.position = 483000;
        verify(!r.w._look(t0 + 605000))
        for (t = 610000; t < 625000; t += 5000) verify(!r.w._look(t0 + t));
        verify(r.w._look(t0 + 625000))
    }

    function test_an_order_that_lapsed_is_asked_first_and_nothing_is_handed_over() {
        var r = rig(), t0 = plays(r);
        r.app.lapsed = true;
        compare(run(r, t0, 29976, 50000), -1)
        compare(r.app.said, ["asked"])
    }

    // GStreamer's two ends of a station, as the bench saw them: the player
    // stops and reports nothing. Its status stays at Buffering when the
    // station fell silent, and at Buffered when the connection was reset.
    function stopsWithoutAWord(status) {
        var r = rig();
        plays(r);
        r.player.position = 31000;
        if (status !== undefined) r.player.mediaStatus = status;
        r.app.playing = false;
        return r;
    }

    function test_a_player_that_stops_without_a_word_leaves_a_dead_station_data() {
        return [{ tag: "it fell silent", status: MediaPlayer.BufferingMedia }, { tag: "it was cut off", status: MediaPlayer.BufferedMedia }];
    }

    function test_a_player_that_stops_without_a_word_leaves_a_dead_station(data) {
        var r = stopsWithoutAWord(data.status);
        compare(r.app.said, [], "a stop of the widget's own needs its moment to finish")
        tryVerify(function() { return r.app.said.length > 0; }, 5000, "nobody looked at the stopped player")
        // Qt's stop() passes over a player that says it is stopped, and the next start on it plays nothing: paused first.
        compare(r.app.said, ["asked", "paused", "stopped", "disarmed", "died"])
    }

    function test_a_stand_in_that_stops_without_a_word_is_named_until_it_is_handed_over() {
        var r = rig();
        r.engine.relay = r.engine.standIn = true;
        r.engine.relayUrl = "http://127.0.0.1:34567/";
        r.player.source = r.engine.relayUrl;
        r.app.playing = true;
        r.app.playing = false;
        verify(r.w._lookStopped())
        compare(r.app.said, ["asked", "paused", "stopped", "died", "disarmed"])
    }

    function test_a_stop_with_a_reason_is_nobodys_death_data() {
        return [
            { tag: "the listener stopped it", then: function(r) { r.app._wantsPlaying = false; } },
            { tag: "the widget stopped it", then: function(r) { r.player.mediaStatus = MediaPlayer.LoadedMedia; } },
            { tag: "it opens", then: function(r) { r.player.mediaStatus = MediaPlayer.LoadingMedia; } },
            { tag: "it ended", then: function(r) { r.player.mediaStatus = MediaPlayer.EndOfMedia; } },
            { tag: "another station", then: function(r) { r.player.source = "http://s2.radio.ee/live.mp3"; } },
            { tag: "the same station opened anew", then: function(r) { var url = r.player.source; r.player.source = ""; r.player.source = url; } },
            { tag: "it plays again", then: function(r) { r.app.playing = true; } },
            // The buffer's writer took the station over, and the player still plays its last seconds.
            { tag: "it never stopped", then: function(r) { r.player.playbackState = MediaPlayer.PlayingState; } },
            { tag: "it is paused", then: function(r) { r.player.playbackState = MediaPlayer.PausedState; } }
        ];
    }

    function test_a_stop_with_a_reason_is_nobodys_death(data) {
        var r = stopsWithoutAWord();
        data.then(r);
        verify(!r.w._lookStopped())
        compare(r.app.said, [])
    }

    function test_a_quiet_stop_is_looked_at_once_and_a_lapsed_order_stays_down() {
        var r = stopsWithoutAWord();
        r.app.lapsed = true;
        verify(!r.w._lookStopped())
        compare(r.app.said, ["asked"])
        r.app.lapsed = false;
        verify(!r.w._lookStopped())
        compare(r.app.said, ["asked"])
    }

    function test_a_status_that_says_starving_is_not_this_watchs() {
        var r = rig(), t0 = plays(r);
        r.player.mediaStatus = MediaPlayer.StalledMedia;
        compare(run(r, t0, 29976, 120000), -1)
        compare(r.app.said.length, 0)
        var other = [MediaPlayer.NoMedia, MediaPlayer.LoadingMedia, MediaPlayer.LoadedMedia, MediaPlayer.EndOfMedia, MediaPlayer.InvalidMedia];
        for (var i = 0; i < other.length; i++) {
            r.player.mediaStatus = other[i];
            verify(!r.w._look(t0 + 125000 + i * 5000), String(other[i]))
        }
        r.player.mediaStatus = MediaPlayer.BufferedMedia;
        verify(r.w._look(t0 + 150000))
        // Buffering is the status a live stream wears while it plays.
        var again = rig(), t1 = plays(again);
        again.player.mediaStatus = MediaPlayer.BufferingMedia;
        compare(run(again, t1, 29976, 600000), 50)
    }

    function test_the_players_error_ends_the_wait_within_a_second() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 3600000, 30000), -1)
        // The measured close: the error comes, the last sound a second later.
        r.w._erred(t0 + 30100);
        for (var t = 30250; t <= 31500; t += 250) {
            r.player.position = Math.min(t, 31000);
            verify(!r.w._look(t0 + t), String(t))
        }
        // Seen at 31000 for the first time at 31 s, the third look after it is the verdict.
        verify(r.w._look(t0 + 31750))
        compare(r.app.said, ["asked", "disarmed", "died"])
        // The player was stopped: nothing ticks, and the next watch is a slow one.
        verify(!r.w.ticking)
        compare(beat(r.w).interval, 5000)
        // Without the error the same stream is given its twenty seconds.
        var calm = rig(), t1 = plays(calm);
        compare(run(calm, t1, 3600000, 30000), -1)
        compare(run(calm, t1, 31000, 600000, 35000), 55)
    }

    function test_the_players_own_error_signal_is_the_one_heard() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 3600000, 30000), -1)
        r.player.errorOccurred();
        verify(r.w.erred)
        compare(beat(r.w).interval, 250)
        // The signal is stamped by the wall clock, which the looks' clock here has long passed:
        // the slow look judges. Standing since the look at 30 s, with an error.
        verify(r.w._look(t0 + 35000))
        var calm = rig(), t1 = plays(calm);
        compare(run(calm, t1, 3600000, 30000), -1)
        verify(!calm.w._look(t1 + 35000))
        verify(!calm.w.erred)
    }

    function test_an_error_before_the_watch_began_is_not_this_streams() {
        var r = rig();
        r.player.errorOccurred();
        var t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 50)
    }

    function test_every_verdict_doubles_the_wait_and_ten_minutes_of_sound_forgive() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 50)
        // The station is on again, plays half a minute and stands again.
        t0 = plays(r);
        compare(run(r, t0, 29976, 65000), -1)
        compare(run(r, t0, 29976, 600000, 70000), 70)
        t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 110)
        // Ten minutes of sound, and a stream that then dies has twenty seconds again.
        t0 = plays(r);
        compare(run(r, t0, 600000, 600000), -1)
        compare(run(r, t0, 600000, 3600000, 605000), 620)
        compare(r.app.said.length, 12)
    }

    function test_while_an_alarm_rings_every_silence_is_known_as_fast_as_the_first() {
        // The bench alarm of 2026-11-12: every connection sounds to 7968 ms and holds its peace.
        var r = rig();
        r.app.ringsUntil = Date.now() + 1800000;
        var t0 = plays(r);
        // Seen moving for the last time at 10 s, handed over at 30 s.
        compare(run(r, t0, 7968, 600000), 30)
        // The knock brings eight seconds more; the second silence and the third take no longer.
        t0 = plays(r);
        compare(run(r, t0, 7968, 600000), 30)
        t0 = plays(r);
        compare(run(r, t0, 7968, 600000), 30)
        compare(r.app.said.length, 9)
    }

    function test_what_an_alarm_went_through_is_not_held_against_the_listening_after_it() {
        var r = rig();
        r.app.ringsUntil = Date.now() + 1800000;
        var t0 = plays(r);
        compare(run(r, t0, 7968, 600000), 30)
        t0 = plays(r);
        compare(run(r, t0, 7968, 600000), 30)
        compare(r.w._strikes, 0)
        // "I'm up". The next station's first silence has its twenty seconds, the second its forty.
        r.app.ringsUntil = 0;
        t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 50)
        t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 70)
    }

    function test_a_verdict_from_before_the_alarm_neither_slows_it_nor_is_forgotten_by_it() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 50)
        r.app.ringsUntil = Date.now() + 1800000;
        t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 50)
        compare(r.w._strikes, 1)
        r.app.ringsUntil = 0;
        t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 70)
    }

    function test_the_watch_asks_whether_the_alarm_rings_at_every_look_with_that_looks_clock() {
        // One verdict stands against the station. The alarm's half hour ends
        // 12 s into the next stream: the looks up to 10 s are the alarm's,
        // the ones after it a radio's, and the silence has its forty seconds
        // from where it was last seen moving.
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 29976, 600000), 50)
        t0 = plays(r);
        r.app.ringsUntil = t0 + 12000;
        compare(run(r, t0, 7968, 600000), 50)
        compare(r.w._strikes, 2)
    }

    function test_a_look_after_a_night_gives_the_stream_its_seconds_again() {
        var r = rig(), t0 = plays(r);
        compare(run(r, t0, 29976, 45000), -1)
        // Eight hours on, the position where it was.
        verify(!r.w._look(t0 + 28845000))
        for (var t = 28850000; t < 28865000; t += 5000) verify(!r.w._look(t0 + t));
        verify(r.w._look(t0 + 28865000))
    }
}

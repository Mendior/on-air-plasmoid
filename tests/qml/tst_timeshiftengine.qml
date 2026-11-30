// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The timeshift state machine, driven through its app facade with a mock
// clock. The measured facts these tests encode: Qt freezes a growing
// file's duration at open, EndOfMedia stops the player at that horizon,
// and a reopen+seek is how playback crosses it.
import QtQuick
import QtTest

import "../../package/contents/ui"

Item {
    id: harness

    function i18n(s) {
        var out = s;
        for (var i = 1; i < arguments.length; i++)
            out = out.replace("%" + i, arguments[i]);
        return out;
    }

    Component {
        id: engineComp
        TimeshiftEngine {}
    }

    Component {
        id: mockAppComp
        QtObject {
            property var execLog: []
            property var played: []      // {kind: "buffer"|"live", url, pos}
            property int seqN: 0
            // The real facade REWRITES the command: an LC_ALL export lands
            // after the sentinel, so the ack never string-equals what the
            // engine sent. The mock does the same rewrite — an engine that
            // matches acks by full string fails here instead of only in a
            // live panel (which is exactly how it slipped through once).
            function exec(cmd) {
                var m = /^(:[^;]*;\s*)/.exec(String(cmd));
                var s = String(cmd);
                execLog.push(m ? m[1] + "export LC_ALL=C LANGUAGE=C; " + s.slice(m[1].length)
                               : "export LC_ALL=C LANGUAGE=C; " + s);
            }
            function nextSeq() { return ++seqN; }
            property var notes: []
            function notify(t, x, i) { notes.push({ title: t, text: x }); }
            property string bufDir: "/home/egon/.cache/onair/timeshift"
            function tsBufferDir() { return bufDir; }
            function tsServeScriptPath() { return "/opt/onair/relayserve.py"; }
            property bool playingNow: true
            function isPlaying() { return playingNow; }
            // The park lives on the app side — the engine's own `shifted` only
            // turns true on a RESUME, so this is the only thing that tells it a
            // listener has pressed pause. The mock carried no such property, and
            // an engine that never asked passed here just as happily.
            property bool _tsPaused: false
            property bool tsOnPausableTap: false
            function tsPlayBuffer(url, pos) { played.push({ kind: "buffer", url: url, pos: pos }); }
            // `keep` is what the header's keep read at the moment the player
            // was touched: the stop inside the real tsPlayLive is synchronous,
            // so a keep raised after this call is a keep raised too late.
            property var engine: null
            property bool _wantsPlaying: true
            property string metadata: "Artist - Song\t"
            function tsPlayLive(url) {
                played.push({ kind: "live", url: url, pos: -1,
                              keep: engine ? engine.sleeveKept(1200000) : false });
            }
            // What the real door does on the way: its stop of a player that
            // had not stopped yet is reported while the engine is still in the call.
            property var duringRelay: null
            function tsPlayRelay(url) {
                played.push({ kind: "relay", url: url, pos: -1 });
                if (duringRelay) duringRelay();
            }
            function tsPlayDirect(url) { played.push({ kind: "direct", url: url }); }
            function tsStationFull() { played.push({ kind: "busy" }); }
            // main.qml's door: true once a standing order has outlived its
            // deadline (a night asleep) and is being taken down.
            property bool lapsed: false
            property int lapsedAsked: 0
            function _orderLapsed() { lapsedAsked++; return lapsed; }
            // The search result being auditioned, "" for a saved station. An
            // audition plays with no order: previewStation takes it away.
            property string _previewUrl: ""
            // main.qml's _orderGiven: the order is up again, as of now.
            property int orders: 0
            function _orderGiven() { orders++; _wantsPlaying = true; }
            property bool fadeStopInProgress: false
        }
    }

    Component {
        id: mockCfgComp
        QtObject {
            property bool timeshiftEnabled: true
            property int timeshiftWindowMin: 60
        }
    }

    TestCase {
        name: "TimeshiftEngine"

        readonly property string stream: "http://s1.radio.ee/live.mp3"

        function rig(cfgProps) {
            var mock = mockAppComp.createObject(harness);
            var cfg = mockCfgComp.createObject(harness, cfgProps || {});
            // These are the single file's tests. Since 2026.44 an address
            // that may be MP3 or AAC goes to the sliding buffer first
            // (tst_slideengine.qml); slideOff is the engine after that road
            // failed once, where every arm is the single file again, as a
            // relay's arm and a FLAC station's always are.
            var e = engineComp.createObject(harness, { app: mock, cfg: cfg, slideOff: true });
            return { e: e, mock: mock, cfg: cfg };
        }

        // Walk a rig to the "writer running" state the honest way.
        function armed(r) {
            verify(r.e.armForStation(stream, "Jazz FM", 1000000));
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            compare(r.mock.execLog.length, 2);
            verify(r.e.writerUp);
        }

        function test_arming_writes_the_url_first_and_runs_second() {
            var r = rig();
            verify(r.e.armForStation(stream, "Jazz FM", 1000000));
            compare(r.mock.execLog.length, 1);
            verify(r.mock.execLog[0].indexOf(": TS_URL;") === 0);
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000500);
            compare(r.mock.execLog.length, 2);
            verify(r.mock.execLog[1].indexOf(": TS_RUN;") === 0);
            verify(r.mock.execLog[1].indexOf(stream) === -1);
            compare(r.e.bufStartMs, 1000500);
        }

        function test_arming_refuses_what_cannot_shift() {
            var r = rig();
            verify(!r.e.armForStation("http://s1.radio.ee/live.pls", "Playlist", 0));
            verify(!r.e.armForStation("file:///x.mp3", "Local", 0));
            compare(r.mock.execLog.length, 0);
            var off = rig({ timeshiftEnabled: false });
            verify(!off.e.armForStation(stream, "Jazz FM", 0));
            compare(off.mock.execLog.length, 0);
        }

        function test_a_second_start_before_the_address_is_down_keeps_the_arm() {
            // A start of the station the engine already holds is a note,
            // not a new arm. One that came before the address write had
            // answered found no writer yet, took the arm for a dead one,
            // and the station played on without a buffer.
            var r = rig();
            verify(r.e.armForStation(stream, "Jazz FM", 1000000));
            r.e.noteLivePlayback(1000010);
            verify(r.e.active);
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000020);
            compare(r.mock.execLog.length, 2);
            verify(r.e.writerUp);
            // A writer that has run and ended is still retired by the note.
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=1 bytes=0", 1060000);
            r.e.noteLivePlayback(1060010);
            verify(!r.e.active);
        }

        function test_a_failed_url_write_folds_quietly() {
            var r = rig();
            r.e.armForStation(stream, "Jazz FM", 1000000);
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_FAIL__", 1000500);
            verify(!r.e.active);
            compare(r.mock.execLog.length, 1);   // the writer never launched
        }

        function test_pause_parks_at_the_guarded_edge() {
            var r = rig();
            armed(r);
            // 100 s captured, 3 s guard: the pause parks at 97 s.
            var pos = r.e.pauseGesture(1100000);
            compare(pos, 97000);
            verify(!r.e.shifted);                // parked, not yet playing
            verify(r.e.resumeGesture());
            verify(r.e.shifted);
            compare(r.mock.played.length, 1);
            compare(r.mock.played[0].kind, "buffer");
            compare(r.mock.played[0].pos, 97000);
        }

        function test_a_pause_too_young_is_not_owned() {
            var r = rig();
            armed(r);
            compare(r.e.pauseGesture(1002000), -1);   // 2 s of buffer
            var cold = rig();
            compare(cold.e.pauseGesture(1000000), -1); // never armed
        }

        function test_the_horizon_reopen_carries_the_position_over() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            // The reader hits the frozen 97 s horizon at wall 1200 s: the
            // file has 200 s by now — reopen just behind the old position.
            verify(r.e.playerEndOfMedia(97000, 1200000));
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 96700);
        }

        // The watchdog over the frozen horizon lived in main.qml until
        // 2026.44, where nothing could call it. Measured on Qt 6.11.1 with
        // FFmpeg 9: at the length the file had when it was opened the
        // position stands still, the player goes on saying it plays and no
        // EndOfMedia comes.
        function test_a_position_that_stands_three_seconds_is_the_horizon() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            verify(!r.e._horizonTick(true, 95000, 1198000));
            verify(!r.e._horizonTick(true, 96000, 1199000));
            verify(!r.e._horizonTick(true, 97000, 1200000));
            // The position stands from here on.
            verify(!r.e._horizonTick(true, 97000, 1201000));
            verify(!r.e._horizonTick(true, 97000, 1202000));
            compare(r.mock.played.length, 1);
            verify(r.e._horizonTick(true, 97000, 1203000));
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 96700);
            // The reopen is a fresh horizon, not a second one at once.
            verify(!r.e._horizonTick(true, 96700, 1204000));
            verify(!r.e._horizonTick(true, 96700, 1205000));
            compare(r.mock.played.length, 2);
        }

        function test_a_player_that_does_not_play_is_not_at_the_horizon() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            verify(!r.e._horizonTick(true, 50000, 1150000));
            // A minute of a player that stands because it was told to.
            for (var s = 1; s <= 60; s++) verify(!r.e._horizonTick(false, 50000, 1150000 + s * 1000));
            // Playing again, the three seconds count from the first tick.
            verify(!r.e._horizonTick(true, 50000, 1211000));
            verify(!r.e._horizonTick(true, 50000, 1212000));
            verify(!r.e._horizonTick(true, 51000, 1213000));
            compare(r.mock.played.length, 1);
            // A listener on the broadcast has no horizon at all.
            var live = rig();
            armed(live);
            for (s = 1; s <= 10; s++) verify(!live.e._horizonTick(true, 7000, 1100000 + s * 1000));
            compare(live.mock.played.length, 0);
            // Only a plain true is a player that plays.
            var junk = [undefined, null, 1, "true"];
            for (var i = 0; i < junk.length; i++)
                for (s = 1; s <= 5; s++) verify(!r.e._horizonTick(junk[i], 51000, 1220000 + i * 10000 + s * 1000));
            compare(r.mock.played.length, 1);
        }

        function test_a_drained_buffer_returns_to_live() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            // The reader is within the guard of everything captured — a
            // reopen would gain nothing; the shift is over.
            verify(r.e.playerEndOfMedia(99500, 1103000));
            var last = r.mock.played[r.mock.played.length - 1];
            compare(last.kind, "live");
            verify(!r.e.shifted);
        }

        function test_a_reopen_that_gains_nothing_gives_up() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            verify(r.e.playerEndOfMedia(97000, 1200000));   // reopen at 96700
            // EndOfMedia lands again at the same spot: the file never grew.
            verify(r.e.playerEndOfMedia(96900, 1300000));
            var last = r.mock.played[r.mock.played.length - 1];
            compare(last.kind, "live");
        }

        // A short pause on a Matroska buffer, as measured 2026-11-12 (five-minute
        // window, 14 s of play, 4 s paused): the reader runs into the file's
        // unfinished end 3.6 s after Play and the player names the length in
        // the header, 300000 ms, as its position. That used to read as a
        // listener far past the broadcast, and the station went back to live.
        function shortPause(r) {
            armed(r);
            compare(r.e.pauseGesture(1014208), 11208);
            verify(r.e.resumeGesture());
            compare(r.mock.played[0].pos, 11208);
        }

        function test_an_end_past_the_capture_reopens_where_the_listener_was() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            verify(!r.e._horizonTick(true, 12400, 1019400));
            verify(!r.e._horizonTick(true, 13400, 1020400));
            verify(!r.e._horizonTick(true, 14400, 1021400));
            verify(r.e.playerEndOfMedia(300000, 1022166));
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].kind, "buffer");
            // The listener was at 14.4 s, 7.8 s behind the writer: the file is
            // opened where the writer is twelve seconds ahead, not at 14.1 s.
            compare(r.mock.played[1].pos, 10166);
            verify(r.e.shifted);
            verify(r.e.active);
            compare(r.e.shiftPosMs, 10166);
        }

        function test_an_end_before_the_reader_was_seen_reopens_where_it_was_sent() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            verify(r.e.playerEndOfMedia(300000, 1022166));
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 10166);
            // The second end in a row from the same place: the file has no more.
            verify(r.e.playerEndOfMedia(300000, 1023000));
            compare(r.mock.played.length, 3);
            compare(r.mock.played[2].kind, "live");
            verify(!r.e.shifted);
        }

        function test_the_place_seen_before_the_seek_landed_is_not_the_listeners() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            // The file is open and the player has not been sent to the park yet.
            verify(!r.e._horizonTick(true, 0, 1018500));
            verify(r.e.playerEndOfMedia(300000, 1022166));
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 10166);
        }

        function test_the_headers_length_is_not_a_place_the_reader_was_seen_at() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            verify(!r.e._horizonTick(true, 14400, 1021400));
            // The player has put its position at the header's length and
            // still says it plays: the end itself comes a moment later.
            verify(!r.e._horizonTick(true, 300000, 1022000));
            verify(r.e.playerEndOfMedia(300000, 1022166));
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 10166);
        }

        function test_a_reader_paused_in_place_keeps_the_place_it_was_seen_at() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            verify(!r.e._horizonTick(true, 14400, 1021400));
            for (var s = 1; s <= 30; s++) verify(!r.e._horizonTick(false, 14400, 1021400 + s * 1000));
            verify(r.e.playerEndOfMedia(300000, 1060000));
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 14100);
        }

        function test_a_reopen_that_gains_nothing_on_such_a_file_gives_up() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            verify(!r.e._horizonTick(true, 14400, 1021400));
            verify(r.e.playerEndOfMedia(300000, 1022166));      // opened again at 10166
            // The writer stands. The reader plays up to the same end again...
            verify(!r.e._horizonTick(true, 12000, 1024000));
            verify(!r.e._horizonTick(true, 14400, 1026400));
            verify(r.e.playerEndOfMedia(300000, 1026600));
            compare(r.mock.played.length, 3);
            compare(r.mock.played[2].kind, "buffer");
            compare(r.mock.played[2].pos, 14100);
            // ...and from 14100 it has the overlap to play and nothing more.
            verify(!r.e._horizonTick(true, 14350, 1026900));
            verify(r.e.playerEndOfMedia(300000, 1027100));
            compare(r.mock.played.length, 4);
            compare(r.mock.played[3].kind, "live");
            verify(!r.e.shifted);
        }

        function test_a_reopen_that_gained_half_a_second_goes_on() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            // Late enough for the reader to be more than the gap behind the writer.
            verify(!r.e._horizonTick(true, 14400, 1039000));
            verify(r.e.playerEndOfMedia(300000, 1040000));      // opened again at 14100
            compare(r.mock.played[1].pos, 14100);
            verify(!r.e._horizonTick(true, 14600, 1040700));
            verify(r.e.playerEndOfMedia(300000, 1045600));
            compare(r.mock.played.length, 3);
            compare(r.mock.played[2].kind, "buffer");
            compare(r.mock.played[2].pos, 14300);
        }

        function test_what_was_seen_of_one_shift_is_not_the_next_ones() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            verify(!r.e._horizonTick(true, 14400, 1021400));
            r.e.backToLive(1022000);
            compare(r.mock.played[1].kind, "live");
            // A minute on the broadcast, a new pause, and the end before any tick.
            compare(r.e.pauseGesture(1090000), 87000);
            verify(r.e.resumeGesture());
            verify(r.e.playerEndOfMedia(300000, 1100000));
            compare(r.mock.played[3].kind, "buffer");
            compare(r.mock.played[3].pos, 86700);
        }

        function test_such_a_file_played_to_its_real_end_returns_to_live() {
            var r = rig({ timeshiftWindowMin: 5 });
            shortPause(r);
            // The writer was killed 20 s in and left the header as it was.
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=137 bytes=640000", 1020000);
            compare(r.e.frozenCapturedMs, 20000);
            verify(!r.e._horizonTick(true, 18900, 1027700));
            verify(r.e.playerEndOfMedia(300000, 1028800));
            compare(r.mock.played[1].kind, "live");
            verify(!r.e.shifted);
        }

        function test_a_relays_matroska_buffer_is_reopened_not_started_over() {
            var r = rig({ timeshiftEnabled: false });
            verify(r.e.armRelay(stream, "Jazz FM", 1000000, false));
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            verify(r.e.bufPath.indexOf(".mka") > 0);
            compare(r.e.pauseGesture(1014208), 11208);
            verify(r.e.resumeGesture());
            verify(!r.e._horizonTick(true, 14400, 1021400));
            var n = r.mock.execLog.length;
            verify(r.e.playerEndOfMedia(3600000, 1022166));
            compare(r.mock.execLog.length, n);
            compare(r.mock.played[r.mock.played.length - 1].kind, "buffer");
            compare(r.mock.played[r.mock.played.length - 1].pos, 10166);
            verify(r.e.shifted);
        }

        function test_a_zero_length_at_open_does_not_replay_the_start_of_a_parked_ogg_station() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            compare(r.e.pauseGesture(1015600), 12600);
            verify(r.e.resumeGesture(1024800));
            compare(r.mock.played[r.mock.played.length - 1].pos, 12600);
            // The Ogg file is growing. Qt can signal EndOfMedia at zero on
            // opening it, before the decoder reaches the requested sample.
            verify(r.e.playerEndOfMedia(0, 1024900));
            var reopen = r.mock.played[r.mock.played.length - 1];
            compare(reopen.kind, "buffer");
            compare(reopen.pos, 12300);
        }

        // The reader of a single file is put twelve seconds behind its writer,
        // the distance the sliding buffer opens at. Measured 2026-11-12: after
        // a pause of four seconds the reader was 7.8 s behind, met the file's
        // unfinished end four times in 21 s and was reopened each time with
        // about a second heard twice.
        function test_a_short_pause_is_resumed_a_safe_distance_behind_the_writer() {
            var r = rig({ timeshiftWindowMin: 5 });
            armed(r);
            compare(r.e.pauseGesture(1014208), 11208);
            verify(r.e.resumeGesture(1018208));
            compare(r.mock.played.length, 1);
            compare(r.mock.played[0].kind, "buffer");
            compare(r.mock.played[0].pos, 6208);
            compare(r.e.shiftPosMs, 6208);
            verify(r.e.shifted);
            // An end before the reader was seen is judged from where it was sent.
            verify(r.e.playerEndOfMedia(300000, 1040000));
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 5908);
        }

        function test_a_pause_longer_than_the_gap_is_resumed_where_it_was_pressed() {
            var r = rig({ timeshiftWindowMin: 5 });
            armed(r);
            compare(r.e.pauseGesture(1014208), 11208);
            verify(r.e.resumeGesture(1044208));
            compare(r.mock.played[0].pos, 11208);
            // Nine seconds is the pause that needs nothing: the park is three behind.
            var nine = rig({ timeshiftWindowMin: 5 });
            armed(nine);
            nine.e.pauseGesture(1014208);
            verify(nine.e.resumeGesture(1023208));
            compare(nine.mock.played[0].pos, 11208);
            var under = rig({ timeshiftWindowMin: 5 });
            armed(under);
            under.e.pauseGesture(1014208);
            verify(under.e.resumeGesture(1023207));
            compare(under.mock.played[0].pos, 11207);
        }

        function test_a_buffer_younger_than_the_gap_is_resumed_at_its_start() {
            var r = rig({ timeshiftWindowMin: 5 });
            armed(r);
            // Five seconds of play, a pause of two: seven seconds captured.
            compare(r.e.pauseGesture(1005000), 2000);
            verify(r.e.resumeGesture(1007000));
            compare(r.mock.played.length, 1);
            compare(r.mock.played[0].kind, "buffer");
            compare(r.mock.played[0].pos, 0);
            compare(r.e.shiftPosMs, 0);
            verify(r.e.shifted);
            // It meets the unfinished end five seconds on, and is opened again
            // where the writer is twelve seconds ahead: still the start.
            verify(!r.e._horizonTick(true, 4700, 1011700));
            verify(r.e.playerEndOfMedia(300000, 1012000));
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].kind, "buffer");
            compare(r.mock.played[1].pos, 0);
            // A second later the same end would open it a second in.
            var later = rig({ timeshiftWindowMin: 5 });
            armed(later);
            later.e.pauseGesture(1005000);
            later.e.resumeGesture(1007000);
            verify(!later.e._horizonTick(true, 4700, 1012700));
            verify(later.e.playerEndOfMedia(300000, 1013000));
            compare(later.mock.played[1].pos, 1000);
            // And two seconds sooner the start again, not a place before it.
            var sooner = rig({ timeshiftWindowMin: 5 });
            armed(sooner);
            sooner.e.pauseGesture(1005000);
            sooner.e.resumeGesture(1007000);
            verify(!sooner.e._horizonTick(true, 4700, 1009700));
            verify(sooner.e.playerEndOfMedia(300000, 1010000));
            compare(sooner.mock.played[1].kind, "buffer");
            compare(sooner.mock.played[1].pos, 0);
            compare(sooner.e.shiftPosMs, 0);
        }

        function test_a_file_that_no_longer_grows_is_resumed_at_the_park() {
            var r = rig();
            armed(r);
            compare(r.e.pauseGesture(1100000), 97000);
            // The writer ends half a second into the pause.
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=0 bytes=3200000", 1100500);
            verify(r.e.windowFull);
            verify(r.e.resumeGesture(1101000));
            compare(r.mock.played[0].kind, "buffer");
            compare(r.mock.played[0].pos, 97000);
        }

        function test_a_resume_that_is_given_no_clock_opens_at_the_park() {
            var r = rig();
            armed(r);
            compare(r.e.pauseGesture(1100000), 97000);
            var junk = [undefined, null, NaN, "1101000", {}];
            for (var i = 0; i < junk.length; i++) {
                verify(r.e.resumeGesture(junk[i]), String(junk[i]));
                compare(r.mock.played[i].pos, 97000, String(junk[i]));
            }
        }

        function test_the_window_cap_freezes_the_buffer_not_the_listener() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            // The writer exits at wall 1200 s: 200 s are frozen on disk.
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=0 bytes=3200000", 1200000);
            verify(r.e.windowFull);
            verify(r.e.shifted);                 // playback untouched
            compare(r.e.frozenCapturedMs, 200000);
            // The frozen file still serves a reopen up to ITS end, not the
            // wall clock's: at 150 s in, 200 s frozen — reopen works.
            verify(r.e.playerEndOfMedia(150000, 1500000));
            var last = r.mock.played[r.mock.played.length - 1];
            compare(last.kind, "buffer");
            compare(last.pos, 149700);
        }

        function test_a_writer_dying_live_folds_the_arm_quietly() {
            var r = rig();
            armed(r);
            r.e.handleExec(r.mock.execLog[1], "__TS_NOSPACE__", 1050000);
            verify(!r.e.active);
            verify(!r.e.writerUp);
            compare(r.mock.played.length, 0);    // playback never touched
            compare(r.mock.notes.length, 0);     // and nobody was told
        }

        function test_disarm_stops_the_writer_and_removes_the_buffer() {
            var r = rig();
            armed(r);
            r.e.disarm();
            var last = r.mock.execLog[r.mock.execLog.length - 1];
            verify(last.indexOf(": TS_STOP;") === 0);
            verify(last.indexOf("kill -TERM") !== -1);
            verify(!r.e.active);
            compare(r.e.shiftPosMs, -1);
        }

        function test_a_previous_writers_exit_cannot_touch_the_new_arm() {
            // The re-arm kills the old writer, whose __TS_EXIT__ lands a
            // moment AFTER the new arm is up. Matched by prefix alone it
            // froze the new arm (windowFull, active=false) and killed the
            // pause icon for the rest of the session.
            var r = rig();
            armed(r);
            var oldRun = r.mock.execLog[1];
            r.e.armForStation("http://s2.radio.ee/other.mp3", "Rock FM", 2000000);
            r.e.handleExec(r.mock.execLog[3], "__TS_URL_OK__", 2000500);
            verify(r.e.writerUp);
            r.e.handleExec(oldRun, "__TS_EXIT__ rc=0 bytes=100", 2001000);
            verify(r.e.writerUp);
            verify(!r.e.windowFull);
            verify(r.e.active);
        }

        function test_each_arm_names_its_own_files() {
            // Shared fixed names let the outgoing arm's delayed cleanup
            // delete the incoming arm's fresh buffer.
            var r = rig();
            armed(r);
            var first = r.e.bufPath;
            r.e.armForStation("http://s2.radio.ee/other.mp3", "Rock FM", 2000000);
            verify(r.e.bufPath !== first);
        }

        function test_a_same_station_replay_ends_the_shift_not_the_buffer() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            verify(r.e.shifted);
            r.e.noteLivePlayback();
            verify(!r.e.shifted);
            compare(r.e.shiftPosMs, -1);
            verify(r.e.active);          // the caught minutes stay
            verify(r.e.writerUp);
        }

        function test_rearming_stops_the_previous_writer_first() {
            // A station switch with only a state reset would orphan the old
            // ffmpeg, copying a stream nobody plays until its wall cap.
            var r = rig();
            armed(r);
            verify(r.e.armForStation("http://s2.radio.ee/other.mp3", "Rock FM", 2000000));
            var stop = r.mock.execLog[2];
            verify(stop.indexOf(": TS_STOP;") === 0);
            verify(r.mock.execLog[3].indexOf(": TS_URL;") === 0);
            compare(r.e.stationName, "Rock FM");
        }

        // Walk a relay rig to "tap answering, player drinking from it".
        function relayed(r) {
            verify(r.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 1000000));
            verify(r.e.relay);
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            verify(r.e.writerUp);
            // The writer and the tap launch side by side...
            compare(r.mock.execLog.length, 3);
            verify(r.mock.execLog[1].indexOf(": TS_RUN;") === 0);
            verify(r.mock.execLog[2].indexOf(": TS_SRV;") === 0);
            // ...and the player waits for the tap to REPORT its port — the
            // kernel picks it at bind, the engine never guesses one.
            compare(r.mock.played.length, 0);
            r.e.handleExec(r.mock.execLog[2], "__TS_SRV_UP__ port=34567", 1002000);
        }

        // The host can die without a teardown (a crash, a kill), and what
        // its writers left behind sits in this widget's own directory until
        // somebody looks. The next start is that somebody.
        function test_startup_sweeps_this_widgets_own_directory() {
            var r = rig();
            r.e.startup(1790000000500);
            compare(r.mock.execLog.length, 1);
            var c = r.mock.execLog[0];
            verify(c.indexOf(": TS_SWEEP;") === 0);
            verify(c.indexOf("tsguard.sh' sweep '/home/egon/.cache/onair/timeshift' 1790000000") !== -1);
            verify(c.indexOf(r.e.guardScriptPath) !== -1);
            verify(!r.e.active);   // a sweep is not an arm
        }

        function test_startup_without_a_directory_sends_nothing() {
            var r = rig();
            r.mock.bufDir = "";
            r.e.startup(1790000000500);
            compare(r.mock.execLog.length, 0);
        }

        function test_the_sweeps_ack_is_the_engines_and_changes_nothing() {
            var r = rig();
            armed(r);
            var n = r.mock.execLog.length;
            verify(r.e.handleExec(": TS_SWEEP; export LC_ALL=C LANGUAGE=C; bash 'g' sweep 'd' 1; true # 99",
                                  "__TS_SWEEP__ stopped=1 removed=4\n", 1000600, 0));
            compare(r.mock.execLog.length, n);
            verify(r.e.active);
            verify(r.e.writerUp);
        }

        // The relay's writer is the one the bench caught orphaned, so both
        // kinds of arm are asked.
        function test_every_run_command_starts_the_writers_guard() {
            var r = rig();
            verify(/\/tsguard\.sh$/.test(r.e.guardScriptPath));
            var guard = "bash '" + r.e.guardScriptPath + "' watch \"$$\" \"$PPID\" \"$pid\"";
            armed(r);
            verify(r.mock.execLog[1].indexOf(guard) !== -1);
            var rr = rig({ timeshiftEnabled: false });
            relayed(rr);
            verify(rr.mock.execLog[1].indexOf(guard) !== -1);
        }

        function test_a_relay_arms_and_serves_with_the_feature_off() {
            // Issue #3: live Ogg-family streams wedge the backend on the
            // socket. The relay is playability, not a feature — it must
            // arm with the timeshift checkbox unticked, and the player is
            // pointed at the loopback tap the moment its port answers.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            verify(r.e.serveUp);
            compare(r.mock.played.length, 1);
            compare(r.mock.played[0].kind, "relay");
            // The address is built from the ack's number, nothing else.
            compare(r.mock.played[0].url, "http://127.0.0.1:34567/");
            compare(r.mock.played[0].url, r.e.relayUrl);
            verify(r.mock.execLog[2].indexOf("--writer-config '" + r.e.cfgFilePath + "'") !== -1);
            // Through the tap this IS live radio — nothing is shifted, so
            // the horizon machinery (the thing that stopped the file road
            // dead every few seconds) never enters.
            verify(!r.e.shifted);
        }

        function test_a_fallen_tap_gets_one_relaunch_then_stands_pat() {
            var r = rig({ timeshiftEnabled: false });
            r.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 1000000);
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            // A crash at bind can be transient and the writer is healthy:
            // the first DOWN buys exactly one quiet relaunch...
            r.e.handleExec(r.mock.execLog[2], "__TS_SRV_DOWN__", 1010000);
            compare(r.mock.execLog.length, 4);
            verify(r.mock.execLog[3].indexOf(": TS_SRV;") === 0);
            // ...whose UP still lands on this arm's identity...
            compare(r.e._seqOf(r.mock.execLog[3]), r.e._seqOf(r.mock.execLog[2]));
            // ...but a python that is broken outright answers the retry
            // with the same DOWN, and that is the end of it.
            r.e.handleExec(r.mock.execLog[3], "__TS_SRV_DOWN__", 1020000);
            compare(r.mock.execLog.length, 4);
            verify(!r.e.serveUp);
            compare(r.mock.played.length, 0);    // worst case = status quo
            verify(r.e.active);                  // the buffer still grows
        }

        function test_an_up_without_a_port_is_not_trusted() {
            // The ack format IS the contract: an UP that lost its number
            // must ride the retry road, never point the player at a guess.
            var r = rig({ timeshiftEnabled: false });
            r.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 1000000);
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            r.e.handleExec(r.mock.execLog[2], "__TS_SRV_UP__", 1010000);
            compare(r.mock.played.length, 0);
            compare(r.mock.execLog.length, 4);   // the one quiet relaunch
            verify(r.mock.execLog[3].indexOf(": TS_SRV;") === 0);
        }

        function test_a_relay_without_disk_says_why_the_station_is_silent() {
            // For a plain arm a full disk folds quietly — timeshift is a
            // bonus. A relay arm IS the playback road: the same silence
            // there would read as a dead stream.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            r.e.handleExec(r.mock.execLog[1], "__TS_NOSPACE__", 1005000);
            compare(r.mock.notes.length, 1);
            compare(r.mock.notes[0].text, "Gold");
            verify(!r.e.active);
        }

        function test_the_ogg_tap_parks_at_the_listeners_decoded_frame() {
            var r = rig();
            relayed(r);
            r.mock.tsOnPausableTap = true;
            compare(r.e.pauseGesture(1040000, 36217), 36217);
        }

        function test_groove_fm_starts_on_the_relay_with_timeshift_off() {
            var r = rig({ timeshiftEnabled: false });
            verify(r.e.wantsHlsRelay("https://aud-stream-groove.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"));
            verify(!r.e.wantsHlsRelay("https://aud-stream-groove.nm-elemental.nelonenmedia.fi/playlist-128000.m3u8"));
            verify(!r.e.wantsHlsRelay("https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"));
            verify(!r.e.wantsHlsRelay("https://radio.example/playlist-256000.m3u8"));
            verify(!r.e.wantsHlsRelay("https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi.example/playlist-256000.m3u8"));
            verify(rig({ timeshiftEnabled: true }).e.wantsHlsRelay("https://radio.example/live.m3u8"));
        }

        function test_a_live_hls_relay_resumes_the_audio_frame_that_was_parked() {
            var r = rig()
            verify(r.e.armRelay("https://radio.example/live.m3u8", "Radio", 1000000, false, true))
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000)
            r.e.handleExec(r.mock.execLog[2], "__TS_SRV_UP__ port=41889", 1000100)
            compare(r.e.pauseGesture(1040000, 37911), 37911)
            verify(r.e.resumeGesture(1044000))
            compare(r.mock.played[r.mock.played.length - 1].pos, 37911)
        }

        function test_a_parked_relay_returns_through_a_fresh_capture() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            // Pause parks in the buffer file, resume drinks from it...
            verify(r.e.pauseGesture(1100000) > 0);
            verify(r.e.resumeGesture());
            verify(r.e.shifted);
            var n = r.mock.execLog.length;
            // ...and "back to live" cannot hand over to the socket that
            // wedges — a fresh capture takes its place.
            r.e.backToLive();
            for (var i = 0; i < r.mock.played.length; i++)
                verify(r.mock.played[i].kind !== "live");
            verify(r.mock.execLog.length > n);
            verify(r.mock.execLog[n].indexOf(": TS_STOP;") === 0);
            verify(r.e.relay);
        }

        function test_a_drained_relay_buffer_starts_over() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            var n = r.mock.execLog.length;
            // The shifted reader caught the writer for real: re-arm, not live.
            verify(r.e.playerEndOfMedia(99500, 1103000));
            verify(r.mock.execLog.length > n);
            for (var i = 0; i < r.mock.played.length; i++)
                verify(r.mock.played[i].kind !== "live");
            verify(r.e.relay);
            verify(r.e.active);
        }

        // A night asleep: the order has lapsed and main.qml is taking it down.
        // None of the engine's own roads may bring the station back meanwhile;
        // until 2026-09-29 all three did, and only the ladder's replay asked.
        function test_a_lapsed_order_does_not_rebuild_a_fallen_tap() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var n = r.mock.execLog.length;
            r.mock.lapsed = true;
            // Handled: the teardown owns it, the heal road must not take it up.
            verify(r.e.relayPlaybackFell(1010000));
            compare(r.mock.execLog.length, n);
        }

        function test_a_lapsed_order_does_not_rearm_a_capped_writer() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var n = r.mock.execLog.length;
            r.mock.lapsed = true;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=0 bytes=99999999", 4600000);
            compare(r.mock.execLog.length, n);
            verify(!r.e.active);
        }

        function test_a_lapsed_order_does_not_go_live_when_the_tap_dies_at_birth() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var before = r.mock.played.length;
            r.mock.lapsed = true;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=1 bytes=0", 1005000);
            compare(r.mock.played.length, before);
            verify(r.mock.lapsedAsked > 0);
        }

        function test_a_live_order_still_goes_live_when_the_tap_dies_at_birth() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var before = r.mock.played.length;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=1 bytes=0", 1005000);
            compare(r.mock.played.length, before + 1);
            compare(r.mock.played[before].kind, "live");
        }

        function test_a_player_still_opening_the_tap_goes_live_when_the_writer_dies_at_birth() {
            // Measured on the bench, 2026-11-11, an MP3 stream the directory
            // called FLAC: the tap answered 0.26 s after the start, the
            // writer died 0.09 s later, and the player, sent to the tap and
            // still opening it, was not "playing" yet. It was left there,
            // silent, until the tap gave up ten seconds on.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            compare(r.mock.played[r.mock.played.length - 1].kind, "relay");
            r.mock.playingNow = false;
            var before = r.mock.played.length;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=234 bytes=0", 1002090);
            compare(r.mock.played.length, before + 1);
            compare(r.mock.played[before].kind, "live");
            compare(r.mock.played[before].url, "http://s1.radio.ee/gold.flac");
            verify(!r.e.active);
            compare(r.mock.notes.length, 1);
        }

        function test_a_writer_dead_before_the_tap_answers_leaves_the_start_alone() {
            // The other order of the two acks: nobody moved the player, so
            // the start it is still making goes on by itself, and the tap's
            // late answer finds no relay to play.
            var r = rig({ timeshiftEnabled: false });
            verify(r.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 1000000));
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            r.mock.playingNow = false;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=234 bytes=0", 1000200);
            compare(r.mock.played.length, 0);
            r.e.handleExec(r.mock.execLog[2], "__TS_SRV_UP__ port=34567", 1000300);
            compare(r.mock.played.length, 0);
            verify(!r.e.relay);
        }

        function test_a_parked_or_lapsed_room_stays_quiet_when_the_writer_dies_at_birth() {
            // A park can stand over a writer with nothing on disk: the pause
            // counts seconds, not bytes, and a server that accepts and then
            // sends nothing keeps the writer waiting half a minute.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            r.mock.playingNow = false;
            r.mock._tsPaused = true;
            var before = r.mock.played.length;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=1 bytes=0", 1012000);
            compare(r.mock.played.length, before);
            // And a night: the order lapsed while the tap was being opened.
            r = rig({ timeshiftEnabled: false });
            relayed(r);
            r.mock.playingNow = false;
            r.mock.lapsed = true;
            before = r.mock.played.length;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=1 bytes=0", 1002090);
            compare(r.mock.played.length, before);
            verify(r.mock.lapsedAsked > 0);
        }

        function test_radio_paradise_relay_reads_icy_on_the_first_title_poll() {
            var r = rig({ timeshiftEnabled: false });
            var url = "https://stream.radioparadise.com/mellow-flacm";
            verify(r.e.armRelay(url, "Mellow", 1000000, true));
            verify(!r.e.titlesInBuffer(url));
            verify(!r.e.titleAnswer(false, "Artist - Song\t", url));
            verify(!r.e.titlesInBuffer(url));
            verify(r.e.titleAnswer(false, "__NO_ICY__", url));
            verify(r.e.titlesInBuffer(url));
        }

        function test_a_relayed_stream_with_no_titles_in_its_buffer_is_asked_over_icy() {
            // A plain FLAC station in an Ogg shell: its titles are in ICY.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var url = "http://s1.radio.ee/gold.flac";
            verify(r.e.titlesInBuffer(url))
            verify(!r.e.titleAnswer(true, "", url))
            verify(!r.e.titleAnswer(true, "", url))
            verify(r.e.titlesInBuffer(url))
            verify(!r.e.titleAnswer(true, "", url))
            // Three empty reads running: the next poll goes to the station.
            verify(!r.e.titlesInBuffer(url))
            // ICY has a title: it is shown like any other, and ICY stays the road.
            verify(!r.e.titleAnswer(false, "Artist - Song\t", url))
            verify(!r.e.titlesInBuffer(url))
            verify(!r.e.titleAnswer(false, "", url))
            verify(!r.e.titlesInBuffer(url))
        }

        function test_a_title_in_the_buffer_keeps_the_buffer_road() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var url = "http://s1.radio.ee/gold.flac";
            r.e.titleAnswer(true, "", url);
            r.e.titleAnswer(true, "", url);
            verify(!r.e.titleAnswer(true, "Artist - Song\t", url))
            r.e.titleAnswer(true, "", url);
            r.e.titleAnswer(true, "", url);
            // Not three running: the count began again at the title.
            verify(r.e.titlesInBuffer(url))
        }

        function test_icy_saying_it_has_none_sends_the_reader_back_to_the_buffer() {
            // An Ogg FLAC station with no titles anywhere: one ICY question,
            // and it must not write the station off, or a title in a later
            // chain would never be looked for.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var url = "http://s1.radio.ee/gold.flac";
            for (var i = 0; i < 3; i++) r.e.titleAnswer(true, "", url);
            verify(!r.e.titlesInBuffer(url))
            verify(r.e.titleAnswer(false, "__NO_ICY__", url), "ICY's no was not dropped")
            verify(r.e.titlesInBuffer(url))
            for (i = 0; i < 10; i++) r.e.titleAnswer(true, "", url);
            verify(r.e.titlesInBuffer(url), "ICY is asked again and again")
            // A new arm starts counting afresh.
            verify(r.e.armRelay(url, "Gold", 2000000));
            verify(r.e.titlesInBuffer(url), "a fresh arm does not read its own buffer first")
            for (i = 0; i < 3; i++) r.e.titleAnswer(true, "", url);
            verify(!r.e.titlesInBuffer(url))
        }

        function test_only_a_relayed_ogg_stream_has_titles_in_its_buffer() {
            // ICY's no about anything else is the station's own answer.
            var r = rig({ timeshiftEnabled: false });
            verify(!r.e.titlesInBuffer("http://s1.radio.ee/gold.flac"))
            verify(!r.e.titleAnswer(false, "__NO_ICY__", "http://s1.radio.ee/gold.flac"))
            relayed(r);
            verify(!r.e.titlesInBuffer("http://other.example/x"))
            verify(!r.e.titlesInBuffer(""))
            verify(!r.e.titlesInBuffer(undefined))
            verify(!r.e.titleAnswer(false, "__NO_ICY__", "http://other.example/x"))
            verify(!r.e.titleAnswer(false, "__NO_ICY__", undefined))
            // A Matroska shell has no comment tags to read.
            var m = rig({ timeshiftEnabled: false });
            verify(m.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
            verify(!m.e.titlesInBuffer("https://atma.fm/channel1"))
            verify(!m.e.titleAnswer(false, "__NO_ICY__", "https://atma.fm/channel1"))
            // A plain pause buffer is not a relay, also when the station
            // before it was one and left its Ogg verdict standing.
            var p = rig({ timeshiftEnabled: true });
            verify(p.e.armForStation("http://s1.radio.ee/live.ogg", "L", 1000000));
            verify(!p.e.titlesInBuffer("http://s1.radio.ee/live.ogg"))
            verify(p.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 2000000));
            verify(p.e.titlesInBuffer("http://s1.radio.ee/gold.flac"))
            verify(p.e.armForStation("http://s2.radio.ee/other.mp3", "Rock FM", 3000000));
            verify(!p.e.titlesInBuffer("http://s2.radio.ee/other.mp3"))
        }

        function test_a_fallen_tap_rearms_a_bounded_number_of_times() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            // Three quiet restarts, then the caller's heal road owns it —
            // an endlessly re-armed dead stream would spin forever.
            verify(r.e.relayPlaybackFell(1010000));
            verify(r.e.relayPlaybackFell(1020000));
            verify(r.e.relayPlaybackFell(1030000));
            verify(!r.e.relayPlaybackFell(1040000));
            verify(!r.e.active);                 // the fourth fall disarmed
        }

        function test_the_next_flac_format_reopens_only_the_local_decoder() {
            var r = rig({ timeshiftEnabled: true });
            relayed(r);
            r.mock.tsOnPausableTap = true;
            r.e.srvPortPath = decodeURIComponent(Qt.resolvedUrl("relay-test-port").toString().slice(7));
            var before = r.mock.execLog.length;
            // Qt has already reset position to zero when it signals a clean end.
            verify(r.e.relayPlaybackFell(1012000, 0));
            compare(r.mock.played.length, 2, "the new format needs a fresh decoder");
            compare(r.mock.played[1].url, "http://127.0.0.1:34567/?chain=1");
            compare(r.e.relayUrl, r.mock.played[1].url);
            compare(r.mock.execLog.length, before, "the station and capture stay connected");
            compare(r.e.pauseGesture(1015500, 3210), 15210);
            // The same marker cannot open the same part a second time.
            verify(r.e.relayPlaybackFell(1016000, 4000));
            verify(r.mock.execLog.length > before);
            compare(r.mock.played.length, 2);
        }

        function test_a_filled_buffer_still_has_its_last_flac_part() {
            var r = rig({ timeshiftEnabled: true });
            relayed(r);
            r.mock.tsOnPausableTap = true;
            r.e.srvPortPath = decodeURIComponent(Qt.resolvedUrl("relay-test-port").toString().slice(7));
            r.e.windowFull = true;
            r.e.active = false;
            r.mock._tsPaused = true;
            verify(!r.e.relayPlaybackFell(1012000, 12000));
            compare(r.mock.played.length, 1, "a parked listener stays parked");
            r.mock._tsPaused = false;
            r.e.shifted = true;
            r.mock._wantsPlaying = false;
            verify(r.e.relayPlaybackFell(1012000, 12000));
            compare(r.mock.played[1].url, "http://127.0.0.1:34567/?chain=1");
            verify(r.e.shifted, "resuming delayed audio stays behind live");
        }

        function test_a_parked_reader_may_still_be_before_a_captured_flac_boundary_data() {
            return [{tag: "single stream", report: "", chained: false},
                    {tag: "second stream beyond the socket", report: "__TS_FLAC_CHAINS__\n", chained: true}];
        }

        function test_a_parked_reader_may_still_be_before_a_captured_flac_boundary(data) {
            var r = rig({ timeshiftEnabled: true });
            relayed(r);
            r.mock.tsOnPausableTap = true;
            compare(r.e.pauseGesture(1009000, 7000), 7000);
            r.mock._tsPaused = true;
            r.e.handleExec(r.mock.execLog[1], data.report + "__TS_EXIT__ rc=0 bytes=8441039", 1060000);
            verify(r.e.windowFull);
            compare(r.e.canResumeChain(), data.chained);
            r.e.disarm();
            compare(r.e.canResumeChain(), false);
        }

        // A relay on its Ogg tap, where the tap has named the part that follows.
        function tapped(r) {
            relayed(r);
            r.mock.tsOnPausableTap = true;
            r.e.srvPortPath = decodeURIComponent(Qt.resolvedUrl("relay-test-port").toString().slice(7));
        }

        // The newest command of one kind gets its answer.
        function answer(r, word, out, now) {
            var hit = r.mock.execLog.filter(function(c) { return c.indexOf(word) === 0; });
            r.e.handleExec(hit[hit.length - 1], out, now);
        }

        function test_an_audition_goes_on_into_the_next_song() {
            // A search result heard through the tap is nobody's standing
            // order. Its first song boundary was declined for that, and the
            // caller emptied the player: silence, with the writer and the tap
            // left running behind it.
            var r = rig();
            tapped(r);
            r.mock._wantsPlaying = false;
            r.mock._previewUrl = "http://s1.radio.ee/gold.flac";
            verify(r.e.relayPlaybackFell(1012000, 0), "the audition's next part is opened");
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].url, "http://127.0.0.1:34567/?chain=1");
            compare(r.mock.orders, 0, "and it stays an audition");
        }

        function test_an_auditions_fallen_tap_is_built_again() {
            // The bounded re-arm is playability, as the relay itself is: an
            // audition had it until the order was first asked about here.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            r.mock._wantsPlaying = false;
            r.mock._previewUrl = "http://s1.radio.ee/gold.flac";
            var arms = urlWrites(r);
            verify(r.e.relayPlaybackFell(1010000));
            compare(urlWrites(r), arms + 1);
            compare(r.mock.orders, 0);
        }

        function test_a_room_nobody_listens_in_is_not_built_again() {
            // No order, no audition and nobody behind live: an error that
            // comes late against the tap is no one's sound to bring back.
            var r = rig({ timeshiftEnabled: false });
            tapped(r);
            r.mock._wantsPlaying = false;
            var n = r.mock.execLog.length;
            verify(!r.e.relayPlaybackFell(1010000, 0));
            compare(r.mock.execLog.length, n);
            compare(r.mock.played.length, 1);
        }

        function test_a_listen_that_runs_out_of_buffer_is_an_order_again() {
            // A pause on the tap takes the order away and Play does not bring
            // it back: the listener is behind live and no road may restart
            // what they hear. Once the writer's window is full the tap drains,
            // and the engine arms the broadcast again by itself. From there
            // it is live radio with nobody's order on it, and the next song
            // boundary ended it.
            var r = rig();
            tapped(r);
            verify(r.e.pauseGesture(1009000, 7000) >= 0);
            r.mock._wantsPlaying = false;            // the park's own teardown
            r.e.shifted = true;                      // Play, on the tap
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=0 bytes=8441039", 4600000);
            r.e.srvPortPath = "/nonexistent/none";   // the last part: nothing follows it
            verify(r.e.relayPlaybackFell(4700000, 5000), "the broadcast is armed again");
            compare(r.mock.orders, 1, "the order comes back with the broadcast");
            answer(r, ": TS_URL;", "__TS_URL_OK__", 4700100);
            answer(r, ": TS_SRV;", "__TS_SRV_UP__ port=40000", 4700500);
            compare(r.mock.played[r.mock.played.length - 1].url, "http://127.0.0.1:40000/");
            verify(!r.e.shifted);
            // The next song, on the new tap, comes like any other.
            r.e.srvPortPath = decodeURIComponent(Qt.resolvedUrl("relay-test-port").toString().slice(7));
            verify(r.e.relayPlaybackFell(4800000, 0));
            compare(r.mock.played[r.mock.played.length - 1].url, "http://127.0.0.1:40000/?chain=1");
        }

        function test_an_audition_that_runs_out_of_buffer_stays_an_audition() {
            var r = rig();
            tapped(r);
            r.mock._wantsPlaying = false;
            r.mock._previewUrl = "http://s1.radio.ee/gold.flac";
            verify(r.e.pauseGesture(1009000, 7000) >= 0);
            r.e.shifted = true;
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=0 bytes=8441039", 4600000);
            r.e.srvPortPath = "/nonexistent/none";
            var arms = urlWrites(r);
            verify(r.e.relayPlaybackFell(4700000, 5000));
            compare(urlWrites(r), arms + 1, "it is brought back to the broadcast all the same");
            compare(r.mock.orders, 0);
            verify(!r.mock._wantsPlaying);
        }

        function test_a_drained_relay_file_is_an_order_again_data() {
            return [{ tag: "saved station", preview: "", orders: 1 },
                    { tag: "audition", preview: "http://s1.radio.ee/gold.flac", orders: 0 }];
        }

        function test_a_drained_relay_file_is_an_order_again(data) {
            // The same return by the file's road: a relay whose park was in
            // the buffer file plays that file out and is armed afresh.
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            r.mock._previewUrl = data.preview;
            verify(r.e.pauseGesture(1100000) > 0);
            r.mock._wantsPlaying = false;
            verify(r.e.resumeGesture());
            var arms = urlWrites(r);
            verify(r.e.playerEndOfMedia(99500, 1103000));
            compare(urlWrites(r), arms + 1);
            compare(r.mock.orders, data.orders);
        }

        function test_a_tap_that_comes_up_under_a_park_is_known_and_silent() {
            // Parked on the tap, the listener goes back to live: the capture
            // starts over at today's edge and its tap answers UP into the
            // park. The whole answer was dropped, the port with it, and the
            // Play that followed sat waiting for an UP that had already come.
            var r = rig();
            tapped(r);
            verify(r.e.pauseGesture(1030000, 29000) >= 0);
            r.mock._tsPaused = true;
            r.mock._wantsPlaying = false;
            r.mock.playingNow = false;
            r.e.backToLive(1040000);
            r.mock.tsOnPausableTap = false;          // the player is still on the tap that was taken down
            answer(r, ": TS_URL;", "__TS_URL_OK__", 1040050);
            answer(r, ": TS_SRV;", "__TS_SRV_UP__ port=40000", 1040400);
            compare(r.mock.played.length, 1, "an UP plays nothing over a park");
            verify(r.e.serveUp, "the tap that answered is forgotten");
            compare(r.e.relayUrl, "http://127.0.0.1:40000/");
            verify(!r.e.waitingForTap);
            // Play: the park has no place left to resume, so the station is
            // started like any other, and that start must not wait.
            verify(!r.e.resumeGesture(1045000));
            r.mock._tsPaused = false;
            r.mock._wantsPlaying = true;
            var arms = urlWrites(r);
            verify(r.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 1045000, true, true));
            compare(urlWrites(r), arms + 1, "the start waits for a tap that is already up");
        }

        function test_a_return_to_live_from_a_park_is_a_first_start_data() {
            return [{ tag: "address not written", url: "__TS_URL_FAIL__", tap: "" },
                    { tag: "no tap twice", url: "__TS_URL_OK__", tap: "__TS_SRV_DOWN__" }];
        }

        function test_a_return_to_live_from_a_park_is_a_first_start(data) {
            // The player is silent when Live is pressed from a park, so the
            // new capture is all there is to hear: when it cannot start, the
            // station is owed the direct attempt a first start gets. A
            // listener behind live still has sound, and their return is not one.
            var r = rig();
            tapped(r);
            verify(r.e.pauseGesture(1030000, 29000) >= 0);
            r.mock.playingNow = false;
            r.e.backToLive(1040000);                 // the caller has ended the park
            verify(r.e.waitingForTap, "a return from a park is not taken for a first start");
            var before = r.mock.played.length;
            answer(r, ": TS_URL;", data.url, 1040050);
            if (data.tap !== "") {
                answer(r, ": TS_SRV;", data.tap, 1040300);
                answer(r, ": TS_SRV;", data.tap, 1040600);
            }
            compare(r.mock.played.length, before + 1);
            compare(r.mock.played[before].kind, "direct");
            compare(r.mock.played[before].url, "http://s1.radio.ee/gold.flac");

            var behind = rig();
            tapped(behind);
            verify(behind.e.pauseGesture(1030000, 29000) >= 0);
            behind.e.shifted = true;
            behind.e.backToLive(1040000);
            verify(!behind.e.waitingForTap);
        }

        function test_the_end_of_a_part_leaves_the_header_alone() {
            // The player reports the end of a part like any stop: first it
            // is no longer playing, then EndOfMedia. The stopped edge wiped
            // title and cover, and every song on a station that chains per
            // song blinked out and was painted again.
            var r = rig();
            tapped(r);
            verify(r.e.partEnds(1012000), "the tap has named the next part: this stop may be the end of one");
            verify(r.e.relayPlaybackFell(1012000, 0));
            wait(20);
            compare(r.mock.metadata, "Artist - Song\t");
        }

        function test_a_stop_that_was_no_parts_end_clears_the_header_after_all() {
            // The tap names the next part seconds before the player has
            // played the old one out, and a stop pressed in those seconds
            // looks the same from the edge. No part was opened: the header
            // is cleared once the stop's own signals are through.
            var r = rig();
            tapped(r);
            verify(r.e.partEnds(1012000));
            compare(r.mock.metadata, "Artist - Song\t");
            tryCompare(r.mock, "metadata", "");
            // Also when the stop was another station's start.
            var s = rig();
            tapped(s);
            verify(s.e.partEnds(1012000));
            verify(s.e.armRelay("http://s2.radio.ee/other.flac", "Other", 1012001, true, true));
            tryCompare(s.mock, "metadata", "");
        }

        function test_a_header_someone_holds_is_not_cleared_a_turn_late_data() {
            return [{ tag: "parked" }, { tag: "behind live" }, { tag: "back to live" }];
        }

        function test_a_header_someone_holds_is_not_cleared_a_turn_late(data) {
            var r = rig();
            tapped(r);
            verify(r.e.partEnds(1012000));
            if (data.tag === "parked") r.mock._tsPaused = true;
            if (data.tag === "behind live") r.e.shifted = true;
            if (data.tag === "back to live") r.e.liveReturnAt = 1012000;
            wait(20);
            compare(r.mock.metadata, "Artist - Song\t");
        }

        function test_a_stop_with_no_part_named_is_the_callers_to_clear() {
            var r = rig();
            tapped(r);
            r.e.srvPortPath = "/nonexistent/none";
            verify(!r.e.partEnds(1012000));
            // Named, but the player is not on the tap.
            var off = rig();
            tapped(off);
            off.mock.tsOnPausableTap = false;
            verify(!off.e.partEnds(1012000));
            // A plain pause buffer has no parts.
            var plain = rig();
            armed(plain);
            verify(!plain.e.partEnds(1012000));
            wait(20);
            compare(r.mock.metadata, "Artist - Song\t");
            compare(off.mock.metadata, "Artist - Song\t");
        }

        function test_the_doors_own_stop_is_part_of_the_turn() {
            // An error can end a part with the player still called playing;
            // the stop then comes from the door, inside the engine's call,
            // when the part named a moment ago is already the current one.
            var r = rig();
            tapped(r);
            var kept = null;
            r.mock.duringRelay = function() { kept = r.e.partEnds(1012000); };
            verify(r.e.relayPlaybackFell(1012000, 0));
            compare(kept, true);
            r.mock.duringRelay = null;
            verify(!r.e.partEnds(1012100), "the turn is over with the call");
            wait(20);
            compare(r.mock.metadata, "Artist - Song\t");
        }

        function test_the_next_parts_first_sound_is_not_a_new_listen() {
            var r = rig();
            tapped(r);
            verify(!r.e.partTurned(1011900));
            verify(r.e.relayPlaybackFell(1012000, 0));
            verify(r.e.partTurned(1012240), "the part the tap named is opening");
            verify(!r.e.partTurned(1012000 + r.e.partTurnMs), "a start long after it is a start");
            // Another station's start is one at once.
            var s = rig();
            tapped(s);
            verify(s.e.relayPlaybackFell(1012000, 0));
            verify(s.e.armRelay("http://s2.radio.ee/other.flac", "Other", 1012100, true, true));
            verify(!s.e.partTurned(1012200));
        }

        function test_a_capped_relay_writer_rearms_quietly() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var n = r.mock.execLog.length;
            // The window cap ends the writer an hour in; a live listener
            // must not be left coasting into silence.
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=0 bytes=99999999", 4600000);
            verify(r.mock.execLog.length > n);
            verify(r.mock.execLog[n].indexOf(": TS_STOP;") === 0);
            verify(r.e.relay);
            verify(r.e.active);
        }

        function test_a_relay_writer_dying_at_birth_does_not_spin() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            var n = r.mock.execLog.length;
            // Dead upstream: the writer lived seconds, not minutes — a
            // quiet re-arm would just die the same death in a loop.
            r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__ rc=1 bytes=0", 1005000);
            compare(r.mock.execLog.length, n);
            verify(!r.e.active);
        }

        function test_a_full_station_keeps_its_live_relay_available_data() {
            return [{tag: "waiting for tap", pending: true, parked: false},
                    {tag: "local player open", pending: false, parked: false},
                    {tag: "parked player", pending: false, parked: true},
                    {tag: "expired order", pending: false, lapsed: true}];
        }

        function test_a_full_station_keeps_its_live_relay_available(data) {
            var r = rig();
            var url = "http://stream.radioparadise.com/mellow-flac";
            verify(r.e.armRelay(url, "Mellow", 1000000, true, true));
            r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
            if (!data.pending)
                r.e.handleExec(r.mock.execLog[2], "__TS_SRV_UP__ port=34567", 1002000);
            r.mock._tsPaused = Boolean(data.parked);
            r.mock.lapsed = Boolean(data.lapsed);
            var before = r.mock.played.length;
            r.e.handleExec(r.mock.execLog[1], "__TS_STATION_BUSY__\n__TS_EXIT__ rc=22 bytes=0", 1006000);
            compare(r.mock.played.length, before + (data.parked || data.lapsed ? 0 : 1));
            if (!data.parked && !data.lapsed) compare(r.mock.played[before].kind, "busy");
            verify(!r.e.active);
            verify(r.e.armRelay(url, "Mellow", 1010000, true, true),
                   "A manual retry can immediately use the local FLAC decoder again");
        }

        function test_back_to_live_raises_the_keep_before_it_touches_the_player() {
            // Seen by the listener: back from a pause the cover was gone and
            // had to be waited for. The flag went down and the player was
            // stopped in one breath, and the stopped edge wiped the header.
            var r = rig();
            r.mock.engine = r.e;
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            verify(!r.e.sleeveKept(1200000));
            r.e.backToLive(1200000);
            var last = r.mock.played[r.mock.played.length - 1];
            compare(last.kind, "live");
            verify(last.keep);
        }

        function test_a_relays_catch_up_raises_the_keep_too() {
            var r = rig({ timeshiftEnabled: false });
            relayed(r);
            verify(r.e.pauseGesture(1100000) > 0);
            verify(r.e.resumeGesture());
            r.e.backToLive(1200000);
            verify(r.e.sleeveKept(1200000 + 4000));
        }

        function test_a_press_that_does_nothing_raises_nothing() {
            var r = rig();
            armed(r);
            r.e.backToLive(1200000);      // live already: not shifted, not parked
            verify(!r.e.sleeveKept(1200000));
        }

        function test_a_title_from_live_ends_the_keep_and_a_stop_refuses_it() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            r.e.backToLive(1200000);
            verify(r.e.sleeveKept(1201000));
            // The listener pressed stop on the way back.
            r.mock._wantsPlaying = false;
            verify(!r.e.sleeveKept(1201000));
            r.mock._wantsPlaying = true;
            // Live spoke: the header is live's from here on.
            r.e.liveTitleSeen();
            verify(!r.e.sleeveKept(1201000));
            compare(r.e.liveReturnAt, 0);
        }

        function test_a_return_nobody_confirmed_gives_the_header_back_empty() {
            // A station that sends no titles must not wear the old one for good.
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            r.e.backToLive(1200000);
            r.e._sleeveExpired();
            compare(r.mock.metadata, "");
            compare(r.e.liveReturnAt, 0);
        }

        function test_a_confirmed_return_and_a_new_park_keep_their_title() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            r.e.backToLive(1200000);
            r.e.liveTitleSeen();
            r.e._sleeveExpired();
            compare(r.mock.metadata, "Artist - Song\t");
            // Parked again before the deadline: the park owns the header now.
            r.e.backToLive(1300000);
            r.e.liveReturnAt = 1300000;
            r.mock._tsPaused = true;
            r.e._sleeveExpired();
            compare(r.mock.metadata, "Artist - Song\t");
        }

        function test_back_to_live_keeps_a_running_writer() {
            var r = rig();
            armed(r);
            r.e.pauseGesture(1100000);
            r.e.resumeGesture();
            r.e.backToLive();
            compare(r.mock.played[r.mock.played.length - 1].kind, "live");
            verify(r.e.active);                  // the buffer keeps growing
            verify(r.e.writerUp);
        }
    function test_the_park_button_stops_promising_what_the_floor_refuses() {
        // "It jumped straight to live" starts here: for the first seconds
        // of a station there is too little buffer to resume into, the
        // gesture refuses, and the caller performs a full stop — while the
        // button showed a pause icon the whole time.
        var r = rig({ timeshiftEnabled: true });
        armed(r);
        var t0 = 1000000;
        compare(r.e.parkable, false);                       // the countdown runs
        compare(r.e.pauseGesture(t0 + 1000), -1);           // one second of buffer
        // The button's promise arrives on its own clock — and it must
        // ARRIVE: bound to Date.now() in a binding it never did.
        tryVerify(function() { return r.e.parkable; }, 8000);
        verify(r.e.pauseGesture(t0 + 30000) >= 0);
    }

    function test_an_hour_capped_station_loses_the_park_honestly() {
        // Checked rather than assumed: when the writer exits at the window
        // cap, a listener who is NOT already shifted loses the arm, so the
        // pause icon disappears instead of offering a park that cannot be
        // served. The frozen-capture branch is unreachable for them by
        // design — this test is what keeps that claim true.
        var r = rig({ timeshiftEnabled: true });
        armed(r);
        var t0 = 1000000;
        r.e.handleExec(r.mock.execLog[1], "__TS_EXIT__", t0 + 3600000);
        verify(r.e.windowFull);
        verify(!r.e.writerUp);
        compare(r.e.active, false);
        compare(r.e.parkable, false);
        compare(r.e.pauseGesture(t0 + 3600000), -1);
    }


    function test_the_relay_shell_matches_the_stream_family() {
        // Issue #11: the relay buffer was hard-coded .ogg, ffmpeg refused
        // to mux the reporter's mp3 into it, the writer died at birth and
        // the player got a tap serving an empty file. Measured live: mp3
        // into ogg = 0 bytes; the same stream into mka = 131 KB in eight
        // seconds. Ogg-family streams keep their Ogg shell.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        verify(r.e.bufPath.indexOf(".mka") !== -1);   // mp3-ish: Matroska
        r.e.reset(false);
        verify(r.e.armRelay("https://x.example/stream.flac", "F3", 2000000));
        verify(r.e.bufPath.indexOf(".ogg") !== -1);   // Ogg-family keeps Ogg
    }

    function test_a_relay_writer_dead_at_birth_returns_the_player_to_live() {
        // Zero bytes on disk is "this stream cannot be relayed", never "a
        // filled window": the old filing left active=false with a live tap
        // serving nothing, silence behind a playing icon (issue #11).
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        var runCmd = "";
        for (var i = 0; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": TS_RUN;") === 0) runCmd = r.mock.execLog[i];
        verify(runCmd !== "");
        var liveBefore = r.mock.played.filter(function(x){return x.kind==="live";}).length;
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=234 bytes=0", 1004800);
        var lives = r.mock.played.filter(function(x){return x.kind==="live";});
        compare(lives.length, liveBefore + 1);              // back to the stream
        compare(lives[lives.length - 1].url, "https://atma.fm/channel1");
        verify(!r.e.active);
        verify(!r.e.windowFull);                            // NOT filed as a full window
    }

    function test_a_catalog_codec_verdict_overrules_the_bare_address() {
        // radiomast serves FLAC from a path with no extension at all, so
        // the address alone says "mp3-ish" and the writer would get a
        // Matroska shell — whose titles the oggbuf reader cannot read.
        // The caller knows better (the directory reported the codec) and
        // its verdict must win over the URL guess.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://streams.radiomast.io/abc123", "R", 1000000, true));
        verify(r.e.bufPath.indexOf(".ogg") !== -1);
        // And an internal re-arm of the SAME stream — the playback-fell
        // and window-cap roads pass no verdict — keeps the remembered
        // family instead of re-deriving a worse one from the bare URL.
        verify(r.e.armRelay("https://streams.radiomast.io/abc123", "R", 2000000));
        verify(r.e.bufPath.indexOf(".ogg") !== -1);
    }

    function test_a_first_relay_stream_falls_back_only_for_its_current_listener_data() {
        return ["config", "writer", "empty", "tap", "park", "stop", "switch", "lapse", "ready", "tool-after-port", "already-live"]
            .map(function(row) { return { tag: row }; });
    }

    function test_a_first_relay_stream_falls_back_only_for_its_current_listener(data) {
        var r = rig(), url = "https://radio.example/live.ogg", tag = data.tag;
        r.mock.playingNow = false;
        verify(r.e.armRelay(url, "First", 1000000, true, tag !== "already-live"));
        var write = r.mock.execLog[0];
        if (tag === "config") {
            r.e.handleExec(write, "__TS_URL_FAIL__", 1000100);
        } else {
            r.e.handleExec(write, "__TS_URL_OK__", 1000100);
            var run = r.mock.execLog[1], serve = r.mock.execLog[2];
            if (tag === "park") r.mock._tsPaused = true;
            if (tag === "stop") r.e.disarm();
            if (tag === "switch") r.e.armRelay(url + "2", "Next", 1000200, true, true);
            if (tag === "lapse") r.mock.lapsed = true;
            if (tag === "tap") {
                r.e.handleExec(serve, "__TS_SRV_DOWN__", 1000300);
                compare(r.mock.played.length, 0);
                r.e.handleExec(serve, "__TS_SRV_DOWN__", 1000400);
            } else if (tag === "ready" || tag === "tool-after-port") {
                r.e.handleExec(serve, "__TS_SRV_UP__ port=40001", 1000300);
                if (tag === "tool-after-port") r.e.handleExec(run, "__TS_NO_TOOL__", 1000400);
            } else {
                r.e.handleExec(run, tag === "empty" ? "__TS_EXIT__ rc=1 bytes=0" : "__TS_NO_TOOL__", 1000300);
            }
        }
        if (["config", "writer", "empty", "tap"].indexOf(tag) >= 0) {
            compare(r.mock.played.length, 1, "the station still needs a player if its first relay cannot start");
            compare(r.mock.played[0].kind, "direct");
            compare(r.mock.played[0].url, url);
        } else if (tag === "tool-after-port") {
            compare(r.mock.played.length, 2);
            compare(r.mock.played[1].kind, "direct");
            compare(r.mock.played[1].url, url);
        } else if (tag === "ready") {
            compare(r.mock.played.length, 1);
            compare(r.mock.played[0].kind, "relay");
        } else {
            compare(r.mock.played.length, 0);
        }
    }

    function test_one_birth_death_ends_the_re_arming_for_ten_minutes() {
        // Freeze, rescue, birth-death, live, freeze again — each round
        // audible. A stream whose writer died at birth once already gets
        // no second writer for ten minutes: the rescue's re-arm is refused.
        // Not for the whole session, though — a wifi handover at the wrong
        // second used to cost the station its relay until a restart.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        var runCmd = "";
        for (var i = 0; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": TS_RUN;") === 0) runCmd = r.mock.execLog[i];
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=234 bytes=0", 1004800);
        var n = r.mock.execLog.length;
        verify(!r.e.armRelay("https://atma.fm/channel1", "Atma", 1010000));
        compare(r.mock.execLog.length, n);                  // no new writer spawned
        verify(!r.e.active);
        // Eleven minutes on, the verdict has expired and the arm goes out.
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1004800 + 11 * 60 * 1000));
        verify(r.mock.execLog.length > n);
    }

    function test_back_to_live_can_catch_up_once_the_ban_expires() {
        // "Back to live" on a relayed station is a fresh capture, so it goes
        // through armRelay — and it handed it a literal 0 for the clock. Once
        // the ten-minute birth-death window arrived, 0 minus a real timestamp
        // was hugely negative, which is inside any window for ever: a station
        // that lost its writer once could never be caught back up again.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        var runCmd = "";
        for (var i = 0; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": TS_RUN;") === 0) runCmd = r.mock.execLog[i];
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=234 bytes=0", 1004800);
        var n = r.mock.execLog.length;
        // Inside the window the press is still refused…
        r.e.streamUrl = "https://atma.fm/channel1"; r.e.relay = true; r.e.shiftPosMs = 0;
        r.e.backToLive(1010000);
        compare(r.mock.execLog.length, n);
        // …and eleven minutes on the same press arms a writer.
        r.e.streamUrl = "https://atma.fm/channel1"; r.e.relay = true; r.e.shiftPosMs = 0;
        r.e.backToLive(1004800 + 11 * 60 * 1000);
        verify(r.mock.execLog.length > n);
    }

    function test_a_parked_relay_is_not_rebuilt_by_a_late_player_error() {
        // The park stops the player but leaves the source pointing at the tap.
        // When the tap's own ffmpeg then falls over, Qt raises an error against
        // that stopped source — and the rebuild brought the room back up over
        // the listener's pause. Same terminus as the window cap, second door.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        r.mock._tsPaused = true;
        r.mock.playingNow = false;
        var cmdsBefore = r.mock.execLog.length;
        verify(!r.e.relayPlaybackFell(1200000));        // declined
        compare(r.mock.execLog.length, cmdsBefore);      // nothing re-armed
        // …and a live listener still gets the rebuild that keeps the music on.
        r.mock._tsPaused = false;
        r.mock.playingNow = true;
        verify(r.e.relayPlaybackFell(1200000));
        verify(r.mock.execLog.length > cmdsBefore);
    }

    function test_a_parked_relay_is_not_woken_by_its_own_window_cap_data() {
        return [{tag: "stopped", playing: false}, {tag: "stop pending", playing: true}];
    }

    function test_a_parked_relay_is_not_woken_by_its_own_window_cap(data) {
        // The capture writer carries ffmpeg's -t <window>, so it exits on its
        // own after an hour. For a LIVE relay listener that exit is a re-arm —
        // the player coasts while a fresh tap comes up. Over a PARK it was a
        // wake-up call: the re-arm went out, the tap's UP ack reached
        // tsPlayRelay, and tsPlayRelay clears _tsPaused and plays. An Ogg or
        // FLAC station paused before lunch started itself an hour later with
        // nobody in the room — issue #13's shape, from a wall clock alone.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        var runCmd = "";
        for (var i = 0; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": TS_RUN;") === 0) runCmd = r.mock.execLog[i];
        verify(runCmd !== "");
        // The listener parks it and walks away.
        r.mock._tsPaused = true;
        r.mock.playingNow = data.playing;
        var cmdsBefore = r.mock.execLog.length;
        var playedBefore = r.mock.played.length;
        // An hour on, the writer reaches its cap and exits cleanly.
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=0 bytes=9000000", 1000000 + 61 * 60 * 1000);
        compare(r.mock.execLog.length, cmdsBefore);    // no re-arm went out
        compare(r.mock.played.length, playedBefore);   // and nothing played
    }

    function test_a_live_relay_still_re_arms_when_its_writer_caps() {
        // The positive control for the test above: without a park, the same
        // clean exit must still re-arm, or the guard has cured the wake-up by
        // breaking the hour-long listening it was written for.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        var runCmd = "";
        for (var i = 0; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": TS_RUN;") === 0) runCmd = r.mock.execLog[i];
        var cmdsBefore = r.mock.execLog.length;
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=0 bytes=9000000", 1000000 + 61 * 60 * 1000);
        verify(r.mock.execLog.length > cmdsBefore);    // the re-arm went out
    }

    // A relay with its tap up and the player drinking from it, plus the
    // writer's command so a test can end it.
    function relayPlaying(r) {
        verify(r.e.armRelay("http://s1.radio.ee/gold.flac", "Gold", 1000000));
        r.e.handleExec(r.mock.execLog[0], "__TS_URL_OK__", 1000000);
        r.e.handleExec(r.mock.execLog[2], "__TS_SRV_UP__ port=34567", 1002000);
        compare(r.mock.played.length, 1);
        compare(r.mock.played[0].kind, "relay");
        return r.mock.execLog[1];
    }

    function urlWrites(r) {
        return r.mock.execLog.filter(function(c) { return c.indexOf(": TS_URL;") === 0; }).length;
    }

    function test_a_relay_nobody_is_listening_to_does_not_re_arm_at_its_cap() {
        // Removing the playing station, adding one, or Apply in the settings
        // stops the player with a bare stop(): no park flag, no disarm. The
        // engine stayed armed behind a silent room, and when the writer
        // reached its window cap an hour later the re-arm went out, the tap
        // answered UP and the station played by itself.
        var r = rig({ timeshiftEnabled: false });
        var runCmd = relayPlaying(r);
        // What the list's write leaves behind.
        r.mock.playingNow = false;
        r.mock._wantsPlaying = false;
        var arms = urlWrites(r);
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=0 bytes=480000000", 1000000 + 60 * 60 * 1000);
        compare(urlWrites(r), arms);                 // no new arm went out
        compare(r.mock.played.length, 1);            // and nothing played
        verify(!r.e.active);                         // the arm is given up
        // The hour on disk still goes with the next teardown.
        r.e.disarm();
        verify(r.mock.execLog[r.mock.execLog.length - 1].indexOf(": TS_STOP;") === 0);
    }

    function test_an_upstream_drop_a_minute_in_re_arms_only_for_a_listener() {
        // The other way a writer ends: the station drops the connection. One
        // that lived its first minute earns a quiet re-arm, at exactly sixty
        // seconds too, but only while somebody is listening.
        var quiet = rig({ timeshiftEnabled: false });
        var quietRun = relayPlaying(quiet);
        quiet.mock.playingNow = false;
        var arms = urlWrites(quiet);
        quiet.e.handleExec(quietRun, "__TS_EXIT__ rc=1 bytes=1400000", 1000000 + 60000);
        compare(urlWrites(quiet), arms);
        compare(quiet.mock.played.length, 1);

        var heard = rig({ timeshiftEnabled: false });
        var heardRun = relayPlaying(heard);
        arms = urlWrites(heard);
        heard.e.handleExec(heardRun, "__TS_EXIT__ rc=1 bytes=1400000", 1000000 + 60000);
        compare(urlWrites(heard), arms + 1);
    }

    function test_an_exit_line_without_a_usable_size_wakes_no_empty_room_data() {
        return [
            { tag: "no byte count", ack: "__TS_EXIT__" },
            { tag: "a size that is not a number", ack: "__TS_EXIT__ rc=0 bytes=lots" },
            { tag: "a size past any disk", ack: "__TS_EXIT__ rc=0 bytes=480000000000000000000000000000" }
        ];
    }

    function test_an_exit_line_without_a_usable_size_wakes_no_empty_room(data) {
        // Only a plain zero means a birth death. Every other exit line reaches
        // the re-arm, so each of them has to meet the same question there.
        var r = rig({ timeshiftEnabled: false });
        var runCmd = relayPlaying(r);
        r.mock.playingNow = false;
        var arms = urlWrites(r);
        r.e.handleExec(runCmd, data.ack, 1000000 + 60 * 60 * 1000);
        compare(urlWrites(r), arms);
        compare(r.mock.played.length, 1);
    }

    function test_a_parked_room_is_not_woken_by_a_writers_death() {
        // A listener who parked the radio chose silence. The relay writer
        // dying behind that silence is bookkeeping, not a licence to start
        // full-volume live sound over their choice.
        var r = rig({ timeshiftEnabled: true });
        verify(r.e.armRelay("https://atma.fm/channel1", "Atma", 1000000));
        r.e.handleExec(r.mock.execLog[r.mock.execLog.length - 1], "__TS_URL_OK__", 1000000);
        var runCmd = "";
        for (var i = 0; i < r.mock.execLog.length; i++)
            if (r.mock.execLog[i].indexOf(": TS_RUN;") === 0) runCmd = r.mock.execLog[i];
        r.mock.playingNow = false;
        var liveBefore = r.mock.played.filter(function(x){return x.kind==="live";}).length;
        r.e.handleExec(runCmd, "__TS_EXIT__ rc=234 bytes=0", 1004800);
        var liveAfter = r.mock.played.filter(function(x){return x.kind==="live";}).length;
        compare(liveAfter, liveBefore);                     // silence stays silent
        verify(!r.e.active);
    }

    }

}

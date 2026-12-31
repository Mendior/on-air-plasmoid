// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The recording engine, driven through a mock app. The two-stage capture is
// asserted on the exact command strings it emits — the URL reaches disk in an
// owner-only config the transfer reads with -K, never on ffmpeg's argv, which
// is the whole point of the staging. The completion handler's verdicts (saved,
// interrupted, tool missing) and the schedule round-trip are exercised too.
import QtQuick
import QtTest
import "../../package/contents/ui"
import "../../package/contents/ui/RecLogic.js" as RecLogic
import "../../package/contents/ui/SeqLogic.js" as SeqLogic

TestCase {
    id: tc
    name: "RecordingEngine"

    property var execLog: []
    property var notified: []
    property string noticeFile: ""
    property string stagedWrite: ""
    property int seq: 0

    function i18n(s) {
        var out = s;
        for (var i = 1; i < arguments.length; i++) out = out.replace("%" + i, arguments[i]);
        return out;
    }

    Component { id: engineComp; RecordingEngine {} }

    function makeEngine(cfgOverrides, appOverrides) {
        tc.execLog = []; tc.notified = []; tc.seq = 0; tc.noticeFile = "";
        var cfg = { recSchedules: "[]", recordFormat: "original", recordMaxMinutes: 120,
                    schedTzOffset: 0 };
        for (var k in (cfgOverrides || {})) cfg[k] = cfgOverrides[k];
        var app = {
            exec: function(c) { tc.execLog.push(c); },
            nextSeq: function() { return ++tc.seq; },
            notify: function(t, x, i, path) { tc.notified.push(t); tc.noticeFile = path || ""; },
            downloadDirPath: "/home/x/Music/OnAir",
            _mprisRunDir: "/run/user/1000",
            _mprisId: "42",
            isPlaying: function() { return true; },
            playerSourceString: function() { return "https://s.example/stream"; },
            upstreamSourceString: function() { return "https://s.example/stream"; },
            currentStation: "Test Radio",
            fadeStopInProgress: false
        };
        for (var a in (appOverrides || {})) app[a] = appOverrides[a];
        return engineComp.createObject(tc, { app: app, cfg: cfg });
    }

    function _lastExec() { return tc.execLog[tc.execLog.length - 1]; }
    // The answer to the address write the engine sent last, as the shell
    // hands it back: the command itself and what it printed. The write
    // names its recording, so a bare ": REC_URL;" is nobody's answer.
    function _urlAck(e, out) {
        var w = _urlWrites();
        return w.length > 0 && e.handleExec(w[w.length - 1], out, "", 0);
    }

    function test_staging_writes_the_url_owner_only_then_the_capture_reads_it() {
        var e = makeEngine();
        e._recStart("Test Radio", "https://s.example/stream?token=SECRET", 3600, false);
        verify(e.recording);
        // Stage one: the URL goes to an owner-only file, not onto any argv.
        compare(tc.execLog.length, 1);
        verify(_lastExec().indexOf(": REC_URL ") === 0);
        verify(_lastExec().indexOf("umask 077") !== -1);
        // The pending capture command is armed but not yet run.
        verify(e._recPending !== null);
        verify(e._recPending.cmd.indexOf(": REC_START;") === 0);
        // Stage two: the config lands, the capture starts — curl reads the URL
        // via -K, ffmpeg never learns the address.
        verify(_urlAck(e, "__REC_URL_OK__"));
        verify(_lastExec().indexOf(": REC_START;") === 0);
        verify(_lastExec().indexOf("curl") !== -1);
        verify(_lastExec().indexOf("-K ") !== -1);
        verify(_lastExec().indexOf("ffmpeg") !== -1);
        // The secret token rides only inside the quoted config write, never bare.
        verify(_lastExec().indexOf("SECRET") === -1);
        e.destroy();
    }

    function test_the_rec_button_records_the_station_not_the_timeshift_tap() {
        // While the timeshift tap feeds the player, the player's source reads
        // 127.0.0.1 — a port with exactly one seat, already taken. Pressing
        // REC there used to curl that closed port for twenty retries and hand
        // back __REC_EMPTY__ (traced 2026-09-03 on a FLAC station). The
        // recorder has to ask for the station's own address instead.
        var e = makeEngine({}, {
            playerSourceString: function() { return "http://127.0.0.1:41234/"; },
            upstreamSourceString: function() { return "https://s.example/live.flac"; }
        });
        e.recStartCurrent();
        verify(e.recording);
        compare(tc.execLog.length, 1);
        verify(_lastExec().indexOf(": REC_URL ") === 0);
        verify(_lastExec().indexOf("s.example/live.flac") !== -1);
        verify(_lastExec().indexOf("127.0.0.1") === -1);
        // main.qml lets the recording run on when this same stream starts again.
        compare(e._recUrl, "https://s.example/live.flac");
        e.destroy();
    }

    function test_a_control_char_in_the_url_is_refused_before_any_exec() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/\nstream", 3600, false);
        // No REC_URL emitted; the recording aborts and frees itself.
        compare(e.recording, false);
        compare(tc.notified.length, 1);
        e.destroy();
    }

    function test_a_failed_url_stage_aborts_and_frees_the_slot() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        verify(_urlAck(e, "__REC_URL_FAIL__"));
        compare(e.recording, false);
        e.destroy();
    }

    function test_a_clean_full_capture_reports_saved() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 60, false);
        e.recElapsedSec = 60;                       // ran to the end
        _urlAck(e, "__REC_URL_OK__");
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999", "", 0));
        compare(e.recording, false);
        compare(tc.notified.length, 1);
        verify(tc.notified[0].indexOf("saved") !== -1);
        e.destroy();
    }

    function test_a_missing_ffmpeg_is_named_not_blamed_on_the_stream() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 60, false);
        _urlAck(e, "__REC_URL_OK__");
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__NO_FFMPEG__", "", 0));
        compare(tc.notified.length, 1);
        verify(tc.notified[0].indexOf("ffmpeg") !== -1);
        e.destroy();
    }

    function test_stop_sends_a_targeted_sigint() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        _urlAck(e, "__REC_URL_OK__");
        tc.execLog = [];
        e.recStop();
        verify(e._recStopRequested);
        verify(_lastExec().indexOf(": REC_STOP") === 0 || _lastExec().indexOf("kill -INT") !== -1);
        e.destroy();
    }

    function test_schedule_add_remove_roundtrips_through_config() {
        var e = makeEngine();
        // addRecSchedule returns nothing (matches the original) — assert on
        // the state it built, not on a return value.
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "daily", 0);
        compare(e.recSchedules.length, 1);
        var e2 = makeEngine({ recSchedules: e.cfg.recSchedules });
        e2._loadRecSchedules();
        compare(e2.recSchedules.length, 1);
        e2.removeRecSchedule(0);
        compare(e2.recSchedules.length, 0);
        e.destroy(); e2.destroy();
    }

    function test_a_healed_station_moves_its_scheduled_recordings() {
        // A schedule has no heal road of its own: on the dead address ffmpeg
        // simply fails, every day, and the programme is never recorded.
        var e = makeEngine();
        e.addRecSchedule("Rock FM", "https://old.example/live", 20, 0, 60, "weekly", 5);
        e.addRecSchedule("Other", "https://other.example/live", 7, 30, 30, "daily", 0);
        var nextRun = e.recSchedules[0].nextRun;
        verify(e.retargetStation("https://old.example/live", "https://new.example/live"));
        compare(e.recSchedules[0].url, "https://new.example/live");
        compare(e.recSchedules[0].station, "Rock FM");
        compare(e.recSchedules[0].nextRun, nextRun);
        compare(e.recSchedules[1].url, "https://other.example/live");
        compare(JSON.parse(e.cfg.recSchedules)[0].url, "https://new.example/live");
        verify(!e.retargetStation("https://nobody.example/x", "https://new.example/live"));
        verify(!e.retargetStation("", "https://new.example/live"));
        verify(!e.retargetStation("https://new.example/live", ""));
        e.destroy();
    }

    // ── A station that moves while its programme is being recorded ────────

    // An entry due now on the old address, its capture started and running.
    function _capturingOnTheOldAddress(repeat) {
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};   // shared, lives in main
        e.addRecSchedule("Rock FM", "https://old.example/live", 7, 30, 60, repeat, 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        _urlAck(e, "__REC_URL_OK__");
        verify(e.recording);
        return e;
    }

    function test_a_station_moved_mid_capture_is_still_the_captures_own_data() {
        return [
            { tag: "once", repeat: "once", left: 0 },
            { tag: "daily", repeat: "daily", left: 1 }
        ];
    }

    function test_a_station_moved_mid_capture_is_still_the_captures_own(data) {
        // An entry is filed under address@time. The move rewrote the address
        // and the running capture kept the old filing, so the next tick took
        // its own recording for somebody else's and said "skipped", and the
        // finished capture found no entry to settle: a "once" stayed in the
        // list and was called missed when its window closed.
        var e = _capturingOnTheOldAddress(data.repeat);
        verify(e.retargetStation("https://old.example/live", "https://new.example/live"));
        tc.notified = [];
        e._recScheduleTick();
        compare(tc.notified.length, 0);
        e.recElapsedSec = 3600;
        e.recCapturedSec = 3600;
        var capturedFile = e._recFilePath;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999", "", 0));
        compare(tc.notified.length, 1);
        verify(tc.notified[0].indexOf("Recording saved") === 0);
        verify(capturedFile.length > 0);
        compare(tc.noticeFile, capturedFile, "The notification must open this occurrence's file");
        compare(e.recSchedules.length, data.left);
        if (data.left === 1) verify(e.recSchedules[0].nextRun > Date.now());
        // Nothing is left for a later tick to call missed.
        e._recScheduleTick();
        compare(tc.notified.length, 1);
        e.destroy();
    }

    function test_a_capture_stopped_by_hand_after_the_move_spends_its_entry() {
        var e = _capturingOnTheOldAddress("once");
        e.retargetStation("https://old.example/live", "https://new.example/live");
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=99999999", "", 0));
        compare(e.recSchedules.length, 0);
        e.destroy();
    }

    function test_a_capture_that_fails_after_the_move_backs_off_under_the_new_address() {
        // The capture was still on the address that died. It ends at once,
        // and the entry it retries under is the one the list holds now.
        var e = _capturingOnTheOldAddress("once");
        e.retargetStation("https://old.example/live", "https://new.example/live");
        e.recElapsedSec = 1;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=1 bytes=0", "", 0));
        var key = e._recSchedKey(e.recSchedules[0]);
        compare(e._recRetryCount[key], 1);
        // Inside the backoff the tick leaves it alone.
        tc.execLog = [];
        e._recScheduleTick();
        compare(_urlWrites().length, 0);
        e.destroy();
    }

    function test_a_move_lets_a_failing_entry_try_the_new_address_at_once() {
        // The backoff was earned by the address that went away. Carried
        // over, it kept the programme waiting on an address that answers.
        var e = _capturingOnTheOldAddress("once");
        e.recElapsedSec = 1;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=1 bytes=0", "", 0));
        verify(!e.recording);
        var was = e._recSchedKey(e.recSchedules[0]);
        verify(e._recRetryAfter[was] > Date.now());
        e.retargetStation("https://old.example/live", "https://new.example/live");
        compare(e._recRetryCount[was], undefined);
        compare(e._recRetryAfter[was], undefined);
        tc.execLog = [];
        e._recScheduleTick();
        compare(_urlWrites().length, 1);
        verify(e.recording);
        e.destroy();
    }

    // ── What the engine keeps about an occurrence ─────────────────────────
    // Four books filed under address@time. An occurrence that moves or is
    // done takes its own lines out, and every other entry keeps its own.
    function _books(e, own, other) {
        var count = {}, after = {}, empty = {}, said = {};
        count[own] = 2; count[other] = 3;
        after[own] = Date.now() - 1000; after[other] = Date.now() + 60000;
        empty[own] = true; empty[other] = false;
        said[own] = true; said[other] = true;
        e._recRetryCount = count; e._recRetryAfter = after;
        e._recDoorEmpty = empty; e._recSchedNotified = said;
    }
    function _bookKeys(e) {
        return [e._recRetryCount, e._recRetryAfter, e._recDoorEmpty, e._recSchedNotified].map(
            function(book) { return Object.keys(book).sort(); });
    }

    function test_a_moved_occurrence_takes_only_its_own_lines_along() {
        var e = makeEngine();
        e.addRecSchedule("Rock FM", "https://old.example/live", 7, 30, 60, "daily", 0);
        e.addRecSchedule("Other", "https://other.example/live", 8, 0, 60, "daily", 0);
        var was = e._recSchedKey(e.recSchedules[0]);
        var other = e._recSchedKey(e.recSchedules[1]);
        _books(e, was, other);
        verify(e.retargetStation("https://old.example/live", "https://new.example/live"));
        var key = e._recSchedKey(e.recSchedules[0]);
        // The word already said goes with the entry; the backoff does not.
        compare(_bookKeys(e), [[other], [other], [other], [key, other].sort()]);
        compare(e._recRetryCount[other], 3);
        compare(e._recSchedNotified[key], true);
        e.destroy();
    }

    function test_a_missed_occurrence_takes_only_its_own_lines_out() {
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};   // shared, lives in main
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "once", 0);
        e.addRecSchedule("Later", "https://later.example/live", 8, 0, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 2 * 3600000;       // its window closed an hour ago
        rl[1].nextRun = Date.now() + 3600000;
        e.recSchedules = rl;
        var gone = e._recSchedKey(e.recSchedules[0]);
        var other = e._recSchedKey(e.recSchedules[1]);
        _books(e, gone, other);
        tc.notified = [];
        e._recScheduleTick();
        compare(tc.notified, ["Scheduled recording missed"]);
        compare(e.recSchedules.length, 1);
        compare(_bookKeys(e), [[other], [other], [other], [other]]);
        compare(e._recRetryCount[other], 3);
        e.destroy();
    }

    function test_an_interrupted_capture_forgets_only_its_own_failures() {
        var e = _dueEntry("https://s.example/stream");
        e._recScheduleTick();
        var key = e._recActiveSchedKey, other = "https://other.example/live@1";
        _books(e, key, other);
        verify(_urlAck(e, "__REC_URL_OK__"));
        e.recElapsedSec = 600;          // ten minutes of the hour, then it broke off
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=1 bytes=9600000 secs=600", "", 0));
        compare(e.recSchedules.length, 1, "the rest of the window was given up");
        compare(Object.keys(e._recRetryCount), [other]);
        compare(Object.keys(e._recRetryAfter), [other]);
        compare(e._recRetryCount[other], 3);
        e.destroy();
    }

    function test_a_finished_occurrence_leaves_the_others_lines_data() {
        return [
            { tag: "saved", elapsed: 3600, answer: "__REC_DONE__ rc=0 bytes=99999999" },
            { tag: "no ffmpeg", elapsed: 1, answer: "__NO_FFMPEG__" },
            { tag: "stopped by hand before it began", answer: "" }
        ];
    }

    function test_a_finished_occurrence_leaves_the_others_lines(data) {
        var e = _dueEntry("https://s.example/stream");
        e._recScheduleTick();
        var key = e._recActiveSchedKey, other = "https://other.example/live@1";
        _books(e, key, other);
        if (data.answer === "") {
            e.recStop();                // the address write is still out
        } else {
            verify(_urlAck(e, "__REC_URL_OK__"));
            e.recElapsedSec = data.elapsed;
            verify(e.handleExec(": REC_START;", data.answer, "", 0));
        }
        compare(e.recSchedules.length, 0);
        compare(_bookKeys(e), [[other], [other], [other], [other]]);
        e.destroy();
    }

    function test_a_waiting_notice_is_not_repeated_after_the_move() {
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        e.addRecSchedule("Rock FM", "https://old.example/live", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        compare(tc.notified.length, 1);
        compare(tc.notified[0], "Scheduled recording delayed");
        e.retargetStation("https://old.example/live", "https://new.example/live");
        e._recScheduleTick();
        compare(tc.notified.length, 1);
        e.destroy();
    }

    function test_notetrack_writes_only_for_the_matching_instant_recording() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        _urlAck(e, "__REC_URL_OK__");
        tc.execLog = [];
        // Wrong stream target: nothing written.
        e.noteTrack("https://OTHER.example/x", "Artist", "Song");
        compare(tc.execLog.length, 0);
        // The recording's own stream: one REC_TRACK append.
        e.noteTrack(e._recUrl, "Artist", "Song");
        compare(tc.execLog.length, 1);
        verify(_lastExec().indexOf(": REC_TRACK;") === 0);
        verify(_lastExec().indexOf("Song") !== -1);
        e.destroy();
    }

    function test_the_song_list_goes_on_when_the_station_plays_from_another_address() {
        var home = "https://s.example/listen", better = "https://s.example/320"
        var e = makeEngine({}, { _currentOrigUrl: home })
        e.recStartCurrent()
        _urlAck(e, "__REC_URL_OK__")
        verify(e.recordsStation(better, home), "the station at another address")
        verify(!e.recordsStation(better, "https://other.example/listen"), "another station")
        tc.execLog = []
        e.noteTrack(better, "Meadows", "Willow")
        compare(tc.execLog.length, 1)
        verify(_lastExec().indexOf(": REC_TRACK;") === 0)
        e.destroy()
    }

    // The list road and the second go in another container keep the address
    // the station is known by.
    function test_a_station_recorded_off_its_list_is_known_by_the_list() {
        var list = "https://s.example/live.m3u"
        var e = makeEngine()
        e.app._unwrapPlaylist = function(url, reply) { reply("https://s.example/stream", "") }
        e._recOpen("Radio", list, 3600, false, "")
        _urlAck(e, "__REC_URL_OK__")
        verify(e.recordsStation("https://s.example/320", list))
        e.destroy()
    }

    function test_a_second_go_in_another_container_keeps_the_station() {
        var home = "https://s.example/listen"
        var e = makeEngine()
        e._recStart("Radio", "https://s.example/stream.mp3", 3600, false, home)
        _urlAck(e, "__REC_URL_OK__")
        verify(_refused(e))
        verify(_urlAck(e, "__REC_URL_OK__"))
        verify(e._recPart.endsWith("/audio.mka"), "no second go: " + e._recPart)
        verify(e.recordsStation("https://s.example/320", home))
        e.destroy()
    }

    function test_a_move_takes_the_home_of_the_instant_recording_data() {
        var old = "https://old.example/live", moved = "https://new.example/live"
        var better = "https://old.example/320"
        return [{tag: "the recorded station", scheduled: false, url: old, from: old, home: moved},
                {tag: "recorded off a better mount", scheduled: false, url: better, from: old, home: moved},
                {tag: "the recorded address is not the home", scheduled: false, url: better, from: better, home: old},
                {tag: "another station", scheduled: false, url: old, from: "https://else.example/x", home: old},
                {tag: "a scheduled recording", scheduled: true, url: old, from: old, home: old}]
    }
    function test_a_move_takes_the_home_of_the_instant_recording(row) {
        var e = makeEngine()
        e._recStart("Radio", row.url, 3600, row.scheduled, "https://old.example/live")
        _urlAck(e, "__REC_URL_OK__")
        e.moveHome(row.from, "https://new.example/live")
        compare(e._recAsked.home, row.home)
        e.destroy()
    }

    function test_live_can_repeat_the_last_name_in_the_recording() {
        var e = makeEngine();
        var url = "https://s.example/stream";
        e._recStart("Radio", url, 3600, false);
        tc.execLog = [];
        e.noteTrack(url, "Meadows", "Willow");
        e.noteTrack(url, "Meadows", "Birch");
        e.noteTrack(url, "Meadows", "Birch");
        compare(tc.execLog.length, 2);
        verify(_lastExec().includes("Meadows - Birch"));
        e.noteTrack(url, "Rivers", "Birch");
        e.noteTrack(url, "Meadows", "Birch");
        compare(tc.execLog.length, 4);
        e.recording = false;
        e._recStart("Radio", url, 3600, false);
        tc.execLog = [];
        e.noteTrack(url, "Meadows", "Birch");
        compare(tc.execLog.length, 1, "The next recording starts its own list");
        e.destroy();
    }

    // ── The REC counter and the file on disk. Measured 2026-09-23: the file
    // of a Dance Wave! recording was born 141 s after the click, and the
    // counter read 11:50 over 592.6 s of audio. On the bench, a server that
    // held the recorder's connection for 25 s gave REC 0:24 with no file.

    function _captureRunning(e) {
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        _urlAck(e, "__REC_URL_OK__");
        tc.execLog = [];
    }

    function _probeCmd() {
        for (var i = tc.execLog.length - 1; i >= 0; i--)
            if (tc.execLog[i].indexOf(": REC_PROBE ") === 0) return tc.execLog[i];
        return "";
    }

    function test_the_counter_says_connecting_until_the_file_exists() {
        var e = makeEngine();
        _captureRunning(e);
        compare(e.recCounterText(), "Connecting…");
        wait(1300);
        // The wall clock runs for the verdicts; the counter does not.
        verify(e.recElapsedSec >= 1);
        compare(e.recCapturedSec, 0);
        compare(e.recCounterText(), "Connecting…");
        e._recProbe();
        var probe = _probeCmd();
        verify(probe !== "");
        verify(e.handleExec(probe, "", "", 1));          // not there yet
        verify(!e.recOnDisk);
        e._recProbe();
        verify(e.handleExec(_probeCmd(), "__REC_ON_DISK__\n", "", 0));
        verify(e.recOnDisk);
        compare(e.recCounterText(), "0:00");
        wait(1300);
        verify(e.recCapturedSec >= 1);
        compare(e.recCounterText(), RecLogic.elapsedText(e.recCapturedSec));
        e.destroy();
    }

    // Asked every second or two until the file is there, so the names come round.
    function test_the_file_probe_takes_its_names_from_a_ring() {
        var rings = ({})
        var e = makeEngine({}, {nextSeq: function(ring) {
            return ring ? (rings[ring] = SeqLogic.next(rings[ring] || 0)) : ++tc.seq
        }})
        _captureRunning(e)
        var seen = ({})
        for (var i = 0; i < 200; i++) {
            e._recProbe()
            var probe = _probeCmd()
            seen[probe] = true
            verify(e.handleExec(probe, "", "", 1))
        }
        verify(Object.keys(seen).length <= 64, "the file probe came to " + Object.keys(seen).length + " names")
        e.destroy()
    }

    function test_the_counter_reads_the_clock_and_not_the_ticks() {
        var e = makeEngine();
        _captureRunning(e);
        e._recProbe();
        verify(e.handleExec(_probeCmd(), "__REC_ON_DISK__\n", "", 0));
        // A busy shell delivers one tick for three seconds.
        var from = Date.now();
        while (Date.now() - from < 3000) {}
        wait(1200);
        verify(e.recCapturedSec >= 3, "the counter reads " + e.recCapturedSec);
        verify(e.recElapsedSec >= 3, "the verdicts read " + e.recElapsedSec);
        e.destroy();
    }

    function _onDisk(e) {
        _captureRunning(e);
        e._recProbe();
        verify(e.handleExec(_probeCmd(), "__REC_ON_DISK__\n", "", 0));
        return Date.now();
    }

    function _bothClocks(e, nowMs) {
        e._countElapsed(nowMs);
        e._countCaptured(nowMs);
    }

    function test_the_file_is_not_said_to_hold_what_was_slept_through() {
        var e = makeEngine();
        var t = _onDisk(e);
        _bothClocks(e, t + 10000);
        _bothClocks(e, t + 3610000);        // an hour asleep
        _bothClocks(e, t + 3615000);
        compare(e.recCounterText(), "1:00:15");
        tc.execLog = []; tc.notified = [];
        e.noteTrack(e._recUrl, "Artist", "Song");
        verify(_lastExec().indexOf("[0:15] Artist - Song") !== -1, _lastExec());
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=9999999", "", 0));
        compare(tc.notified[0], "Recording saved ✓ (0:15)");
        e.destroy();
    }

    // The machine is awake from one second of the recording to another.
    function _awake(e, t, fromSec, toSec) {
        for (var sec = fromSec + 30; sec < toSec; sec += 30) _bothClocks(e, t + sec * 1000);
        _bothClocks(e, t + toSec * 1000);
    }

    // Writes one row for a song heard `lag` seconds behind live.
    function _rowFor(e, title, lag) {
        tc.execLog = [];
        e.noteTrack(e._recUrl, "Meadows", title, lag);
        return tc.execLog.length ? _lastExec() : "";
    }

    // A sleep is taken off a row only if the song went on air after it.
    function test_a_song_that_aired_before_a_sleep_keeps_its_place() {
        var e = makeEngine();
        var t = _onDisk(e);
        _awake(e, t, 0, 1500);
        _bothClocks(e, t + 2100000);        // ten minutes asleep
        _awake(e, t, 2100, 2200);
        var row = _rowFor(e, "Birch", 900);     // on air at 21:40
        verify(row.indexOf("[21:40] Meadows - Birch") !== -1, row);
        e.destroy();
    }

    function test_a_sleep_longer_than_the_delay_before_it_loses_no_row() {
        var e = makeEngine();
        var t = _onDisk(e);
        _awake(e, t, 0, 1500);
        _bothClocks(e, t + 3300000);        // half an hour asleep
        _awake(e, t, 3300, 3400);
        var row = _rowFor(e, "Birch", 2100);
        verify(row.indexOf("[21:40] Meadows - Birch") !== -1, row);
        e.destroy();
    }

    function test_a_sleep_before_the_song_aired_is_still_taken_off() {
        var e = makeEngine();
        var t = _onDisk(e);
        _awake(e, t, 0, 100);
        _bothClocks(e, t + 700000);         // ten minutes asleep
        _awake(e, t, 700, 800);
        var row = _rowFor(e, "Birch", 10);
        verify(row.indexOf("[3:10] Meadows - Birch") !== -1, row);
        e.destroy();
    }

    function test_only_the_sleeps_before_a_song_move_its_row() {
        var e = makeEngine();
        var t = _onDisk(e);
        _awake(e, t, 0, 100);
        _bothClocks(e, t + 400000);         // five minutes asleep
        _awake(e, t, 400, 500);
        _bothClocks(e, t + 1100000);        // and ten more later
        _awake(e, t, 1100, 1200);
        var row = _rowFor(e, "Birch", 750);     // on air between the two
        verify(row.indexOf("[2:30] Meadows - Birch") !== -1, row);
        e.destroy();
    }

    // Nothing was caught during a sleep, so a time inside one is the place the
    // file breaks off.
    function test_a_song_timed_inside_a_sleep_is_at_the_break() {
        var e = makeEngine();
        var t = _onDisk(e);
        _awake(e, t, 0, 100);
        _bothClocks(e, t + 700000);
        _awake(e, t, 700, 800);
        var lags = [700, 500, 100, 99];
        var places = ["1:40", "1:40", "1:40", "1:41"];
        for (var i = 0; i < lags.length; i++) {
            var row = _rowFor(e, "Birch " + i, lags[i]);
            verify(row.indexOf("[" + places[i] + "] Meadows - Birch " + i) !== -1, row);
        }
        e.destroy();
    }

    function test_the_next_recording_starts_with_no_sleep_on_it() {
        var e = makeEngine();
        var t = _onDisk(e);
        _awake(e, t, 0, 100);
        _bothClocks(e, t + 700000);
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=9999999", "", 0));
        t = _onDisk(e);
        _awake(e, t, 0, 800);
        var row = _rowFor(e, "Birch", 10);
        verify(row.indexOf("[13:10] Meadows - Birch") !== -1, row);
        e.destroy();
    }

    function test_sleeping_past_the_end_does_not_make_a_capture_whole() {
        var e = makeEngine();
        var t = _onDisk(e);
        _bothClocks(e, t + 7200000);        // the whole hour asleep
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999", "", 0));
        verify(tc.notified[0].indexOf("Recording interrupted") === 0, tc.notified[0]);
        e.destroy();
    }

    function test_sleeping_before_the_file_appeared_is_not_recording_time() {
        var e = makeEngine();
        _captureRunning(e);
        e._countElapsed(Date.now() + 7200000);
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999", "", 0));
        verify(tc.notified[0].indexOf("Recording interrupted") === 0, tc.notified[0]);
        e.destroy();
    }

    function test_a_clock_set_back_leaves_the_counter_where_it_was() {
        var e = makeEngine();
        var t = _onDisk(e);
        _bothClocks(e, t + 5000);
        _bothClocks(e, t - 3600000);
        compare(e.recCapturedSec, 5);
        _bothClocks(e, t - 3600000 + 2000);
        compare(e.recCapturedSec, 7);
        compare(e.recElapsedSec, 7);
        e.destroy();
    }

    function test_the_probe_asks_about_this_recordings_own_file() {
        var e = makeEngine();
        _captureRunning(e);
        e._recProbe();
        var probe = _probeCmd();
        verify(e._recPart.length > 0 && e._recPart !== e._recFilePath);
        verify(probe.indexOf("[ -e " + _q(e._recPart) + " ]") !== -1);
        // One question at a time: a second tick while the first is out asks nothing.
        tc.execLog = [];
        e._recProbe();
        compare(_probeCmd(), "");
        e.destroy();
    }

    function test_an_answer_about_the_previous_recording_is_dropped() {
        var e = makeEngine();
        _captureRunning(e);
        e._recProbe();
        var old = _probeCmd();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999", "", 0));
        _captureRunning(e);
        verify(e.handleExec(old, "__REC_ON_DISK__\n", "", 0));
        verify(!e.recOnDisk);
        compare(e.recCounterText(), "Connecting…");
        e.destroy();
    }

    function test_the_toast_and_the_tracklist_read_the_captured_time() {
        var e = makeEngine();
        _captureRunning(e);
        e._recProbe();
        e.handleExec(_probeCmd(), "__REC_ON_DISK__\n", "", 0);
        e.recElapsedSec = 200;          // pressed 3:20 ago…
        e.recCapturedSec = 65;          // …the file began 1:05 ago
        tc.execLog = [];
        e.noteTrack(e._recUrl, "Artist", "Song");
        verify(_lastExec().indexOf("[1:05] Artist - Song") !== -1);
        tc.notified = [];
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=9999999", "", 0));
        compare(tc.notified[0], "Recording saved ✓ (1:05)");
        verify(!e.recOnDisk);
        e.destroy();
    }

    function _oneMinuteFifteen() {
        var e = makeEngine();
        _captureRunning(e);
        e._recProbe();
        e.handleExec(_probeCmd(), "__REC_ON_DISK__\n", "", 0);
        e.recCapturedSec = 75;
        tc.execLog = [];
        return e;
    }

    // A listener behind live hears a song later than the file got it.
    function test_a_listeners_delay_is_taken_off_the_row() {
        var e = _oneMinuteFifteen();
        e.noteTrack(e._recUrl, "Meadows", "Birch", 10);
        verify(_lastExec().indexOf("[1:05] Meadows - Birch") !== -1, _lastExec());
        e.noteTrack(e._recUrl, "Meadows", "Willow", 75);
        verify(_lastExec().indexOf("[0:00] Meadows - Willow") !== -1, _lastExec());
        e.destroy();
    }

    // The song was on air before the file began. It may still get its row.
    function test_a_song_older_than_the_recording_is_left_for_later() {
        var e = _oneMinuteFifteen();
        e.noteTrack(e._recUrl, "Meadows", "Rowan", 76);
        e.noteTrack(e._recUrl, "Meadows", "Rowan", 90);
        compare(tc.execLog.length, 0);
        e.noteTrack(e._recUrl, "Meadows", "Rowan", 10);
        compare(tc.execLog.length, 1);
        verify(_lastExec().indexOf("[1:05] Meadows - Rowan") !== -1, _lastExec());
        e.destroy();
    }

    function test_a_delay_that_is_no_delay_leaves_the_time_alone_data() {
        return [{tag: "none"}, {tag: "zero", lag: 0}, {tag: "not a number", lag: NaN},
                {tag: "negative", lag: -5}, {tag: "text", lag: "10"},
                {tag: "endless", lag: Infinity}];
    }
    function test_a_delay_that_is_no_delay_leaves_the_time_alone(data) {
        var e = _oneMinuteFifteen();
        if (data.lag === undefined) e.noteTrack(e._recUrl, "Meadows", "Birch");
        else e.noteTrack(e._recUrl, "Meadows", "Birch", data.lag);
        compare(tc.execLog.length, 1);
        verify(_lastExec().indexOf("[1:15] Meadows - Birch") !== -1, _lastExec());
        e.destroy();
    }

    function test_a_stop_before_the_file_leaves_the_next_recording_waiting() {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        compare(e.recCounterText(), "Connecting…");
        e.recStop();                    // called off before the capture ran
        verify(!e.recording);
        _captureRunning(e);
        verify(!e.recOnDisk);
        compare(e.recCapturedSec, 0);
        e.destroy();
    }

    // ── A FLAC recording is joined into one stream once it has ended ─────

    function _finishes() {
        return tc.execLog.filter(function(c) { return c.indexOf(": REC_FINISH;") === 0; });
    }

    function _endedWith(answer, url) {
        var e = makeEngine();
        e._recStart("Radio", url || "https://s.example/live.ogg", 3600, false);
        _urlAck(e, "__REC_URL_OK__");
        var files = { saved: e._recFilePath, staged: e._recPart };
        tc.execLog = [];
        verify(e.handleExec(": REC_START;", answer, "", 0));
        return { engine: e, files: files };
    }

    function test_a_flac_recording_is_finished_after_it_ends() {
        var r = _endedWith("__REC_DONE__ rc=0 bytes=9999999");
        compare(_finishes().length, 1);
        verify(_finishes()[0].indexOf(_q(r.files.saved)) !== -1, _finishes()[0]);
        verify(_finishes()[0].indexOf("flacfinish.py") !== -1);
        // Its answer is the engine's own.
        verify(r.engine.handleExec(_finishes()[0], "", "", 0));
        r.engine.destroy();
    }

    function test_a_kept_file_is_finished_where_it_lies() {
        var r = _endedWith("__REC_KEPT__");
        compare(_finishes().length, 1);
        verify(_finishes()[0].indexOf(_q(r.files.staged)) !== -1, _finishes()[0]);
        r.engine.destroy();
    }

    function test_nothing_is_finished_without_a_file_or_without_flac() {
        ["__REC_EMPTY__ rc=1", "__REC_OFF__", "__REC_NOSPACE__"].forEach(function(answer) {
            var r = _endedWith(answer);
            compare(_finishes().length, 0, answer);
            r.engine.destroy();
        });
        var r = _endedWith("__REC_DONE__ rc=0 bytes=9999999", "https://s.example/live.mp3");
        compare(_finishes().length, 0);
        r.engine.destroy();
    }

    // ── an answer belongs to the recording that asked ────────────────────
    // The address is written by its own short command and the capture
    // waits for that command's answer. The answer said nothing about which
    // recording it was for, so one arriving late was taken by whichever
    // recording was waiting then.

    // The address writes the engine has sent, oldest first, as it sent them.
    function _urlWrites() {
        return tc.execLog.filter(function(c) { return c.indexOf(": REC_URL") === 0 && c.indexOf(": REC_URLCLEAN") !== 0; });
    }
    function _captures() {
        return tc.execLog.filter(function(c) { return c.indexOf(": REC_START;") === 0; });
    }
    // Recording A is asked for and called off, recording B is asked for,
    // and A's answer is still on its way: [A's write, B's write].
    function _twoStartsOneCalledOff(e) {
        e._recStart("Alpha FM", "https://a.example/stream", 3600, false);
        e.recStop();
        e._recStart("Beta FM", "https://b.example/stream", 3600, false);
        var w = _urlWrites();
        compare(w.length, 2, "each recording writes its own address");
        verify(w[0] !== w[1], "the two writes cannot be told apart");
        verify(e.recording && e._recPending !== null, "the second recording is not waiting for its answer");
        return w;
    }

    function test_a_late_yes_for_a_recording_called_off_does_not_start_the_next() {
        // Seen with the real engine: the first recording's late "written"
        // started the second one's capture before its own address was on
        // disk, and when the second write then failed nobody heard of it:
        // the answer found no one waiting and the recording stayed "on".
        var told = [];
        var e = makeEngine({}, { notify: function(t, x, i) { told.push(t + "|" + x); } });
        var w = _twoStartsOneCalledOff(e);
        verify(e.handleExec(w[0], "__REC_URL_OK__", "", 0), "a late answer is still the engine's to take");
        compare(_captures().length, 0, "a capture was started on another recording's answer");
        verify(e._recPending !== null, "the waiting recording lost its place to a late answer");
        // Its own answer is the one that counts, and this time it is a no.
        verify(e.handleExec(w[1], "__REC_URL_FAIL__", "", 0));
        compare(e.recording, false, "a failed write left the recording standing");
        compare(told.join(" / "), "Recording failed|Beta FM");
        compare(_captures().length, 0);
        e.destroy();
    }

    function test_a_late_no_for_a_recording_called_off_is_not_the_next_ones() {
        // The other way round: the first recording's late "could not write"
        // reported the second as failed and took it down.
        var told = [];
        var e = makeEngine({}, { notify: function(t, x, i) { told.push(t + "|" + x); } });
        var w = _twoStartsOneCalledOff(e);
        verify(e.handleExec(w[0], "__REC_URL_FAIL__", "", 0));
        compare(told.join(" / "), "", "a recording was reported failed on another one's answer");
        verify(e.recording, "a late answer stopped the recording that was waiting");
        verify(e._recPending !== null);
        // Its own yes starts it, once.
        verify(e.handleExec(w[1], "__REC_URL_OK__", "", 0));
        compare(_captures().length, 1);
        verify(e.recording);
        compare(told.join(" / "), "");
        // The same answer a second time finds nobody waiting and changes nothing.
        verify(e.handleExec(w[1], "__REC_URL_OK__", "", 0));
        compare(_captures().length, 1, "one answer started the capture twice");
        e.destroy();
    }

    function test_two_recordings_in_a_row_each_take_their_own_answer() {
        var e = makeEngine();
        e._recStart("Alpha FM", "https://a.example/stream", 60, false);
        verify(e.handleExec(_urlWrites()[0], "__REC_URL_OK__", "", 0));
        compare(_captures().length, 1);
        e.recElapsedSec = 60;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999", "", 0));
        verify(!e.recording);
        e._recStart("Beta FM", "https://b.example/stream", 60, false);
        compare(_urlWrites().length, 2);
        verify(e.handleExec(_urlWrites()[1], "__REC_URL_OK__", "", 0));
        compare(_captures().length, 2, "the second recording's own answer was not taken");
        e.destroy();
    }

    function test_two_widgets_recording_the_same_station_get_separate_files() {
        var a = makeEngine({}, {_mprisId:"7"});
        var b = makeEngine({}, {_mprisId:"8"});
        a.recStartCurrent();
        b.recStartCurrent();
        verify(a._recFilePath !== b._recFilePath);
        verify(a._recTracksPath !== b._recTracksPath);
        a.destroy();
        b.destroy();
    }

    function test_an_answer_that_names_no_recording_starts_nothing() {
        var e = makeEngine();
        e._recStart("Alpha FM", "https://a.example/stream", 3600, false);
        var own = _urlWrites()[0];
        var after = own.substring(own.indexOf(";"));        // "; umask 077; printf ..."
        var nobodys = [": REC_URL " + after, ": REC_URL x" + after, ": REC_URL -1" + after,
                       ": REC_URL 99999999999999999999" + after, ": REC_URL 0" + after, ": REC_URL "];
        for (var i = 0; i < nobodys.length; i++) {
            verify(e.handleExec(nobodys[i], "__REC_URL_OK__", "", 0), "case " + i + " was not taken as the engine's");
            compare(_captures().length, 0, "case " + i + " started a capture");
            verify(e._recPending !== null, "case " + i + " took the waiting recording's place");
        }
        // And the real one still works after all of them.
        verify(e.handleExec(own, "__REC_URL_OK__", "", 0));
        compare(_captures().length, 1);
        e.destroy();
    }

    // ── A stop while the capture is still getting ready ───────────────────
    // Measured with the real command and df held back: at Stop there was no
    // pid file, nothing was signalled, and the shell went on to ask for the
    // stream and wrote 159819 bytes. A stop sent the moment the pid file
    // appeared was lost as well: ffmpeg was 0 ms old, still ignored SIGINT
    // (SigIgn 0x6, nothing caught yet) and recorded on.

    // A recording whose capture shell has been sent off, the log kept.
    function _captureSent(e, name) {
        e._recStart(name || "Radio", "https://s.example/stream", 3600, false);
        verify(_urlAck(e, "__REC_URL_OK__"));
        return _captures()[_captures().length - 1];
    }
    // The mark as a stop writes it and as the capture shell asks for it.
    function _markWrite(e) {
        return "printf '%s' '" + e._recToken + "' > '" + e._recStopFile + "'";
    }
    function _markAsk(e) {
        return "[ \"$(cat '" + e._recStopFile + "' 2>/dev/null)\" = '" + e._recToken + "' ]";
    }

    function test_a_stop_leaves_its_mark_before_it_looks_for_a_pid() {
        var e = makeEngine();
        _captureSent(e);
        compare(e._recStopFile, "/run/user/1000/arp-rec-stop-42");
        verify(/^\d+\.\d+$/.test(e._recToken), "no token for this recording: '" + e._recToken + "'");
        e.recStop();
        compare(_stops().length, 1);
        var s = _stops()[0];
        var mark = s.indexOf(_markWrite(e) + "; ");
        var pid = s.indexOf("p=$(cat '/run/user/1000/arp-rec-42.pid'");
        verify(mark !== -1, "the stop left no mark: " + s);
        verify(pid !== -1 && mark < pid, "the pid is read before the mark is down");
        e.destroy();
    }

    function test_the_capture_reads_the_mark_before_the_stream_and_after_the_pid() {
        var e = makeEngine();
        var c = _captureSent(e);
        verify(c.indexOf("off() { " + _markAsk(e) + "; }; ") !== -1, "the capture cannot read its mark: " + c);
        var first = c.indexOf("if off; then cln; echo __REC_OFF__; exit 0; fi; ");
        var stream = c.indexOf(" timeout --foreground --signal=TERM");
        var pid = c.indexOf("echo $pid > '/run/user/1000/arp-rec-42.pid'; ");
        var second = c.indexOf("off && kill -TERM $pid 2>/dev/null; ");
        var waits = c.indexOf("wait $pid; ");
        verify(first !== -1, "nothing asks for the mark before the stream");
        verify(second !== -1, "nothing asks for the mark once the pid is down");
        // After the slow steps, so a stop during any of them is seen, and
        // before a single byte is asked for.
        verify(c.indexOf("df -Pk") < first && first < stream);
        // The pid first: a stop that finds no mark reader left finds the pid.
        verify(stream < pid && pid < second && second < waits);
        e.destroy();
    }

    function test_a_mark_is_one_recordings_own() {
        // Stop pressed as the capture ends by itself: the mark lands after
        // its shell has left, and the next recording must not die of it.
        var e = makeEngine();
        _captureSent(e, "Alpha FM");
        var alpha = e._recToken;
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=9999999", "", 0));
        var c = _captureSent(e, "Beta FM");
        verify(e._recToken !== alpha, "two recordings share one token");
        verify(c.indexOf(_markAsk(e)) !== -1);
        verify(c.indexOf("'" + alpha + "'") === -1, "the next capture answers to the last one's mark");
        e.recStop();
        verify(_stops()[1].indexOf(_markWrite(e) + "; ") !== -1);
        verify(_stops()[1].indexOf("'" + alpha + "'") === -1);
        e.destroy();
    }

    function test_a_second_press_writes_the_same_mark_again() {
        var e = makeEngine();
        _captureSent(e);
        e.recStop();
        e.recStop();
        compare(_stops().length, 2);
        verify(_stops()[0].indexOf(_markWrite(e) + "; ") !== -1);
        compare(_stops()[0], _stops()[1]);
        e.destroy();
    }

    function test_a_stop_before_the_capture_was_sent_needs_no_mark() {
        // The address is still being written: the capture command is simply
        // never sent, and there is no shell to tell.
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        var own = _urlWrites()[0];
        e.recStop();
        compare(_stops().length, 0);
        verify(!e.recording);
        verify(e.handleExec(own, "__REC_URL_OK__", "", 0));
        compare(_captures().length, 0);
        // With nothing recording there is nothing to mark either.
        e.recStop();
        compare(_stops().length, 0);
        e.destroy();
    }

    function test_a_stop_sends_the_signal_the_process_can_hear() {
        // A process still ignoring SIGINT has not got to ffmpeg's own
        // handlers yet. SIGTERM ends it there, and once the handlers are in
        // ffmpeg closes the file on either.
        var e = makeEngine();
        _captureSent(e);
        e.recStop();
        verify(_stops()[0].indexOf("if grep -q '^SigIgn:.*[2367abef]$' \"/proc/$p/status\" 2>/dev/null;"
                                   + " then kill -TERM \"$p\"; else kill -INT \"$p\"; fi") !== -1, _stops()[0]);
        // Still only for a process that is this recorder's own.
        verify(_stops()[0].indexOf('"/proc/$p/fd/3" -ef ' + _q(e._recUrlFile) + " ] && {") !== -1);
        e.destroy();
    }

    function test_every_way_out_takes_the_mark_along() {
        var e = makeEngine();
        var c = _captureSent(e);
        var both = "rm -f '" + e._recUrlFile + "' '/run/user/1000/arp-rec-stop-42'";
        verify(c.indexOf("cln() { " + both + "; }; ") !== -1, c);
        var waited = c.indexOf("wait $pid; rc=$?; ");
        var cleaned = c.indexOf("rm -f '/run/user/1000/arp-rec-42.pid' '/run/user/1000/arp-rec-42.pid.reader'; cln; ");
        verify(waited !== -1 && waited < cleaned);
        // And the one a crashed panel left goes at the next start.
        tc.execLog = [];
        e.start();
        verify(_lastExec().indexOf("rm -f '/run/user/1000/arp-rec-42.pid' '/run/user/1000/arp-rec-stop-42';") !== -1,
               _lastExec());
        e.destroy();
    }

    function test_a_quote_in_the_run_dir_stays_inside_the_marks_path() {
        var e = makeEngine({}, { _mprisRunDir: "/run/o'neil" });
        var c = _captureSent(e);
        var path = "'/run/o'\\''neil/arp-rec-stop-42'";
        verify(c.indexOf("off() { [ \"$(cat " + path + " 2>/dev/null)\" = '" + e._recToken + "' ]; }; ") !== -1, c);
        e.recStop();
        verify(_stops()[0].indexOf("printf '%s' '" + e._recToken + "' > " + path + "; ") !== -1, _stops()[0]);
        e.destroy();
    }

    function test_a_capture_called_off_says_nothing_data() {
        return [
            // The shell met the mark before it asked for the stream.
            { tag: "before it began", answer: "__REC_OFF__" },
            // It met the mark, or the signal, with ffmpeg a few ms old.
            { tag: "ffmpeg ended at once", answer: "__REC_EMPTY__ rc=143" },
            // Stopped while still connecting: ffmpeg leaves without a file.
            { tag: "no file yet", answer: "__REC_EMPTY__ rc=255" }
        ];
    }

    function test_a_capture_called_off_says_nothing(data) {
        // The listener asked for the stop and there is nothing on disk: that
        // is what was asked for. It used to read "Recording failed".
        var e = makeEngine();
        _captureSent(e);
        e.recStop();
        tc.notified = [];
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified, []);
        verify(!e.recording);
        verify(!e._recStopRequested);
        e.destroy();
    }

    function test_a_scheduled_capture_called_off_spends_its_entry() {
        var e = _capturingOnTheOldAddress("once");
        e.recStop();
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_OFF__", "", 0));
        compare(tc.notified, []);
        compare(e.recSchedules.length, 0);
        e.destroy();
    }

    function test_nothing_on_disk_that_nobody_asked_for_is_still_a_failure_data() {
        return [
            { tag: "the stream gave nothing", answer: "__REC_EMPTY__ rc=1" },
            // A capture that says it was called off when no stop was sent.
            { tag: "called off unasked", answer: "__REC_OFF__" },
            { tag: "no answer at all", answer: "" }
        ];
    }

    function test_nothing_on_disk_that_nobody_asked_for_is_still_a_failure(data) {
        var e = makeEngine();
        _captureSent(e);
        tc.notified = [];
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified, ["Recording failed"]);
        compare(tc.noticeFile, "");
        e.destroy();
    }

    function test_a_capture_stopped_past_its_window_with_nothing_on_disk_is_said() {
        // The tick's own stop is not the listener's. A programme that left
        // nothing behind has to be heard of.
        var e = _scheduledCaptureRunning(150 * 60000);
        e._recScheduleTick();
        compare(_stops().length, 1);
        verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=143", "", 0));
        compare(tc.notified, ["Recording failed"]);
        compare(e.recSchedules.length, 0);
        e.destroy();
    }

    function test_a_missing_tool_is_named_even_when_the_stop_came_first() {
        var e = makeEngine();
        _captureSent(e);
        e.recStop();
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__NO_FFMPEG__", "", 0));
        compare(tc.notified, ["ffmpeg is not installed"]);
        e.destroy();
    }

    // ── Each recording's own address file ─────────────────────────────────
    // The address went into one file per widget. A command already handed
    // to the shell runs when the shell gets to it: measured with the real
    // commands in a chosen order, the write of a recording called off, run
    // after the next recording's write, put its own address there and the
    // next capture recorded the station the listener had left, under the
    // new station's name; its cleanup, run late, deleted the file and the
    // capture ended empty. The answer's number guards the answer, not what
    // the command does on disk.

    // "'<file>'" as it stands in a command.
    function _q(path) { return "'" + path.replace(/'/g, "'\\''") + "'"; }
    function _cleanups() {
        return tc.execLog.filter(function(c) { return c.indexOf(": REC_URLCLEAN;") === 0; });
    }
    // The start time a token carries after its number.
    function _startedMs(token) { return parseInt(token.substring(token.indexOf(".") + 1), 10); }

    function test_each_recording_has_an_address_file_of_its_own() {
        var e = makeEngine();
        e._recStart("Alpha FM", "https://a.example/stream", 3600, false);
        var alpha = e._recUrlFile;
        compare(alpha, "/run/user/1000/arp-rec-url-42-" + e._recToken);
        verify(_urlWrites()[0].indexOf(" > " + _q(alpha) + " && echo __REC_URL_OK__") !== -1, _urlWrites()[0]);
        // Called off before its write has answered: it takes its own file.
        e.recStop();
        compare(_cleanups().length, 1);
        verify(_cleanups()[0].indexOf(": REC_URLCLEAN; rm -f " + _q(alpha) + " "
                                    + _q(e._recTrackPart) + "; true # ") === 0, _cleanups()[0]);
        e._recStart("Beta FM", "https://b.example/stream", 3600, false);
        var beta = e._recUrlFile;
        compare(beta, "/run/user/1000/arp-rec-url-42-" + e._recToken);
        verify(beta !== alpha, "two recordings share one address file");
        var w = _urlWrites()[1];
        verify(w.indexOf(" > " + _q(beta) + " && echo __REC_URL_OK__") !== -1, w);
        verify(w.indexOf(_q(alpha)) === -1, "the next write names the last recording's file");
        verify(e.handleExec(w, "__REC_URL_OK__", "", 0));
        var c = _captures()[0];
        verify(c.indexOf(" curl -sS -L --http0.9 -K " + _q(beta) + " ") !== -1, c);
        verify(c.indexOf("cln() { rm -f " + _q(beta) + " '/run/user/1000/arp-rec-stop-42'; }; ") !== -1);
        verify(c.indexOf(alpha) === -1, "the capture touches the last recording's file");
        e.destroy();
    }

    function test_the_address_file_has_a_name_before_the_first_recording() {
        // What the widget removes when it goes is never an empty path, and
        // it is the name older versions wrote under.
        var e = makeEngine();
        compare(e._recUrlFile, "/run/user/1000/arp-rec-url-42");
        compare(e._recUrlBase, "/run/user/1000/arp-rec-url-42");
        e.destroy();
    }

    function test_the_same_number_after_a_restart_is_another_file() {
        // The counter starts over with the panel. Recording 1 of this
        // session must not be recording 1 of the last one.
        var first = makeEngine();
        first._recStart("Radio", "https://s.example/stream", 3600, false);
        var was = first._recUrlFile;
        var wasGen = first._recGen;
        first.destroy();
        wait(3);
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        compare(e._recGen, wasGen);
        verify(e._recUrlFile !== was, "the same file for the same number: " + was);
        verify(_startedMs(e._recToken) > _startedMs(was.substring(was.lastIndexOf("-") + 1)));
        e.destroy();
    }

    function test_a_clock_set_back_does_not_make_the_next_recording_the_older_one() {
        // Being older is read from the names. Had the clock been set back
        // an hour between two recordings, the later one's name would carry
        // the earlier time, and the first one's write, run late, would take
        // the file of the recording that followed it.
        var e = makeEngine();
        e._recStart("Alpha FM", "https://a.example/stream", 3600, false);
        var first = _startedMs(e._recToken);
        compare(e._recLastMs, first);
        e.recStop();
        e._recLastMs = first + 3600000;       // the clock stood there then
        e._recStart("Beta FM", "https://b.example/stream", 3600, false);
        compare(_startedMs(e._recToken), first + 3600001);
        verify(_urlWrites()[1].indexOf(RecLogic.olderFilesLine("'/run/user/1000/arp-rec-url-42-'", first + 3600001, e._recBornMs)) !== -1);
        // And none is older than the session it belongs to.
        var late = makeEngine();
        late._recBornMs = Date.now() + 3600000;
        late._recStart("Radio", "https://s.example/stream", 3600, false);
        compare(_startedMs(late._recToken), late._recBornMs);
        e.destroy(); late.destroy();
    }

    function test_a_write_takes_older_recordings_files_and_no_newer_one() {
        // A file can be left when a write lands after its own cleanup, or
        // when a capture shell is killed outright. The next recording's
        // write takes older files from this session. Age is read
        // from the name, so the same line run late takes nothing newer.
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        var w = _urlWrites()[0];
        var takes = RecLogic.olderFilesLine("'/run/user/1000/arp-rec-url-42-'", _startedMs(e._recToken), e._recBornMs);
        verify(takes !== "");
        var at = w.indexOf("; umask 077; " + takes + "printf '%s' ");
        verify(at !== -1, w);
        e.destroy();
    }

    function test_the_start_of_the_panel_takes_what_older_sessions_left() {
        var before = Date.now();
        var e = makeEngine();
        verify(e._recBornMs >= before && e._recBornMs <= Date.now());
        e.start();
        var takes = RecLogic.olderFilesLine("'/run/user/1000/arp-rec-url-42-'", e._recBornMs, 0,
                                            "/home/x/Music/OnAir/.onair-42-");
        verify(takes !== "");
        // The pid and the mark go first: what follows may wait for a writer
        // to end, and a recording started meanwhile has files of its own.
        var clean = _lastExec();
        var gone = clean.indexOf("; rm -f '/run/user/1000/arp-rec-42.pid' '/run/user/1000/arp-rec-stop-42'; if ");
        verify(gone !== -1 && gone < clean.indexOf("sleep 0.1"), clean);
        verify(e.handleExec(clean, "", "", 0));
        // What was left unfinished is saved next, while its track list is
        // still there.
        var recovery = RecLogic.recoverLine("/home/x/Music/OnAir", "/run/user/1000/arp-rec-url-42", "42", e._recBornMs,
                                            e._recFinisher);
        verify(recovery !== "");
        verify(clean.indexOf(recovery) === -1);
        var saved = _lastExec().indexOf(recovery);
        // Files of several old recordings, and the one name older versions used.
        var swept = _lastExec().indexOf(takes + "rm -f '/run/user/1000/arp-rec-url-42'; true");
        verify(saved !== -1 && swept > saved, _lastExec());
        // Nothing this session writes is older than the session.
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        verify(_startedMs(e._recToken) >= e._recBornMs);
        e.destroy();
    }

    function test_a_due_programme_resumes_while_recovery_is_still_out() {
        var e = makeEngine({}, { _schedApplyTzChange: function(now) {} });
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 60000;
        e.recSchedules = rl;
        e.start();
        compare(tc.execLog.length, 1);
        verify(_lastExec().indexOf(": REC_CLEAN;") === 0);
        verify(e.handleExec(_lastExec(), "", "", 0));
        var recovery = _lastExec();
        verify(recovery.indexOf(": REC_RECOVER;") === 0);
        tryVerify(function() { return _urlWrites().length === 1; }, 1000);
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(_captures().length, 1);
        verify(e._recScheduled && e._recDurationSec <= 3540 && e._recDurationSec > 3535);
        verify(e.handleExec(recovery, "", "", 0));
        verify(e.recording);
        e.destroy();
    }

    function test_the_tick_calling_off_one_capture_and_starting_the_next_keeps_their_files_apart() {
        // The one place the cleanup of one recording and the write of the
        // next are handed over in the same breath: a capture that never got
        // started before its window closed, and another entry due now.
        var e = _scheduledCaptureRunning(150 * 60000, true);
        var stale = e._recUrlFile;
        var oldTracks = e._recTrackPart;
        e.addRecSchedule("Other", "https://o.example/live", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[1].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        compare(_cleanups().length, 1);
        compare(_urlWrites().length, 1);
        verify(_cleanups()[0].indexOf("rm -f " + _q(stale) + " " + _q(oldTracks) + "; true") !== -1, _cleanups()[0]);
        verify(_cleanups()[0].indexOf(e._recTrackPart) === -1);
        verify(e._recUrlFile !== stale, "the next capture was given the same file");
        verify(_urlWrites()[0].indexOf(" > " + _q(e._recUrlFile) + " && ") !== -1);
        verify(_cleanups()[0].indexOf(e._recUrlFile) === -1, "the cleanup names the next capture's file");
        verify(e.recording);
        e.destroy();
    }

    function test_a_due_entry_writes_no_address_while_the_recorder_is_taken() {
        // A scheduled capture and one started by hand never hold a file
        // each: the second is not started at all.
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        var held = e._recUrlFile;
        e.addRecSchedule("Rock FM", "https://r.example/live", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        compare(_urlWrites().length, 1);
        compare(e._recUrlFile, held);
        e.destroy();
    }

    function test_a_capture_stopped_by_the_tick_past_its_window_keeps_its_own_file() {
        var e = _scheduledCaptureRunning(150 * 60000);
        var own = e._recUrlFile;
        e._recScheduleTick();
        compare(_stops().length, 1);
        // The stop is about the pid and the mark. The address file is the
        // capture shell's to remove, and nothing else is told to.
        compare(_cleanups().length, 0);
        compare(e._recUrlFile, own);
        e.destroy();
    }

    function test_a_refused_address_takes_only_its_own_file_name() {
        // Refused before anything was written. The cleanup is for the file
        // this recording would have had and for no other.
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/\nstream", 3600, false);
        verify(!e.recording);
        compare(_urlWrites().length, 0);
        compare(_cleanups().length, 1);
        verify(_cleanups()[0].indexOf(": REC_URLCLEAN; rm -f " + _q(e._recUrlFile) + " "
                                    + _q(e._recTrackPart) + "; true # ") === 0, _cleanups()[0]);
        e.destroy();
    }

    function test_a_quote_and_a_space_in_the_run_dir_stay_inside_every_address_path() {
        var e = makeEngine({}, { _mprisRunDir: "/run/o'neil x" });
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        var file = "'/run/o'\\''neil x/arp-rec-url-42-" + e._recToken + "'";
        var w = _urlWrites()[0];
        verify(w.indexOf("for f in '/run/o'\\''neil x/arp-rec-url-42-'*; do ") !== -1, w);
        verify(w.indexOf(" > " + file + " && echo __REC_URL_OK__") !== -1, w);
        verify(e.handleExec(w, "__REC_URL_OK__", "", 0));
        verify(_captures()[0].indexOf(" -K " + file + " ") !== -1);
        verify(_captures()[0].indexOf("cln() { rm -f " + file + " ") !== -1);
        tc.execLog = [];
        e.start();
        verify(e.handleExec(_lastExec(), "", "", 0));
        verify(_lastExec().indexOf("for f in '/run/o'\\''neil x/arp-rec-url-42-'*; do ") !== -1, _lastExec());
        verify(_lastExec().indexOf("rm -f '/run/o'\\''neil x/arp-rec-url-42'; ") !== -1);
        e.destroy();
    }

    function test_a_very_large_recording_number_is_still_one_plain_name() {
        var e = makeEngine();
        e._recGen = 2147483646;
        e._recStart("Radio", "https://s.example/stream", 3600, false);
        verify(/^\/run\/user\/1000\/arp-rec-url-42-2147483647\.\d+$/.test(e._recUrlFile), e._recUrlFile);
        e.destroy();
    }

    function test_commands_that_are_not_ours_are_declined() {
        var e = makeEngine();
        compare(e.handleExec(": PW_PROBE;", "x", "", 0), false);
        e.destroy();
    }

    // ── The schedule tick and the DST retime — the two paths the first
    // eleven tests never walked, where the facade rewrite hid a bare
    // _schedApplyTzChange (ReferenceError, scheduled recording 100% dead)
    // and a dropped applyTzRetime call (schedules an hour off after DST).

    function test_the_schedule_tick_runs_and_launches_a_due_recording() {
        var e = makeEngine();
        var tzCalls = 0;
        e.app._schedApplyTzChange = function(now) { tzCalls++; };  // shared, in main
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "once", 0);
        // Force the single entry due now.
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();                 // must not throw on app._schedApplyTzChange
        compare(tzCalls, 1);
        // A due entry started staging its capture.
        verify(tc.execLog.length >= 1);
        verify(tc.execLog[0].indexOf(": REC_URL ") === 0);
        verify(e.recording);
        e.destroy();
    }

    function test_a_scheduled_capture_that_wrote_nothing_keeps_its_backoff() {
        // A host that answers, holds the socket past five seconds and closes
        // clean with an empty file is not "interrupted mid-window" — but the
        // resume road used to read it that way, erase its own retry counter
        // and relaunch on the next tick, a toast and a process each time for
        // the whole window. An empty capture earns the backoff like any other
        // failure that never produced audio.
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};   // shared, lives in main
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        var key = e._recActiveSchedKey;
        verify(key !== "");
        _urlAck(e, "__REC_URL_OK__");
        e.recElapsedSec = 60;                      // ran the whole window...
        tc.notified = [];
        // ...and produced 100 bytes, which is nothing for sixty seconds.
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=100", "", 0));
        compare(e._recRetryCount[key], 1);
        verify(e._recRetryAfter[key] > Date.now());
        e.destroy();
    }

    // ── A capture the machine slept through ───────────────────────────────

    // A scheduled hour-long capture that is running, with the wall clock
    // moved to pastEndMs after the end of its window. The clock cannot be
    // moved from here, so the window is: the entry and the active key go
    // back together, which is what a night's sleep leaves behind.
    function _scheduledCaptureRunning(pastEndMs, staged) {
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};   // shared, lives in main
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        // The address write the engine sent, kept for a test that answers it
        // late: an answer names its recording, and a bare one is nobody's.
        tc.stagedWrite = _urlWrites().pop();
        if (!staged) _urlAck(e, "__REC_URL_OK__");
        rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 60 * 60000 - pastEndMs;
        e.recSchedules = rl;
        e._recActiveSchedKey = e._recSchedKey(rl[0]);
        tc.execLog = []; tc.notified = [];
        return e;
    }

    function _stops() {
        return tc.execLog.filter(function(c) { return c.indexOf(": REC_STOP;") === 0; });
    }

    function test_a_capture_past_its_window_is_stopped_by_the_tick() {
        // The window ended 150 minutes ago and the capture is still going.
        // The tick used to pass it by: no command, no word.
        var e = _scheduledCaptureRunning(150 * 60000);
        e._recScheduleTick();
        compare(_stops().length, 1);
        verify(_stops()[0].indexOf("kill -INT") !== -1);
        // It is still the completion's to settle: nothing is called missed
        // and the entry stays until the capture has answered.
        compare(tc.notified.length, 0);
        compare(e.recSchedules.length, 1);
        verify(e.recording);
        e.destroy();
    }

    function test_a_capture_stopped_past_its_window_is_not_called_saved_data() {
        return [
            { tag: "ended by the stop", answer: "__REC_DONE__ rc=255 bytes=99999999" },
            // ffmpeg reaching its own end in the same second changes nothing.
            { tag: "ended on its own", answer: "__REC_DONE__ rc=0 bytes=99999999" }
        ];
    }

    function test_a_capture_stopped_past_its_window_is_not_called_saved(data) {
        var e = _scheduledCaptureRunning(150 * 60000);
        e.recElapsedSec = 3600;         // the tick counter says a full hour
        e.recCapturedSec = 3590;
        e._recScheduleTick();
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified.length, 1);
        compare(tc.notified[0], "Recording interrupted (59:50 captured)");
        // The occurrence is over. A "once" entry leaves, and the next tick
        // has nothing left to call missed.
        compare(e.recSchedules.length, 0);
        verify(!e.recording);
        e._recScheduleTick();
        compare(tc.notified.length, 1);
        e.destroy();
    }

    function test_the_overrun_stop_is_sent_once() {
        var e = _scheduledCaptureRunning(150 * 60000);
        e._recScheduleTick();
        e._recScheduleTick();           // the capture has not answered yet
        compare(_stops().length, 1);
        e.destroy();
    }

    function _lookTimer(e) {
        return Array.prototype.filter.call(e.resources, function(o) { return o.interval === 30000 && o.repeat === true; })[0];
    }

    function test_a_capture_whose_entry_is_deleted_still_ends_at_its_time() {
        // The over-run stop read the entry. With the last one deleted under
        // the capture, nothing looked at the clock again, and a stalled
        // stream was recorded for as long as the line held.
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        e._recScheduleTick();
        _urlAck(e, "__REC_URL_OK__");
        e.removeRecSchedule(0);
        compare(e.recSchedules.length, 0);
        verify(_lookTimer(e).running, "nothing looks at the clock");
        tc.execLog = []; tc.notified = [];
        e._recScheduleTick(Date.now() + 64 * 60000);
        compare(_stops().length, 0);
        e._recScheduleTick(Date.now() + 66 * 60000);
        e._recScheduleTick(Date.now() + 66 * 60000);
        compare(_stops().length, 1);
        compare(tc.notified.length, 0);
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=99999999", "", 0));
        verify(tc.notified[0].indexOf("Recording interrupted") === 0, tc.notified[0]);
        verify(!_lookTimer(e).running, "the clock is still being looked at with nothing to watch");
        e.destroy();
    }

    // While a station's list is read there is no capture, and the end on file
    // is the last recording's. Taken for this one's, it called the recording
    // off and left the next healthy one reported as interrupted.
    function test_an_entry_deleted_while_its_list_is_read_is_not_an_overrun() {
        var held = [];
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};
        e.app._unwrapPlaylist = function(url, cb) { held.push(cb) };
        e._recStart("Earlier", "https://s.example/stream", 60, false);
        _urlAck(e, "__REC_URL_OK__");
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999 secs=60", "", 0));
        var later = Date.now() + 66 * 60000;
        e.addRecSchedule("List", "https://s.example/list.pls", 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = later - 1000;
        e.recSchedules = rl;
        e._recScheduleTick(later);
        verify(e._recOpening);
        e.removeRecSchedule(0);
        e._recScheduleTick(later + 30000);
        verify(e.recording, "called off by the end of the recording before it");
        held[0]("https://s.example/stream");
        _urlAck(e, "__REC_URL_OK__");
        tc.notified = [];
        e.recElapsedSec = 600;
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999 secs=600", "", 0));
        verify(tc.notified[0].indexOf("Recording saved") === 0, tc.notified[0]);
        e.destroy();
    }

    function test_a_capture_past_its_window_with_its_entry_gone_but_others_left_is_stopped() {
        var e = _scheduledCaptureRunning(150 * 60000);
        e.addRecSchedule("Later", "https://s.example/later", 23, 0, 30, "daily", 0);
        e.removeRecSchedule(0);
        compare(e.recSchedules.length, 1);
        e._recScheduleTick(Date.now() + 66 * 60000);
        compare(_stops().length, 1);
        compare(e.recSchedules.length, 1);
        e.destroy();
    }

    function test_an_instant_recording_has_no_end_of_its_own_to_keep() {
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};
        e._recStart("Radio", "https://s.example/stream", 60, false);
        _urlAck(e, "__REC_URL_OK__");
        tc.execLog = [];
        e._recScheduleTick(Date.now() + 66 * 60000);
        compare(_stops().length, 0);
        verify(!_lookTimer(e).running);
        e.destroy();
    }

    function test_a_capture_seconds_past_its_window_is_left_to_finish() {
        // ffmpeg's own exit lands a few seconds after the end. Stopping it
        // there would turn every good recording into an interrupted one.
        var e = _scheduledCaptureRunning(20000);
        e._recScheduleTick();
        compare(_stops().length, 0);
        compare(tc.notified.length, 0);
        e.recElapsedSec = 3600;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999", "", 0));
        verify(tc.notified[0].indexOf("Recording saved") === 0);
        e.destroy();
    }

    function test_a_capture_that_connected_late_is_left_to_run_its_length() {
        // 141 s to connect was measured on a slow station. Such a capture is
        // whole, it only ends that much after the window, and it is saved.
        var e = _scheduledCaptureRunning(141000);
        e._recScheduleTick();
        compare(_stops().length, 0);
        compare(tc.notified.length, 0);
        e.recElapsedSec = 3600;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999", "", 0));
        verify(tc.notified[0].indexOf("Recording saved") === 0);
        e.destroy();
    }

    function test_a_stop_the_listener_asked_for_keeps_its_verdict() {
        // Stopped by hand, and the window happens to be over as well: the
        // tick has nothing to add, and a hand stop is a saved file.
        var e = _scheduledCaptureRunning(150 * 60000);
        e.recStop();
        e._recScheduleTick();
        compare(_stops().length, 1);
        e.recElapsedSec = 1200;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=99999999", "", 0));
        verify(tc.notified[0].indexOf("Recording saved") === 0);
        e.destroy();
    }

    function test_a_capture_that_never_started_before_its_window_closed_is_missed() {
        // Asleep between the address being written and the capture starting.
        // There is no process to signal and no file; the honest word is
        // "missed", once, and a late acknowledgement starts nothing.
        var e = _scheduledCaptureRunning(150 * 60000, true);
        verify(e._recPending !== null);
        e._recScheduleTick();
        compare(_stops().length, 0);
        compare(tc.notified, ["Scheduled recording missed"]);
        compare(e.recSchedules.length, 0);
        verify(!e.recording);
        tc.execLog = [];
        verify(e.handleExec(tc.stagedWrite, "__REC_URL_OK__", "", 0));
        compare(tc.execLog.length, 0);
        e.destroy();
    }

    function test_the_next_capture_after_an_overrun_is_judged_on_its_own() {
        var e = _scheduledCaptureRunning(150 * 60000);
        e._recScheduleTick();
        e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=99999999", "", 0);
        e._recStart("Radio", "https://s.example/stream", 60, false);
        e.recElapsedSec = 60;
        _urlAck(e, "__REC_URL_OK__");
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9999999", "", 0));
        verify(tc.notified[0].indexOf("Recording saved") === 0);
        e.destroy();
    }

    // ── The time ran out and the audio is not there ───────────────────────
    // The verdict asked the wall clock, the exit code and a floor of 10 KB
    // a minute. Reported: asked 300 s, 302 s gone, the file 7 s old, rc=0,
    // 112000 bytes, and the notice read "Recording saved ✓ (0:07)".
    // Measured on the bench: a station that sent ten seconds and then held
    // the socket silent kept a one-minute capture going for its whole
    // six-minute cap, and the shell answered rc=0 with ten seconds on disk.

    // A capture asked to run wantedSec that has just ended on its own.
    // clockSec is how long ago its file was seen to appear, null for never.
    function _ranOut(wantedSec, elapsedSec, clockSec) {
        var e = makeEngine();
        e._recStart("Radio", "https://s.example/stream", wantedSec, false);
        _urlAck(e, "__REC_URL_OK__");
        e.recElapsedSec = elapsedSec;
        if (clockSec !== null) {
            e._recProbe();
            verify(e.handleExec(_probeCmd(), "__REC_ON_DISK__\n", "", 0));
            e.recCapturedSec = clockSec;
        }
        tc.notified = [];
        return e;
    }

    function test_a_capture_far_short_of_its_length_is_not_called_saved_data() {
        return [
            { tag: "connected late, ended at once", wanted: 300, elapsed: 302, clock: 7,
              answer: "__REC_DONE__ rc=0 bytes=112000", said: "Recording interrupted (0:07 captured)" },
            { tag: "the same, the file asked", wanted: 300, elapsed: 302, clock: 7,
              answer: "__REC_DONE__ rc=0 bytes=112000 secs=7", said: "Recording interrupted (0:07 captured)" },
            // The clock counted the silence; the notice names the audio.
            { tag: "stalled after ten seconds", wanted: 300, elapsed: 600, clock: 598,
              answer: "__REC_DONE__ rc=0 bytes=160172 secs=10", said: "Recording interrupted (0:10 captured)" },
            { tag: "over before the file was seen", wanted: 300, elapsed: 300, clock: null,
              answer: "__REC_DONE__ rc=0 bytes=160172 secs=1", said: "Recording interrupted (0:01 captured)" },
            { tag: "one second under the file's slack", wanted: 300, elapsed: 300, clock: 296,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=269", said: "Recording interrupted (4:29 captured)" },
            { tag: "one second under the clock's slack", wanted: 300, elapsed: 300, clock: 239,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=N/A", said: "Recording interrupted (3:59 captured)" }
        ];
    }

    function test_a_capture_far_short_of_its_length_is_not_called_saved(data) {
        var e = _ranOut(data.wanted, data.elapsed, data.clock);
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified, [data.said]);
        e.destroy();
    }

    function test_a_whole_capture_is_saved_under_its_own_length_data() {
        return [
            { tag: "the file asked", wanted: 300, elapsed: 303, clock: 296,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=300", said: "Recording saved ✓ (5:00)" },
            // 141 s to connect was measured. The capture runs its length
            // and is whole, however long the wall clock took over it.
            { tag: "connected late", wanted: 600, elapsed: 741, clock: 590,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=600", said: "Recording saved ✓ (10:00)" },
            { tag: "at the file's slack", wanted: 300, elapsed: 300, clock: 296,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=270", said: "Recording saved ✓ (4:30)" },
            // No ffprobe, and a container that cannot say: the clock.
            { tag: "no ffprobe", wanted: 300, elapsed: 303, clock: 296,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=", said: "Recording saved ✓ (4:56)" },
            { tag: "length unknown", wanted: 300, elapsed: 303, clock: 240,
              answer: "__REC_DONE__ rc=0 bytes=9999999 secs=N/A", said: "Recording saved ✓ (4:00)" },
            // Neither witness: judged as it always was.
            { tag: "never seen, never asked", wanted: 300, elapsed: 300, clock: null,
              answer: "__REC_DONE__ rc=0 bytes=9999999", said: "Recording saved ✓ (0:00)" }
        ];
    }

    function test_a_whole_capture_is_saved_under_its_own_length(data) {
        var e = _ranOut(data.wanted, data.elapsed, data.clock);
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified, [data.said]);
        e.destroy();
    }

    function test_a_stop_by_hand_is_saved_however_short() {
        // Asked for up to two hours, stopped after a minute: that is the
        // listener's own length, and the notice names what the file holds.
        var e = _ranOut(7200, 70, 65);
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=255 bytes=1072000 secs=67", "", 0));
        compare(tc.notified, ["Recording saved ✓ (1:07)"]);
        e.destroy();
    }

    function test_a_broken_file_keeps_its_own_words() {
        // Too few bytes for its minutes is said as before, and a length the
        // file could not give does not make it whole.
        var told = [];
        var e = makeEngine({}, { notify: function(t, x, i) { told.push(t + "|" + x.replace(/^REC .*\.mp3/, "FILE")); } });
        e._recStart("Radio", "https://s.example/stream.mp3", 300, false);
        _urlAck(e, "__REC_URL_OK__");
        e.recElapsedSec = 300;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=5000 secs=", "", 0));
        compare(told, ["Recording interrupted (0:00 captured)|FILE — the file is much smaller than expected."]);
        e.destroy();
    }

    function test_a_stream_that_died_early_is_still_interrupted() {
        // What the wall clock always caught: the capture ended long before
        // its time. The length in the file changes nothing about that.
        var e = _ranOut(300, 120, 118);
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=1920000 secs=120", "", 0));
        compare(tc.notified, ["Recording interrupted (2:00 captured)"]);
        e.destroy();
    }

    function test_a_short_scheduled_capture_leaves_its_window_to_the_tick() {
        // An hour's programme of which ten minutes came: 9.6 MB, well over
        // the byte floor, which an hour puts at 615 KB. The capture is not
        // the occurrence done: the entry stays for the tick, and with the
        // window over the tick says what a window without a whole recording
        // has always been called.
        var e = _scheduledCaptureRunning(20000);
        e.recElapsedSec = 3605;
        e.recOnDisk = true;
        e.recCapturedSec = 3590;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=9600000 secs=600", "", 0));
        compare(tc.notified, ["Recording interrupted (10:00 captured)"]);
        compare(e.recSchedules.length, 1);
        e._recScheduleTick();
        compare(tc.notified, ["Recording interrupted (10:00 captured)", "Scheduled recording missed"]);
        compare(e.recSchedules.length, 0);
        e.destroy();
    }

    function test_a_capture_the_copier_ended_at_its_limit_is_saved_data() {
        // The reader's cut write leaves a status, and after a jump in the
        // station's clock the copier is what ends the capture.
        return [{ tag: "marked", answer: "__REC_FULL__\n__REC_DONE__ rc=224 bytes=9999999 secs=61",
                  said: "Recording saved ✓ (1:01)" },
                { tag: "a failed write of its own", answer: "__REC_DONE__ rc=224 bytes=9999999 secs=61",
                  said: "Recording interrupted (1:01 captured)" }];
    }

    function test_a_capture_the_copier_ended_at_its_limit_is_saved(data) {
        var e = _ranOut(60, 62, 60);
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified, [data.said]);
        e.destroy();
    }

    function test_the_capture_asks_the_file_for_its_length() {
        var e = makeEngine();
        var c = _captureSent(e);
        var out = "'" + e._recFilePath + "'";
        // Bounded, quiet, and only for a file that is there.
        var ask = "secs=$(timeout 10 ffprobe -v error -show_entries format=duration -of csv=p=0 "
                  + out + " 2>/dev/null); ";
        var has = c.indexOf("if [ \"$bytes\" -gt 0 ] 2>/dev/null; then " + ask
                            + "echo \"__REC_DONE__ rc=$rc bytes=$bytes secs=${secs%%.*}\"; ");
        verify(has !== -1, c);
        e.destroy();
    }

    function test_a_recording_that_could_not_be_moved_still_opens_from_its_notice() {
        var e = makeEngine();
        _captureRunning(e);
        var own = e._recPart;
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_KEPT__", "", 0));
        compare(tc.noticeFile, own);
        verify(tc.notified[0].indexOf("Recording interrupted") === 0);
        e.destroy();
    }

    function test_applytzretime_retimes_and_the_active_key_follows() {
        // The real path the first version of this test skipped by passing
        // empty schedules: a zone change retimes an entry, and the ACTIVE
        // recording's url@nextRun key must follow its new instant or the
        // tick reads its own recording as a stranger's and the completion
        // path loses the entry it should advance.
        var e = makeEngine();
        e.addRecSchedule("Radio", "https://s.example/stream", 7, 30, 60, "daily", 0);
        // Corrupt the stored instant to something recent-but-wrong, so
        // shouldRetime fires and retimeForZone lands on a different value.
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() + 1000;
        e.recSchedules = rl;
        var oldKey = e._recSchedKey(e.recSchedules[0]);
        e.recording = true;
        e._recActiveSchedKey = oldKey;
        e.applyTzRetime(Date.now());
        var newKey = e._recSchedKey(e.recSchedules[0]);
        verify(newKey !== oldKey);               // the entry was retimed
        compare(e._recActiveSchedKey, newKey);   // the active key followed
        e.recording = false;
        e.destroy();
    }

    function test_applytzretime_is_callable_on_empty_schedules() {
        // It was dead code (zero callers) until main was fixed to call it;
        // the empty-schedule early return must stay harmless.
        var e = makeEngine();
        e.applyTzRetime(Date.now());
        compare(e.recSchedules.length, 0);
        e.destroy();
    }

    function test_waking_in_the_last_minute_records_only_the_remaining_broadcast_data() {
        return [{tag:"Finnish HLS", url:"https://s.example/finnish.m3u8", left:38},
                {tag:"ordinary stream", url:"https://s.example/radio.mp3", left:17},
                {tag:"closed window", url:"https://s.example/finnish.m3u8", left:0}];
    }

    function test_waking_in_the_last_minute_records_only_the_remaining_broadcast(data) {
        var due = new Date(2026, 10, 26, 14).getTime();
        var end = due + 5 * 60000;
        var entry = {station:"Afternoon", url:data.url, repeat:"once",
                     hh:14, mm:0, durationMin:5, nextRun:due};
        var e = makeEngine({recSchedules:JSON.stringify([entry])}, {_schedApplyTzChange:function() {}});
        e._loadRecSchedules();
        e._recScheduleTick(end - data.left * 1000);
        compare(e.recording, data.left > 0);
        if (data.left > 0) {
            verify(_urlAck(e, "__REC_URL_OK__"));
            compare(e._recDurationSec, data.left);
            verify(_captures()[0].indexOf(" -t " + data.left + " ") !== -1);
            e._recScheduleTick(end);
            compare(_captures().length, 1);
        } else {
            compare(tc.notified[0], "Scheduled recording missed");
            compare(_captures().length, 0);
        }
        e.destroy();
    }

    function test_a_short_scheduled_recording_is_judged_by_its_audio_data() {
        return [{tag:"initial burst", left:17, media:17, elapsed:4, bytes:68308, saved:true},
                {tag:"one second left", left:1, media:1, elapsed:2, bytes:4360, saved:true},
                // 59.999 s of sixty, from a list that held the last of them ahead of time.
                {tag:"a length rounded down", left:60, media:59, elapsed:37, bytes:960000, saved:true},
                {tag:"two seconds short", left:60, media:58, elapsed:37, bytes:960000, saved:false},
                {tag:"left early", left:17, media:7, elapsed:17, bytes:28200, saved:false}];
    }

    function test_a_short_scheduled_recording_is_judged_by_its_audio(data) {
        var now = Date.now();
        var entry = {station:"Afternoon", url:"https://s.example/radio.mp3", repeat:"once",
                     hh:14, mm:0, durationMin:5, nextRun:now - 300000 + data.left * 1000};
        var e = makeEngine({recSchedules:JSON.stringify([entry])}, {_schedApplyTzChange:function() {}});
        e._loadRecSchedules();
        e._recScheduleTick(now);
        verify(_urlAck(e, "__REC_URL_OK__"));
        e.recElapsedSec = data.elapsed;
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=" + data.bytes + " secs=" + data.media, "", 0));
        verify(tc.notified[0].indexOf(data.saved ? "Recording saved" : "Recording interrupted") === 0, tc.notified);
        compare(JSON.parse(e.cfg.recSchedules).length, data.saved ? 0 : 1);
        e.destroy();
    }

    function test_once_recording_across_a_clock_change_data() {
        return [{ tag: "still on air", hour: 4, minute: 15 },
                { tag: "show has ended", hour: 7, minute: 0 }];
    }

    function test_once_recording_across_a_clock_change(data) {
        var due = new Date(2026, 2, 29, 1);
        var wake = new Date(2026, 2, 29, data.hour, data.minute);
        var saved = [{ station: "Show", url: "https://s.example/live", repeat: "once",
                       hh: 1, mm: 0, durationMin: 240, nextRun: due.getTime() }];
        var e = makeEngine({ recSchedules: JSON.stringify(saved) }, { _schedApplyTzChange: function() {} });
        e._loadRecSchedules();
        e.applyTzRetime(wake.getTime(), due.getTimezoneOffset());
        compare(e.recSchedules[0].nextRun, due.getTime(), "keep Sunday's broadcast");
        e._recScheduleTick(wake.getTime());
        if (data.hour === 4) {
            verify(e.recording);
            verify(_urlAck(e, "__REC_URL_OK__"));
            var remain = 4 * 3600 - (wake.getTime() - due.getTime()) / 1000;
            verify(_captures()[0].indexOf(" -t " + remain + " ") !== -1);
            e.recording = false;
            e._recScheduleTick(new Date(2026, 2, 30, 1).getTime());
            compare(_captures().length, 1);
        } else {
            compare(tc.notified[0], "Scheduled recording missed");
            verify(!e.recording);
        }
        compare(JSON.parse(e.cfg.recSchedules).length, 0);
        e.destroy();
    }

    // ── A start that does not wait for the regular look ───────────────────

    // One five-minute entry whose start is msFromNow away.
    function _startsIn(msFromNow) {
        var e = makeEngine();
        e.app._schedApplyTzChange = function(now) {};   // shared, lives in main
        e.addRecSchedule("Rock FM", "https://old.example/live", 7, 30, 5, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() + msFromNow;
        e.recSchedules = rl;
        tc.execLog = []; tc.notified = [];
        return e;
    }

    function test_a_start_inside_the_coming_half_minute_gets_a_wait_of_its_own() {
        // The schedule was looked at every 30 s and a start waited for the
        // look: 18:30 began at 18:30:09.8 and the file was 290 s of 300.
        var e = _startsIn(20000);
        // Putting the entry in the list set the wait: no look was needed.
        verify(e._recStartWaitMs > 19000 && e._recStartWaitMs <= 20000, "waits " + e._recStartWaitMs);
        // A look that comes round meanwhile sets it anew and starts nothing early.
        e._recScheduleTick();
        verify(e._recStartWaitMs > 19000 && e._recStartWaitMs <= 20000, "waits " + e._recStartWaitMs);
        verify(!e.recording);
        compare(tc.execLog.length, 0);
        e.destroy();
    }

    function test_a_start_further_off_is_left_to_a_later_look() {
        var e = _startsIn(45000);
        compare(e._recStartWaitMs, -1);
        e._recScheduleTick();
        compare(e._recStartWaitMs, -1);
        verify(!e.recording);
        // Time passes and the list does not change: it is the look that
        // finds the start inside the coming period and sets the wait. The
        // entry is moved in place here, which tells the engine nothing.
        e.recSchedules[0].nextRun = Date.now() + 10000;
        compare(e._recStartWaitMs, -1);
        e._recScheduleTick();
        verify(e._recStartWaitMs > 9000 && e._recStartWaitMs <= 10000, "waits " + e._recStartWaitMs);
        e.destroy();
    }

    function test_the_capture_starts_at_its_moment_and_asks_for_the_whole_window() {
        var e = _startsIn(300);
        verify(!e.recording);
        // Nobody calls the look here: the wait itself has to.
        tryVerify(function() { return e.recording; }, 3000, "the start was left to the next look, up to thirty seconds off");
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(_captures().length, 1);
        var asked = / -t (\d+)/.exec(_captures()[0]);
        verify(asked !== null);
        // The whole five minutes, not what a late look would have left.
        verify(parseInt(asked[1], 10) >= 299 && parseInt(asked[1], 10) <= 300, "asked for " + asked[1] + " s");
        // The entry is under way: nothing more is waited for.
        compare(e._recStartWaitMs, -1);
        e.destroy();
    }

    function test_an_entry_taken_out_takes_its_wait_with_it() {
        var e = _startsIn(400);
        verify(e._recStartWaitMs > 0);
        e.removeRecSchedule(0);
        compare(e.recSchedules.length, 0);
        compare(e._recStartWaitMs, -1);
        wait(900);
        verify(!e.recording);
        compare(tc.execLog.filter(function(c) { return c.indexOf(": REC_URL ") === 0; }).length, 0);
        e.destroy();
    }

    function test_a_start_that_is_held_back_is_not_asked_about_in_a_loop() {
        // Another recording runs when the moment comes: the entry stays for
        // the regular look, and the wait is not set to nothing over and over.
        var e = _startsIn(300);
        e._recStart("Test Radio", "https://s.example/stream", 3600, false);
        verify(e.recording);
        var before = tc.execLog.length;
        wait(900);
        compare(e._recStartWaitMs, -1);
        compare(tc.execLog.length, before);
        compare(tc.notified, ["Scheduled recording delayed"]);
        e.recStop();
        tryVerify(function() { return e.recording; }, 1000);
        compare(e._recStationName, "Rock FM");
        e.destroy();
    }

    function test_a_show_waiting_for_the_previous_file_starts_as_soon_as_it_closes() {
        var e = makeEngine({}, {_schedApplyTzChange:function() {}});
        e.addRecSchedule("A", "https://a.example/live", 16, 0, 1, "once", 0);
        e.addRecSchedule("B", "https://b.example/live", 16, 1, 1, "once", 0);
        var t = Date.now(), rl = e.recSchedules.slice();
        rl[0].nextRun = t - 59700;
        rl[1].nextRun = t + 300;
        e.recSchedules = rl;
        e._recScheduleTick(rl[0].nextRun);
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(e._recStationName, "A");
        wait(500);
        e.recElapsedSec = 60;
        e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=979000 secs=60", "", 0);
        tryVerify(function() { return e.recording; }, 1000);
        compare(e._recStationName, "B");
        verify(e._recDurationSec >= 58 && e._recDurationSec <= 60);
        verify(tc.notified.indexOf("Scheduled recording skipped") < 0);
        e.destroy();
    }

    // ── The container a copy goes into ────────────────────────────────────
    // An address ending is often wrong about what a station sends. Ten real
    // stations were tried: AAC behind .mp3, MP3 behind .aac, HE-AAC behind
    // .ogg, and every narrow container refused the first packet.

    // ffmpeg's words for that, as ffmpeg 9.1 prints them.
    readonly property string refusal:
        "[mp3 @ 0x1] Invalid audio stream. Exactly one MP3 audio stream is required.\n"
        + "[out#0/mp3 @ 0x2] Could not write header (incorrect codec parameters ?): Invalid argument\n"

    function _rows(url, codec) {
        return JSON.stringify([{ name: "Radio", hostname: url, codec: codec }]);
    }
    // A capture started by hand with its command on the way.
    function _copying(cfgOverrides, url) {
        var e = makeEngine(cfgOverrides);
        e._recStart("Radio", url, 60, false);
        verify(_urlAck(e, "__REC_URL_OK__"));
        return e;
    }

    function test_the_endings_container_is_tried_whatever_the_row_says_data() {
        return [
            { tag: "AAC row behind .mp3", url: "https://s.example/live.mp3", codec: "aac", ext: "mp3" },
            { tag: "MP3 row behind .aac", url: "https://s.example/live.aac", codec: "mp3", ext: "aac" },
            { tag: "HE-AAC row behind .ogg", url: "https://s.example/live.ogg", codec: "aac+", ext: "ogg" },
            { tag: "no ending", url: "https://s.example/live", codec: "mp3", ext: "mka" }
        ];
    }

    function test_the_endings_container_is_tried_whatever_the_row_says(data) {
        var e = _copying({ servers: _rows(data.url, data.codec) }, data.url);
        verify(_captures()[0].indexOf(" -c copy ") !== -1, _captures()[0]);
        verify(e._recFilePath.endsWith("." + data.ext), e._recFilePath);
        e.destroy();
    }

    function test_the_playing_stations_row_counts_when_another_address_plays() {
        // A front door, the stream inside a playlist or a better mount: the
        // player's address is not the row's, the station still is.
        var e = makeEngine({ recordFormat: "mp3", servers: _rows("https://s.example/list.pls", "aac") }, {
            upstreamSourceString: function() { return "https://cdn.example/live"; },
            _currentOrigUrl: "https://s.example/list.pls"
        });
        e.recStartCurrent();
        verify(_urlAck(e, "__REC_URL_OK__"));
        verify(_captures()[0].indexOf(" -c:a libmp3lame ") !== -1, _captures()[0]);
        e.destroy();
    }

    function test_the_mp3_setting_copies_an_mp3_ending_and_encodes_a_refusal_data() {
        return [{ tag: "row says AAC", codec: "aac" }, { tag: "row says MP3", codec: "mp3" },
                { tag: "row says nothing", codec: "" }];
    }

    function test_the_mp3_setting_copies_an_mp3_ending_and_encodes_a_refusal(data) {
        var url = "https://s.example/live.mp3";
        var e = _copying({ recordFormat: "mp3", servers: _rows(url, data.codec) }, url);
        verify(_captures()[0].indexOf(" -c copy ") !== -1, _captures()[0]);
        verify(e._recFilePath.endsWith(".mp3"), e._recFilePath);
        // AAC behind that ending: the MP3 container refuses it.
        verify(_refused(e));
        verify(_urlAck(e, "__REC_URL_OK__"));
        verify(_captures()[1].indexOf(" -c:a libmp3lame ") !== -1, _captures()[1]);
        verify(e._recFilePath.endsWith(".mp3"), e._recFilePath);
        e.destroy();
    }

    // An engine with one entry due now, nothing started yet.
    function _dueEntry(url, station, cfgOverrides) {
        var e = makeEngine(cfgOverrides);
        e.app._schedApplyTzChange = function(now) {};   // shared, lives in main
        e.addRecSchedule(station || "Radio", url, 7, 30, 60, "once", 0);
        var rl = e.recSchedules.slice();
        rl[0].nextRun = Date.now() - 1000;
        e.recSchedules = rl;
        tc.execLog = []; tc.notified = [];
        return e;
    }
    // A capture of an address that ends in .mp3, started by hand or by the
    // tick, with its command on the way.
    function _onAnMp3Ending(scheduled, cfgOverrides) {
        var url = "https://s.example/live.mp3";
        var e = scheduled ? _dueEntry(url, "Radio", cfgOverrides) : makeEngine(cfgOverrides);
        if (scheduled) e._recScheduleTick();
        else e._recStart("Radio", url, 3600, false);
        verify(_urlAck(e, "__REC_URL_OK__"));
        return e;
    }
    function _refused(e) {
        return e.handleExec(": REC_START;", "__REC_EMPTY__ rc=234", tc.refusal, 0);
    }
    function _byHandAndScheduled() {
        return [{ tag: "by hand", scheduled: false }, { tag: "scheduled", scheduled: true }];
    }

    function test_a_refused_container_is_tried_once_more_in_matroska_data() {
        return _byHandAndScheduled();
    }

    function test_a_refused_container_is_tried_once_more_in_matroska(data) {
        var e = _onAnMp3Ending(data.scheduled);
        var told = tc.notified.slice();
        verify(_refused(e));
        compare(tc.notified, told, "the first refusal was said out loud");
        verify(e.recording);
        compare(_urlWrites().length, 2);
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(_captures().length, 2);
        verify(_captures()[1].indexOf(" -c copy ") !== -1, _captures()[1]);
        verify(e._recPart.endsWith("/audio.mka"), e._recPart);
        verify(e._recFilePath.endsWith(".mka"), e._recFilePath);
        compare(tc.notified, told, "the second go announced itself again");
        e.recElapsedSec = 3600;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999 secs=3600", "", 0));
        compare(tc.notified.length, told.length + 1);
        verify(tc.notified[told.length].indexOf("Recording saved") === 0, tc.notified);
        if (data.scheduled) compare(e.recSchedules.length, 0);
        e.destroy();
    }

    function test_a_second_refusal_is_the_usual_failure_data() {
        return _byHandAndScheduled();
    }

    function test_a_second_refusal_is_the_usual_failure(data) {
        var e = _onAnMp3Ending(data.scheduled);
        var told = tc.notified.slice();
        verify(_refused(e));
        verify(_urlAck(e, "__REC_URL_OK__"));
        var key = data.scheduled ? e._recSchedKey(e.recSchedules[0]) : "";
        verify(_refused(e));
        compare(tc.notified, told.concat(["Recording failed"]));
        verify(!e.recording);
        compare(_urlWrites().length, 2, "a third go");
        if (data.scheduled) compare(e._recRetryCount[key], 1);
        e.destroy();
    }

    function test_an_empty_capture_nothing_refused_is_not_tried_again_data() {
        return [
            { tag: "station does not answer", err: "curl: (7) Failed to connect to s.example port 443\n" },
            { tag: "not audio", err: "[in#0 @ 0x1] Error opening input: Invalid data found when processing input\n" },
            { tag: "no words at all", err: "" }
        ];
    }

    function test_an_empty_capture_nothing_refused_is_not_tried_again(data) {
        var e = _onAnMp3Ending(false);
        tc.notified = [];
        verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", data.err, 0));
        compare(tc.notified, ["Recording failed"]);
        compare(_urlWrites().length, 1);
        verify(!e.recording);
        e.destroy();
    }

    function test_a_copy_into_matroska_is_not_tried_again() {
        // Nothing wider is left to try.
        var e = _copying({}, "https://s.example/live");
        tc.notified = [];
        verify(_refused(e));
        compare(tc.notified, ["Recording failed"]);
        compare(_urlWrites().length, 1);
        e.destroy();
    }

    function test_an_encode_is_not_tried_again() {
        var e = _copying({ recordFormat: "wav" }, "https://s.example/live.mp3");
        tc.notified = [];
        verify(_refused(e));
        compare(tc.notified, ["Recording failed"]);
        compare(_urlWrites().length, 1);
        e.destroy();
    }

    function test_a_stop_ends_the_second_go_too_data() {
        return [
            { tag: "before the first answer", when: "first" },
            { tag: "while the second address is written", when: "writing" },
            { tag: "while the second capture runs", when: "running" }
        ];
    }

    function test_a_stop_ends_the_second_go_too(data) {
        var e = _onAnMp3Ending(true);
        tc.notified = [];
        if (data.when === "first") e.recStop();
        verify(_refused(e));
        if (data.when === "writing") e.recStop();
        if (data.when === "running") {
            verify(_urlAck(e, "__REC_URL_OK__"));
            e.recStop();
            verify(e.handleExec(": REC_START;", "__REC_OFF__", "", 0));
        }
        compare(tc.notified, []);
        verify(!e.recording);
        compare(e.recSchedules.length, 0, "a stopped programme came back");
        compare(_captures().length, data.when === "running" ? 2 : 1);
        compare(_urlWrites().length, data.when === "first" ? 1 : 2);
        e.destroy();
    }

    function test_a_window_that_closed_meanwhile_gets_no_second_go() {
        var e = _dueEntry("https://s.example/live.mp3");
        var rl = e.recSchedules.slice();
        rl[0].durationMin = 1;
        rl[0].nextRun = Date.now() - 59000;
        e.recSchedules = rl;
        e._recScheduleTick();
        verify(_urlAck(e, "__REC_URL_OK__"));
        wait(1100);
        tc.notified = [];
        verify(_refused(e));
        compare(tc.notified, ["Recording failed"]);
        compare(_urlWrites().length, 1);
        e.destroy();
    }

    // ── The address a scheduled recording opens ───────────────────────────
    // Playback takes a Pleier station's permanent door: its numbered edge is
    // temporary and that edge's certificate has expired. The recorder opened
    // the saved edge and the programme was never recorded.

    Component { id: huntComp; KinHunt { app: null } }
    // Ten 32-character groups, the shape of a Pleier ticket.
    readonly property string edge: "https://le06.euddn.net/"
        + new Array(11).join("0123456789abcdef0123456789abcdef") + "/elmar.aac"

    function test_a_scheduled_recording_opens_what_playback_would_data() {
        // A move is never remembered for a ticket address, so those rows
        // start from an ordinary one.
        var old = "https://old.example/live";
        return [
            { tag: "the operator's door", saved: tc.edge, station: "Raadio Elmar", heal: true, moved: "", door: true },
            { tag: "healing switched off", saved: tc.edge, station: "Raadio Elmar", heal: false, moved: "", door: false },
            { tag: "another station's name", saved: tc.edge, station: "Radio", heal: true, moved: "", door: false },
            { tag: "a move this session proved", saved: old, station: "Radio", heal: true,
              moved: "https://new.example/elmar.aac", door: true },
            { tag: "a move onto a playlist", saved: old, station: "Radio", heal: true,
              moved: "https://new.example/elmar.pls", door: true, stream: "https://new.example/inside.aac" },
            { tag: "a move onto an .m3u", saved: old, station: "Radio", heal: true,
              moved: "https://new.example/elmar.m3u", door: true, stream: "https://new.example/inside.mp3" },
            { tag: "an ordinary station", saved: old, station: "Radio", heal: true, moved: "", door: false }
        ];
    }

    function test_a_scheduled_recording_opens_what_playback_would(data) {
        var hunt = huntComp.createObject(tc);
        if (data.moved !== "")
            hunt.remember({ oldUrl: data.saved, newUrl: data.moved, name: data.station }, Date.now());
        var playback = hunt.firstDoor(data.saved, data.station, Date.now());
        var expected = data.door ? playback : data.saved;
        if (data.door) verify(expected !== "" && expected !== data.saved, "no door to open: " + expected);
        var e = _dueEntry(data.saved, data.station, { autoHeal: data.heal });
        e.doors = hunt;
        // The player's own unwrapping: the list's first entry.
        if (data.stream) {
            e.app._unwrapPlaylist = function(url, cb) { cb(url === playback ? data.stream : url) };
            expected = data.stream;
        }
        e._recScheduleTick();
        compare(_urlWrites().length, 1);
        verify(_urlWrites()[0].indexOf("url = \"" + expected + "\"") !== -1, _urlWrites()[0]);
        // The entry keeps its own address and key.
        compare(e.recSchedules[0].url, data.saved);
        compare(e._recActiveSchedKey, data.saved + "@" + e.recSchedules[0].nextRun);
        verify(_urlAck(e, "__REC_URL_OK__"));
        e.recElapsedSec = 3600;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=99999999 secs=3600", "", 0));
        compare(e.recSchedules.length, 0);
        e.destroy();
        hunt.destroy();
    }

    function test_a_door_that_gave_nothing_hands_the_next_go_to_the_saved_address() {
        // Playback passes a dead door over for the saved address
        // (KinHunt.routeFailed); a recording is as entitled to it.
        var hunt = huntComp.createObject(tc);
        var door = hunt.firstDoor(tc.edge, "Raadio Elmar", Date.now());
        var e = _dueEntry(tc.edge, "Raadio Elmar", { autoHeal: true });
        e.doors = hunt;
        var opened = [];
        for (var go = 0; go < 3; go++) {
            tc.execLog = [];
            e._recScheduleTick();
            compare(_urlWrites().length, 1, "go " + go);
            opened.push(_urlWrites()[0].indexOf("url = \"" + door + "\"") !== -1 ? "door" : "saved");
            verify(_urlAck(e, "__REC_URL_OK__"));
            verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", "curl: (7) Failed to connect\n", 0));
            e._recRetryAfter = ({});   // the backoff has passed
        }
        compare(opened, ["door", "saved", "door"]);
        e.destroy();
        hunt.destroy();
    }

    // ── A .pls or .m3u is opened the way the player opens it ──────────────
    // The player unwraps a list before it plays; the recorder handed the list
    // or the dead saved address to curl and recorded nothing.

    // The player's unwrapping, held until the test lets it answer.
    function _heldList(e) {
        var held = []
        e.app._unwrapPlaylist = function(url, cb) { held.push({ url: url, answer: cb }) }
        return held
    }

    function test_a_station_saved_as_a_list_can_be_scheduled() {
        var e = _dueEntry("https://s.example/radio.pls", "Radio", {})
        compare(e.recSchedules.length, 1)
        var held = _heldList(e)
        e._recScheduleTick()
        compare(held.length, 1)
        compare(held[0].url, "https://s.example/radio.pls")
        verify(e.recording, "the button and Stop know nothing of it")
        compare(_urlWrites().length, 0)
        held[0].answer("https://s.example/live.mp3")
        compare(_urlWrites().length, 1)
        verify(_urlWrites()[0].indexOf('url = "https://s.example/live.mp3"') !== -1, _urlWrites()[0])
        verify(_urlAck(e, "__REC_URL_OK__"))
        compare(tc.notified, ["Scheduled recording started"])
        e.destroy()
    }

    function test_rec_on_a_stream_named_like_a_list_records_what_plays() {
        var e = makeEngine({}, {
            upstreamSourceString: function() { return "https://s.example/radio.pls" },
            _unwrapPlaylist: function(url, cb) { cb(url) }   // it answers with the stream itself
        })
        e.recStartCurrent()
        verify(e.recording)
        verify(_urlWrites()[0].indexOf('url = "https://s.example/radio.pls"') !== -1, _urlWrites()[0])
        e.destroy()
    }

    function test_a_list_that_turns_out_to_be_hls_is_read_as_hls() {
        var e = makeEngine({}, { _unwrapPlaylist: function(url, cb) { cb(url, "hls") } })
        e._recOpen("Radio", "https://s.example/live.m3u", 3600, false, "https://s.example/live.m3u")
        verify(_urlWrites()[0].indexOf("ffconcat version 1.0") !== -1, _urlWrites()[0])
        verify(_urlAck(e, "__REC_URL_OK__"))
        verify(_captures()[0].indexOf("-f concat") !== -1, _captures()[0])
        e.recStop()
        verify(_lastExec().indexOf("kill -KILL") !== -1, "a HLS reader is stopped as one: " + _lastExec())
        e.destroy()
    }

    function test_a_stop_while_the_list_is_read_calls_the_recording_off() {
        var e = _dueEntry("https://s.example/radio.pls", "Radio", {})
        var held = _heldList(e)
        e._recScheduleTick()
        e.recStop()
        compare(e.recording, false)
        compare(e.recSchedules.length, 0, "a stopped occurrence is spent")
        held[0].answer("https://s.example/live.mp3")
        compare(_urlWrites().length, 0, "a recording called off was started")
        compare(e.recording, false)
        e.destroy()
    }

    function test_a_late_answer_for_a_recording_called_off_starts_nothing() {
        var e = makeEngine()
        var held = _heldList(e)
        e._recOpen("Alpha", "https://a.example/a.pls", 3600, false, "")
        e.recStop()
        e._recOpen("Beta", "https://b.example/b.pls", 3600, false, "")
        held[0].answer("https://a.example/stream")
        compare(_urlWrites().length, 0)
        held[1].answer("https://b.example/stream")
        compare(_urlWrites().length, 1)
        verify(_urlWrites()[0].indexOf("https://b.example/stream") !== -1)
        e.destroy()
    }

    function test_the_look_while_the_list_is_read_starts_nothing_more() {
        var e = _dueEntry("https://s.example/radio.pls", "Radio", {})
        var held = _heldList(e)
        e._recScheduleTick()
        e._recScheduleTick()
        e._recProbe()
        compare(held.length, 1)
        compare(tc.execLog.filter(function(c) { return c.indexOf(": REC_PROBE") === 0 }).length, 0,
                "the last recording's file was looked for")
        e.destroy()
    }

    // The address a list holds is not a front door: it is the station itself.
    function test_the_stream_out_of_a_list_is_no_door() {
        var e = _dueEntry("https://s.example/radio.pls", "Radio", { autoHeal: true })
        var held = _heldList(e)
        e._recScheduleTick()
        var key = e._recActiveSchedKey
        held[0].answer("https://s.example/live.mp3")
        verify(_urlAck(e, "__REC_URL_OK__"))
        verify(!_asksDoor(_captures()[0]), "the station is asked twice")
        tc.notified = []
        verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", "", 0))
        compare(tc.notified, ["Recording failed"], "a dead station went without a word")
        verify(e._recRetryAfter[key] > Date.now(), "a dead station is asked again at once")
        e.destroy()
    }

    // ── A door that fails a programme ─────────────────────────────────────
    // Down, it cost a 3-minute programme one to three minutes: the capture's
    // own retries ran inside the window, and the saved address, which
    // worked, waited its turn behind a backoff.

    // A due programme whose saved address has a door, sent off.
    function _throughDoor(cfgOverrides, door) {
        var e = _dueEntry("https://old.example/live", "Radio", cfgOverrides || { autoHeal: true });
        e.doors = { firstDoor: function() { return door || "https://door.example/live"; } };
        e._recScheduleTick();
        verify(_urlAck(e, "__REC_URL_OK__"));
        return e;
    }
    function _asksDoor(cmd) { return cmd.indexOf("head -c 1 | wc -c") !== -1; }

    function test_a_door_go_asks_for_a_byte_before_it_records() {
        var e = _throughDoor();
        var c = _captures()[0];
        verify(_asksDoor(c), "the door is not asked: " + c);
        // Before the capture's own reader, after the mark, and with the
        // recording's limits left as they were.
        verify(c.indexOf("head -c 1") > c.indexOf("echo __REC_OFF__"));
        verify(c.indexOf("head -c 1") < c.indexOf(" mkdir -m 700 "));
        verify(c.indexOf(" --retry 20 --retry-delay 2 --speed-limit 1 --speed-time 30 --fail | { ffmpeg ") !== -1);
        verify(c.indexOf("door.example") === -1, "an address on the command line");
        e.destroy();
    }

    function test_nothing_but_a_door_is_asked_first() {
        var e = _throughDoor({ autoHeal: false });
        verify(_captures()[0].indexOf("old.example") === -1);
        verify(!_asksDoor(_captures()[0]), "the saved address is asked twice");
        e.destroy();
        var f = makeEngine();
        f._recStart("Radio", "https://door.example/live", 3600, false, "https://old.example/live");
        verify(_urlAck(f, "__REC_URL_OK__"));
        verify(!_asksDoor(_captures()[0]), "a recording by hand waits for nobody");
        f.destroy();
    }

    function test_a_segmented_door_is_asked_through_a_curl_file_of_its_own() {
        var e = _throughDoor(undefined, "https://door.example/live.m3u8");
        var ask = e._recUrlBase + "-ask-" + e._recToken;
        var write = _urlWrites()[0];
        verify(write.indexOf("printf '%s' 'url = \"https://door.example/live.m3u8\"' > '" + ask + "' && ") !== -1, write);
        var c = _captures()[0];
        verify(c.indexOf("! command -v curl >/dev/null 2>&1 || [ ") !== -1, c);
        verify(c.indexOf(" -K '" + ask + "' ") !== -1, c);
        // The list only ffmpeg reads is the recording's, and both files go.
        verify(c.indexOf("cln() { rm -f '" + e._recUrlFile + "' '" + e._recStopFile + "' '" + ask + "'; }; ") !== -1, c);
        e.recStop();
        e.destroy();
    }

    function test_a_door_called_off_before_its_write_leaves_no_file() {
        var e = _dueEntry("https://old.example/live", "Radio", { autoHeal: true });
        e.doors = { firstDoor: function() { return "https://door.example/live.m3u8"; } };
        e._recScheduleTick();
        var ask = e._recUrlBase + "-ask-" + e._recToken;
        e.recStop();
        compare(_cleanups().length, 1);
        verify(_cleanups()[0].indexOf(" '" + ask + "'; true # ") !== -1, _cleanups()[0]);
        e.destroy();
    }

    function test_a_door_that_failed_hands_over_at_once_and_without_a_word_data() {
        return [
            { tag: "no byte from it", elapsed: 8, answer: "__REC_EMPTY__ rc=1" },
            { tag: "gone at once", elapsed: 0, answer: "__REC_EMPTY__ rc=234" },
            { tag: "cut after two seconds", elapsed: 2, answer: "__REC_DONE__ rc=0 bytes=16000 secs=2" },
            // The byte came slowly and the line was cut: the file is short,
            // though the clock says nine seconds went by.
            { tag: "slow and then cut", elapsed: 9, answer: "__REC_DONE__ rc=0 bytes=16000 secs=2" }
        ];
    }

    function test_a_door_that_failed_hands_over_at_once_and_without_a_word(data) {
        var e = _throughDoor();
        var key = e._recActiveSchedKey;
        compare(tc.notified, ["Scheduled recording started"]);
        tc.execLog = [];
        e.recElapsedSec = data.elapsed;
        verify(e.handleExec(": REC_START;", data.answer, "curl: (7) Failed to connect\n", 0));
        compare(e._recRetryAfter[key], undefined);
        compare(e._recRetryCount[key], undefined);
        compare(e.recSchedules.length, 1);
        // The look the engine asks for itself once the capture is over.
        tryVerify(function() { return _urlWrites().length === 1; });
        verify(_urlWrites()[0].indexOf("url = \"https://old.example/live\"") !== -1, _urlWrites()[0]);
        verify(_urlAck(e, "__REC_URL_OK__"));
        verify(!_asksDoor(_captures()[0]));
        compare(tc.notified, ["Scheduled recording started"]);
        e.destroy();
    }

    function test_the_saved_address_failing_too_keeps_the_usual_wait_and_word() {
        var e = _throughDoor();
        var key = e._recActiveSchedKey;
        tc.execLog = [];
        verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", "", 0));
        tryVerify(function() { return _urlWrites().length === 1; });
        verify(_urlAck(e, "__REC_URL_OK__"));
        verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", "", 0));
        compare(tc.notified, ["Scheduled recording started", "Recording failed"]);
        compare(e._recRetryCount[key], 1);
        verify(e._recRetryAfter[key] > Date.now() + 25000);
        // Once the wait is over the door is tried again, and said again.
        e._recRetryAfter = ({});
        tc.execLog = []; tc.notified = [];
        e._recScheduleTick();
        verify(_urlWrites()[0].indexOf("url = \"https://door.example/live\"") !== -1, _urlWrites()[0]);
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(tc.notified, ["Scheduled recording started"]);
        e.destroy();
    }

    function test_what_is_not_the_doors_doing_is_told_as_before_data() {
        return [
            { tag: "no curl", elapsed: 0, answer: "__NO_CURL__", told: "curl is not installed" },
            { tag: "no room", elapsed: 0, answer: "__REC_NOSPACE__", told: "Not enough disk space for this recording" },
            { tag: "cut after a while", elapsed: 100, answer: "__REC_DONE__ rc=0 bytes=9000000 secs=100",
              told: "Recording interrupted (1:40 captured)" }
        ];
    }

    function test_what_is_not_the_doors_doing_is_told_as_before(data) {
        var e = _throughDoor();
        tc.notified = [];
        e.recElapsedSec = data.elapsed;
        verify(e.handleExec(": REC_START;", data.answer, "", 0));
        compare(tc.notified, [data.told]);
        compare(e._recStartTold, "");
        e.destroy();
    }

    function test_a_door_called_off_says_nothing_and_spends_its_entry() {
        var e = _throughDoor();
        tc.notified = [];
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", "", 0));
        compare(tc.notified, []);
        compare(e.recSchedules.length, 0);
        compare(e._recStartTold, "");
        e.destroy();
    }

    function test_the_next_programmes_start_is_said_whatever_the_last_door_did() {
        var e = _throughDoor();
        e.handleExec(": REC_START;", "__REC_EMPTY__ rc=1", "", 0);
        // A recording by hand slips in before the saved address is opened.
        e._recStart("Other", "https://other.example/live", 60, false);
        verify(_urlAck(e, "__REC_URL_OK__"));
        e.recElapsedSec = 60;
        verify(e.handleExec(": REC_START;", "__REC_DONE__ rc=0 bytes=999999 secs=60", "", 0));
        tc.notified = []; tc.execLog = [];
        e._recScheduleTick();
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(tc.notified, ["Scheduled recording started"]);
        e.destroy();
    }

    // ── Room on disk for a lossless capture ───────────────────────────────
    // Measured: FLAC at 44.1 kHz runs 0.12 MB/s, at 192 kHz 0.53 to 0.66.
    // The pre-flight asked 2 MiB a minute, 0.035 MB/s. It asks for CD sound
    // now; the rate is not known before the stream is opened.

    function _asked(cmd) {
        var m = /-lt (\d+) \]/.exec(cmd);
        return m ? Number(m[1]) : -1;
    }
    function _kib(bytesPerSec, minutes) { return bytesPerSec * 60 * minutes / 1024; }
    // A one-hour scheduled capture, whose whole length the check asks about.
    function _anHourOf(data) {
        var cfg = { recordFormat: data.format || "original", servers: _rows(data.url, data.codec || "") };
        if (data.kind) {
            var kinds = {};
            kinds[data.url] = data.kind;
            cfg.streamKinds = JSON.stringify(kinds);
        }
        var e = makeEngine(cfg);
        e._recStart("Radio", data.url, 3600, true);
        verify(_urlAck(e, "__REC_URL_OK__"));
        return e;
    }

    function test_a_lossless_capture_asks_for_lossless_room_data() {
        return [
            { tag: "a .flac address", url: "https://s.example/live.flac", rate: 0.12e6 },
            { tag: "the row says FLAC", url: "https://s.example/live", codec: "flac", rate: 0.12e6 },
            { tag: "found to be Ogg FLAC", url: "https://s.example/live.ogg", kind: "ogg-flac", rate: 0.12e6 },
            { tag: "found to be plain FLAC", url: "https://s.example/live", kind: "flac", rate: 0.12e6 },
            { tag: "FLAC in the address", url: "https://stream.radioparadise.com/flacm", rate: 0.12e6 },
            { tag: "WAV of a FLAC", url: "https://s.example/live.flac", format: "wav", rate: 0.17e6 }
        ];
    }

    function test_a_lossless_capture_asks_for_lossless_room(data) {
        var e = _anHourOf(data);
        var asked = _asked(_captures()[0]);
        verify(asked >= _kib(data.rate, 60) && asked < 1048576, "asks for " + asked + " KiB an hour");
        e.destroy();
    }

    function test_a_flac_stations_measured_rate_goes_first_data() {
        return [
            { tag: "the address opened", at: "https://s.example/live.flac", saved: "" },
            { tag: "the saved one", at: "https://s.example/home.flac", saved: "https://s.example/home.flac" }
        ];
    }

    // The pause buffer writes what it hears and says how much a minute that
    // came to (TimeshiftEngine._rateKiB); a 96 kHz station is twice CD.
    function test_a_flac_stations_measured_rate_goes_first(data) {
        var e = makeEngine();
        var rates = {};
        rates[data.at] = 15000;
        e.rates = rates;
        e._recStart("Radio", "https://s.example/live.flac", 3600, true, data.saved);
        verify(_urlAck(e, "__REC_URL_OK__"));
        compare(_asked(_captures()[0]), 60 * 15000);
        e.destroy();
    }

    function test_a_compressed_capture_asks_what_it_did_data() {
        return [
            { tag: "MP3", url: "https://s.example/live.mp3", codec: "mp3", perMin: 2048 },
            { tag: "AAC", url: "https://s.example/live.aac", codec: "aac+", perMin: 2048 },
            { tag: "Ogg Vorbis", url: "https://s.example/live.ogg", kind: "ogg", perMin: 2048 },
            { tag: "no hint at all", url: "https://s.example/live", perMin: 2048 },
            { tag: "FLAC encoded to MP3", url: "https://s.example/live.flac", format: "mp3", perMin: 2048 },
            { tag: "called FLAC, found not to be", url: "https://s.example/live", codec: "flac", kind: "other", perMin: 2048 },
            { tag: "AAC with flac in the address", url: "https://s.example/flac-hits", codec: "aac+", perMin: 2048 },
            { tag: "WAV of MP3", url: "https://s.example/live.mp3", format: "wav", perMin: 10240 }
        ];
    }

    function test_a_compressed_capture_asks_what_it_did(data) {
        var e = _anHourOf(data);
        compare(_asked(_captures()[0]), 60 * data.perMin);
        e.destroy();
    }

    function test_rec_by_hand_asks_for_half_an_hour_of_flac() {
        // Its length is not known, so it is sized at thirty minutes as before.
        var e = _copying({}, "https://s.example/live.flac");
        e.recStop();
        verify(e.handleExec(": REC_START;", "__REC_OFF__", "", 0));
        e._recStart("Radio", "https://s.example/live.flac", 180 * 60, false);
        verify(_urlAck(e, "__REC_URL_OK__"));
        var asked = _asked(_captures()[1]);
        verify(asked >= _kib(0.12e6, 30) && asked < _kib(0.12e6, 60), "asks for " + asked);
        e.destroy();
    }
}

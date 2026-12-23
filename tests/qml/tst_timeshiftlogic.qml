// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// Timeshift's judgment layer, tested before the engine exists. The numbers
// here are the contract the engine will be built against: what "behind
// live" means, where a seek may land, how much disk a buffer may claim.
import QtQuick
import QtTest

import "../../package/contents/ui/SlideLogic.js" as SL
import "../../package/contents/ui/TimeshiftLogic.js" as TS

TestCase {
    name: "TimeshiftLogic"

    function test_only_recordable_streams_can_shift() {
        verify(TS.canTimeshift("http://s1.radio.ee/live.mp3"))
        verify(TS.canTimeshift("https://s1.radio.ee/live"))
        verify(TS.canTimeshift("http://s1.radio.ee/live.m3u8"))
        verify(!TS.canTimeshift("https://radio.example/live.m3u8\nextra"))
        verify(!TS.canTimeshift("http://s1.radio.ee/list.pls"))
        verify(!TS.canTimeshift("file:///home/egon/song.mp3"))
        verify(!TS.canTimeshift(""))
    }

    function test_the_buffer_container_is_judged_strictly() {
        compare(TS.bufferExtension("https://radio.example/live.m3u8?channel=2"), "nut")
        compare(TS.relayExtension("https://radio.example/live.m3u8"), "nut")
        compare(TS.relayExtension("https://radio.example/live", true), "ogg")
        compare(TS.relayExtension("https://radio.example/live.ogg", false), "mka")
        compare(TS.bufferExtension("http://x/live.mp3"), "mp3")
        compare(TS.bufferExtension("http://x/live.aac"), "aac")
        compare(TS.bufferExtension("http://x/live.ogg"), "ogg")
        // A fuzzy "probably mp3" is NOT trusted into a .mp3 shell.
        compare(TS.bufferExtension("http://x/mp3-96"), "mka")
        compare(TS.bufferExtension("http://x/live"), "mka")
    }

    function test_behind_live_is_wall_time_minus_position() {
        // Capture began at t=0, it is now t=100s, the player sits at 40s
        // into the file: the listener is 60s behind the broadcast.
        compare(TS.behindLiveMs(0, 100000, 40000), 60000)
        compare(TS.behindLiveMs(0, 100000, 100000), 0)
        // Clock skew or a position event outrunning the wall clock must
        // read as live, never as negative time travel.
        compare(TS.behindLiveMs(0, 100000, 105000), 0)
    }

    function test_live_is_a_band_not_a_point() {
        verify(TS.isAtLiveEdge(0, 3000))
        verify(TS.isAtLiveEdge(3000, 3000))
        verify(!TS.isAtLiveEdge(3001, 3000))
    }

    function test_seeks_stay_inside_the_buffer() {
        // 100s captured, 3s tail guard: the reachable window is 0..97s.
        compare(TS.clampSeekMs(50000, 100000, 3000), 50000)
        compare(TS.clampSeekMs(-5000, 100000, 3000), 0)
        compare(TS.clampSeekMs(99000, 100000, 3000), 97000)
        // A buffer younger than the guard has nowhere safe to go yet.
        compare(TS.clampSeekMs(1000, 2000, 3000), 0)
    }

    function test_the_disk_preflight_charges_honest_rates() {
        // Plain compressed radio ≈2 MiB/min (the recorder's measured
        // estimate). A relay shell can hold FLAC — measured live at
        // ~8 MiB/min — and for an hour's window the flat rate used to
        // demand a quarter of what the arm was actually going to eat.
        compare(TS.bufferNeedKiB(60, false), 122880)
        compare(TS.bufferNeedKiB(60, true), 491520)
        compare(TS.bufferNeedKiB(240, true), 1966080)
        compare(TS.bufferNeedKiB(0, true), 8192)
    }

    function test_resume_lands_where_the_listener_stopped() {
        compare(TS.resumePositionMs(40000, 100000, 3000), 40000)
        // A pause that outlived the buffer clamps instead of erroring.
        compare(TS.resumePositionMs(150000, 100000, 3000), 97000)
    }

    function opts() {
        return {
            url: "http://s1.radio.ee/live.mp3?token=a&b=c",
            cfgPath: "/home/egon/.cache/onair/ts/url.cfg",
            outPath: "/home/egon/.cache/onair/ts/buffer.mp3",
            pidPath: "/home/egon/.cache/onair/ts/writer.pid",
            dirPath: "/home/egon/.cache/onair/ts",
            windowSec: 3600, needKiB: 122880, seq: 7
        }
    }

    function test_the_url_never_rides_the_writers_argv() {
        var c = TS.buildBufferCommands(opts())
        // The address appears ONLY in the config-file write; the long-lived
        // writer command must carry the file's path instead.
        verify(c.writeUrl.indexOf("live.mp3") !== -1)
        verify(c.run.indexOf("live.mp3?token") === -1)
        verify(c.run.indexOf("-K '/home/egon/.cache/onair/ts/url.cfg'") !== -1)
        verify(c.writeUrl.indexOf("umask 077") !== -1)
        // The config write is the FIRST touch on the directory — without
        // its own mkdir the very first arm on a machine failed before the
        // writer ever existed. The sweep takes fifteen-hour leftovers: no
        // writer runs that long, so none of them is a living session's.
        verify(c.writeUrl.indexOf("mkdir -p '/home/egon/.cache/onair/ts'") !== -1)
        verify(c.writeUrl.indexOf("-mmin +900 -delete") !== -1)
    }

    function test_the_writer_copies_flushes_and_caps() {
        var c = TS.buildBufferCommands(opts())
        verify(c.run.indexOf("-c copy") !== -1)
        verify(c.run.indexOf("-flush_packets 1") !== -1)
        verify(c.run.indexOf("-t 3600") !== -1)
        // Wall clock caps at window + 10% (>=300 s of grace).
        verify(c.run.indexOf("timeout --signal=INT --kill-after=30 3960") !== -1)
        verify(c.run.indexOf("--http0.9") !== -1)
        verify(c.run.indexOf("__TS_EXIT__") !== -1)
    }

    function test_other_ogg_streams_keep_their_packet_clocks() {
        const origin = "https://ogg.theradio.cc";
        const o = opts();
        for (const other of ["https://other.example/chain.ogg", "https://other.example/live.opus",
                             "https://other.example/live.flac", origin + "/live.m3u8", origin + "/show",
                             origin + ".example/", origin + ":8000/", origin + "/?alt=1",
                             origin + "/#other", "http://ogg.theradio.cc/"]) {
            o.url = other;
            o.outPath = "/tmp/buffer.ogg";
            verify(!TS.buildBufferCommands(o).run.includes("setts="), other);
        }
        o.url = origin;
        o.outPath = "/tmp/buffer.mka";
        verify(!TS.buildBufferCommands(o).run.includes("setts="));
    }

    function test_hostile_paths_stay_quoted() {
        var o = opts()
        o.dirPath = "/tmp/x'; rm -rf $HOME; echo '"
        o.outPath = o.dirPath + "/buffer.mp3"
        var c = TS.buildBufferCommands(o)
        // The quoter turns the embedded quote into the '\'' idiom — the
        // dollar and the rm stay literal text inside single quotes.
        verify(c.run.indexOf("'\\''") !== -1)
        verify(c.run.indexOf("rm -rf $HOME; echo") === -1
               || c.run.indexOf("'/tmp/x'\\''; rm -rf $HOME; echo '\\'''") !== -1)
    }

    function test_the_stop_takes_the_buffer_with_it() {
        var s = TS.buildStopCommand("/d/writer.pid", "/d/buffer.mp3", "/d/url.cfg", 9)
        verify(s.indexOf("kill -TERM") !== -1)
        verify(s.indexOf("rm -f '/d/buffer.mp3' '/d/writer.pid' '/d/url.cfg'") !== -1)
    }

    // The pid file names its owner now ("writer shell host", so the startup
    // sweep can tell a living writer from an orphan). The whole line fed to
    // kill is three numbers in one word and kills nothing — only the first
    // field is the writer.
    function test_the_stop_kills_the_first_field_of_the_pid_file() {
        var s = TS.buildStopCommand("/d/writer.pid", "/d/buffer.mp3", "/d/url.cfg", 9)
        verify(s.indexOf("read -r p _ < '/d/writer.pid' && [ \"/proc/$p/fd/3\" -ef /proc/self/fd/3 ] && kill -TERM \"$p\"") !== -1)
        verify(s.indexOf("$(cat '/d/writer.pid')") === -1)
    }

    // Measured 2026-09-23 on the bench: with the host killed, the writer's
    // shell sat under systemd --user and the chain copied a FLAC station at
    // ~128 KiB/s for as long as its hour cap allowed. Every writer gets a
    // guard beside it, and the pid file says whose it is.
    function test_every_writer_starts_its_guard_and_names_its_owner() {
        var o = opts()
        o.guardPath = "/opt/onair/tsguard.sh"
        var c = TS.buildBufferCommands(o)
        verify(c.run.indexOf("echo \"$pid $$ $PPID\" > '/home/egon/.cache/onair/ts/writer.pid'") !== -1)
        var guard = "bash '/opt/onair/tsguard.sh' watch \"$$\" \"$PPID\" \"$pid\" >/dev/null 2>&1 &"
        var at = c.run.indexOf(guard)
        verify(at !== -1)
        // Launched after the pid is known and before the shell parks on
        // wait — and with its output away from the host's pipe, or the run's
        // ack would wait on the guard's last tick.
        verify(at > c.run.indexOf("pid=$!"))
        verify(at < c.run.indexOf("wait $pid"))
    }

    function test_the_sweep_command_hands_the_guard_this_directory_and_the_age_line() {
        var s = TS.buildSweepCommand("/opt/onair/tsguard.sh", "/home/egon/.cache/p/onair-timeshift-3",
                                     1790000000.7, 12)
        verify(s.indexOf(": TS_SWEEP;") === 0)
        verify(s.indexOf("bash '/opt/onair/tsguard.sh' sweep '/home/egon/.cache/p/onair-timeshift-3' 1790000000") !== -1)
        verify(/#\s*12\s*$/.test(s))
        var h = TS.buildSweepCommand("/opt/onair/tsguard.sh", "/tmp/x'; rm -rf $HOME; echo '", 1, 1)
        verify(h.indexOf("'/tmp/x'\\''; rm -rf $HOME; echo '\\'''") !== -1)
    }

    // An HLS writer ends at a station that closed. The tap learns it from the
    // writer's config going, and ends the body as the direct player heard it end.
    function test_an_hls_tap_is_given_its_writers_config() {
        var c = TS.buildServeCommands({ bufPath: "/d/buffer-7.nut", srvPidPath: "/d/serve-7.pid",
                                        portPath: "/d/serve-7.port", scriptPath: "/opt/onair/relayserve.py",
                                        cfgPath: "/d/url-7.cfg", hls: true, seq: 7 })
        verify(c.run.indexOf("'/d/serve-7.port' hls --writer-config '/d/url-7.cfg' >") !== -1, c.run)
    }

    // The word that lets the tap take off the disk what the player has been sent.
    function test_a_tap_nobody_can_wind_back_is_told_so() {
        var c = TS.buildServeCommands({ bufPath: "/d/buffer-7.nut", srvPidPath: "/d/serve-7.pid",
                                        portPath: "/d/serve-7.port", scriptPath: "/opt/onair/relayserve.py",
                                        cfgPath: "/d/url-7.cfg", hls: true, forgets: true, seq: 7 })
        verify(c.run.indexOf("'/d/serve-7.port' hls-live --writer-config '/d/url-7.cfg' >") !== -1, c.run)
    }

    function test_the_tap_serves_raw_bytes_and_reports_the_kernels_port() {
        var c = TS.buildServeCommands({ bufPath: "/d/buffer-7.ogg",
                                        srvPidPath: "/d/serve-7.pid",
                                        portPath: "/d/serve-7.port",
                                        scriptPath: "/opt/onair/relayserve.py",
                                        seq: 7 })
        verify(c.run.indexOf(": TS_SRV;") === 0)
        // Raw bytes on purpose: a remuxer in this seat died at every Ogg
        // chain boundary a reconnecting upstream wrote (measured, Lapfox).
        // The tap gets the PORT FILE, never a port number — the kernel
        // picks at bind, so no fixed choice is left to collide.
        verify(c.run.indexOf("python3 '/opt/onair/relayserve.py' '/d/buffer-7.ogg' '/d/serve-7.port'") !== -1)
        verify(c.run.indexOf("echo $! > '/d/serve-7.pid'") !== -1)
        // A stale port file (this arm's own failed first launch) must not
        // fake an instant UP with a dead number in it.
        verify(c.run.indexOf("rm -f '/d/serve-7.port'; python3") !== -1)
        // The UP ack carries the number back; the old ss scan — which
        // matched ANY listener and answered UP with no ss at all — is gone.
        verify(c.run.indexOf("__TS_SRV_UP__ port=$p") !== -1)
        verify(c.run.indexOf("ss -ltnH") === -1)
        // The give-up road reaps the tap AND the port file it never wrote.
        verify(c.run.indexOf("rm -f '/d/serve-7.pid' '/d/serve-7.port'") !== -1)
        verify(c.run.indexOf("__TS_SRV_DOWN__") !== -1)
        verify(/#\s*7\s*$/.test(c.run))
    }

    // Python is ready in a tenth of a second, so a look every quarter second was
    // the longer half of the wait.
    function test_the_tap_port_is_looked_for_every_50_ms_for_ten_seconds() {
        var c = TS.buildServeCommands({ bufPath: "/d/b.ogg", srvPidPath: "/d/s.pid", portPath: "/d/s.port",
                                        scriptPath: "/opt/onair/relayserve.py", seq: 1 })
        verify(c.run.indexOf("while [ $i -lt 200 ]; do ") !== -1)
        verify(c.run.indexOf("i=$((i+1)); sleep 0.05; done; ") !== -1)
    }

    function test_a_relay_stop_reaps_the_tap_too() {
        var s = TS.buildStopCommand("/d/writer.pid", "/d/buffer-7.ogg", "/d/url.cfg", 9,
                                    "/d/serve-7.pid", "/d/serve-7.port")
        verify(s.indexOf("kill -TERM") !== -1)
        verify(s.indexOf("rm -f '/d/serve-7.pid' '/d/serve-7.port'") !== -1)
        verify(s.includes("'/d/serve-7.port.next'"), "Stop discards a pending FLAC format change")
        verify(s.indexOf("rm -f '/d/buffer-7.ogg' '/d/writer.pid' '/d/url.cfg'") !== -1)
        verify(s.indexOf("sleep 1; rm -f") < s.indexOf("'/d/buffer-7.ogg.head' '/d/buffer-7.ogg.head.tmp'"),
               "the note of where the song starts goes with the buffer, once the writer is gone")
    }

    function test_the_sleeve_stays_over_a_return_to_live() {
        verify(TS.sleeveKept(1000000, 1000000, true))
        verify(TS.sleeveKept(1000000, 1000000 + 14999, true))
    }

    function test_the_kept_sleeve_has_a_deadline_and_needs_a_listener() {
        // A station with no titles must not wear the old one for good.
        verify(!TS.sleeveKept(1000000, 1000000 + 15001, true))
        // No return was noted: an ordinary stop clears as it always did.
        verify(!TS.sleeveKept(0, 1000000, true))
        // The listener pressed stop on the way back.
        verify(!TS.sleeveKept(1000000, 1000500, false))
        // A clock that went backwards is no reason to keep anything.
        verify(!TS.sleeveKept(1000000, 999000, true))
        verify(!TS.sleeveKept(undefined, 1000, true))
    }

    function test_saved_radio_paradise_flac_reads_titles_from_the_same_mix() {
        var host = "https://stream.radioparadise.com/"
        for (var mount of ["flac", "mellow-flac", "rock-flac", "global-flac"]) {
            var url = host + mount
            compare(TS.titleRoad(0, false, url), "icy", url)
            compare(TS.radioParadiseTitleUrl(url), url + "m")
            compare(TS.radioParadiseTitleUrl(url + "m"), url + "m")
            compare(TS.titleRoad(0, true, url), "buffer")
        }
        compare(TS.radioParadiseTitleUrl("http://STREAM.radioparadise.com/flac"),
                "http://STREAM.radioparadise.com/flacm")
        for (var other of [host + "flac?listener=x", host + "flac?", host + "flac#here",
                           host + "other-flac", host + "FLAC", host + "flac/", host + "flacbg",
                           "https://elsewhere.example/flac", "https://stream.radioparadise.com.example/flac",
                           "https://stream.radioparadise.com:443/flac", "https://user@stream.radioparadise.com/flac"]) {
            compare(TS.titleRoad(0, false, other), "buffer", other)
            compare(TS.radioParadiseTitleUrl(other), "", other)
        }
        var tagged = host + "rock-flacm?listener=x"
        compare(TS.radioParadiseTitleUrl(tagged), tagged)
    }

    function test_titles_come_from_the_buffer_until_it_has_none_three_times() {
        compare(TS.titleRoad(0, false), "buffer")
        compare(TS.titleRoad(2, false), "buffer")
        compare(TS.titleRoad(3, false), "icy")
        compare(TS.titleRoad(4, false), "icy")
        compare(TS.titleRoad(100000, false), "icy")
        compare(TS.BUFFER_TITLE_MISSES, 3)
        // ICY said it has none: the buffer again, however often it was empty.
        compare(TS.titleRoad(3, true), "buffer")
        compare(TS.titleRoad(100000, true), "buffer")
        // Only a plain true is that answer.
        compare(TS.titleRoad(3, undefined), "icy")
        compare(TS.titleRoad(3, null), "icy")
        compare(TS.titleRoad(3, "yes"), "icy")
        // A count that is no count is no reason to open a connection.
        var junk = [undefined, null, NaN, "x", {}, [], -1];
        for (var i = 0; i < junk.length; i++) compare(TS.titleRoad(junk[i], false), "buffer", String(junk[i]))
    }

    // Measured 2026-11-12 on a Matroska buffer with a five-minute window:
    // 22 s into the capture the reader ran into the file's unfinished end
    // and the player gave its position as 300000 ms, the length the header
    // was written with.
    function test_the_end_of_a_single_file_is_where_the_reader_stood() {
        // The player's word, while it is a place inside what was captured.
        compare(TS.endPlaceMs(15000, 22166, 14200), 15000)
        compare(TS.endPlaceMs(0, 22166, 14200), 0)
        compare(TS.endPlaceMs(22166, 22166, 14200), 22166)
        compare(TS.endPlaceMs(97000, 200000, -1), 97000)
        // One millisecond past the capture it is no place any more.
        compare(TS.endPlaceMs(22167, 22166, 14200), 14200)
        compare(TS.endPlaceMs(300000, 22166, 14200), 14200)
        compare(TS.endPlaceMs(3600000, 22166, 0), 0)
        compare(TS.endPlaceMs(Number.MAX_VALUE, 22166, 14200), 14200)
        compare(TS.endPlaceMs(Infinity, 22166, 14200), 14200)
        // Nothing was seen of the reader either.
        compare(TS.endPlaceMs(300000, 22166, -1), -1)
        compare(TS.endPlaceMs(300000, 22166, -0.5), -1)
        // The last place seen is the engine's own, and is not judged again.
        compare(TS.endPlaceMs(300000, 22166, 25000), 25000)
    }

    function test_an_end_that_is_no_number_is_no_place() {
        var junk = [undefined, null, NaN, "15000", {}, [], -1, -0.001, true];
        for (var i = 0; i < junk.length; i++) {
            compare(TS.endPlaceMs(junk[i], 22166, 14200), 14200, "position " + String(junk[i]))
            compare(TS.endPlaceMs(300000, 22166, junk[i]), -1, "heard " + String(junk[i]))
            compare(TS.endPlaceMs(junk[i], 22166, junk[i]), -1, "both " + String(junk[i]))
        }
        compare(TS.endPlaceMs(300000, 22166, Infinity), -1)
        // A capture nobody can measure vouches for no position.
        var none = [undefined, null, NaN, "22166", -1];
        for (i = 0; i < none.length; i++) compare(TS.endPlaceMs(15000, none[i], 14200), 14200, "captured " + String(none[i]))
        compare(TS.endPlaceMs(), -1)
    }

    // Measured 2026-11-12: 14 s of play and a pause of four put the reader
    // 7.8 s behind the writer, and it met the file's unfinished end four
    // times in 21 s. From 10.4 s behind it played on without a break.
    function test_the_single_file_is_opened_a_safe_distance_behind_its_writer() {
        compare(TS.OPEN_GAP_MS, 12000)
        // The distance the sliding buffer opens short of its newest segment.
        compare(TS.OPEN_GAP_MS, SL.OPEN_GAP_MS)
        // The park of that pause, and the 18.2 s captured when Play came.
        compare(TS.openPlaceMs(11208, 18208, 12000), 6208)
        // A pause longer than the gap is resumed where it was pressed.
        compare(TS.openPlaceMs(11208, 44208, 12000), 11208)
        compare(TS.openPlaceMs(11208, 23208, 12000), 11208)
        compare(TS.openPlaceMs(11208, 23207, 12000), 11207)
        // A place the gap or more behind already is left alone.
        compare(TS.openPlaceMs(6208, 18208, 12000), 6208)
        compare(TS.openPlaceMs(6209, 18208, 12000), 6208)
        compare(TS.openPlaceMs(6207, 18208, 12000), 6207)
        compare(TS.openPlaceMs(96700, 200000, 12000), 96700)
    }

    function test_a_buffer_younger_than_the_gap_is_opened_at_its_start() {
        compare(TS.openPlaceMs(2000, 7000, 12000), 0)
        compare(TS.openPlaceMs(0, 5000, 12000), 0)
        compare(TS.openPlaceMs(2000, 11999, 12000), 0)
        compare(TS.openPlaceMs(2000, 12000, 12000), 0)
        compare(TS.openPlaceMs(2000, 12001, 12000), 1)
        compare(TS.openPlaceMs(2000, 0, 12000), 0)
        compare(TS.openPlaceMs(2000, -5000, 12000), 0)
    }

    function test_a_file_that_no_longer_grows_is_opened_where_it_was_asked() {
        // No writer, no unfinished end: the gap is nought.
        compare(TS.openPlaceMs(97000, 100000, 0), 97000)
        compare(TS.openPlaceMs(100000, 100000, 0), 100000)
        // Never past what was captured, all the same.
        compare(TS.openPlaceMs(150000, 100000, 0), 100000)
    }

    function test_an_open_with_nothing_to_measure_against_keeps_its_place() {
        var junk = [undefined, null, NaN, "18208", {}, [], Infinity, -Infinity];
        for (var i = 0; i < junk.length; i++) {
            compare(TS.openPlaceMs(11208, junk[i], 12000), 11208, "captured " + String(junk[i]))
            compare(TS.openPlaceMs(11208, 18208, junk[i]), 11208, "gap " + String(junk[i]))
            compare(TS.openPlaceMs(junk[i], 18208, 12000), 0, "place " + String(junk[i]))
            compare(TS.openPlaceMs(junk[i], junk[i], junk[i]), 0, "all " + String(junk[i]))
        }
        // A gap below nought would put the reader ahead of its writer.
        compare(TS.openPlaceMs(11208, 18208, -1), 11208)
        compare(TS.openPlaceMs(11208, 18208, -12000), 11208)
        compare(TS.openPlaceMs(11208, 5000, -1), 11208)
        // A place below nought is the file's start.
        compare(TS.openPlaceMs(-1, 18208, 12000), 0)
        compare(TS.openPlaceMs(-300, 44208, 12000), 0)
        compare(TS.openPlaceMs(), 0)
    }

    // ── The disk under the buffer ───────────────────────────────────────

    function test_a_measured_station_is_asked_for_what_it_writes() {
        // 192 kHz FLAC writes 36-40 MB a minute, five times the flat figure.
        compare(TS.bufferNeedKiB(60, true, 39000), 2340000)
        compare(TS.bufferNeedKiB(60, true, 0), 491520)
        compare(TS.bufferNeedKiB(60, true, undefined), 491520)
    }

    function test_no_buffer_starts_under_the_disks_floor() {
        compare(TS.LOW_DISK_KIB, 512000)
        compare(TS.preflightKiB(60, false), 512000)
        compare(TS.preflightKiB(60, true, 39000), 2340000)
    }

    function test_a_writers_rate_is_what_it_wrote_a_minute() {
        compare(TS.writtenKiBPerMinute(39000 * 1024 * 2, 120000), 39000)
        // Under a minute a server's opening burst would read as the rate.
        compare(TS.writtenKiBPerMinute(39000 * 1024, 59999), 0)
        compare(TS.writtenKiBPerMinute(0, 120000), 0)
        compare(TS.writtenKiBPerMinute(NaN, 120000), 0)
    }

    function test_the_preflight_counts_what_the_outgoing_buffer_gives_back() {
        var o = opts()
        o.retiring = ["/d/old's.ogg"]
        var run = TS.buildBufferCommands(o).run
        verify(run.indexOf("du -skc -- '/d/old'\\''s.ogg'") !== -1, run)
        o.retiring = []
        verify(TS.buildBufferCommands(o).run.indexOf("du -skc") === -1)
    }

    function test_the_guard_is_given_the_floor() {
        var o = opts()
        o.guardPath = "/ui/tsguard.sh"
        o.floorKiB = 512000
        var run = TS.buildBufferCommands(o).run
        verify(run.indexOf("watch \"$$\" \"$PPID\" \"$pid\" 5 '" + o.dirPath + "' 512000 '" + o.outPath + ".low'") !== -1, run)
        verify(run.indexOf("__TS_LOW_DISK__") !== -1)
        delete o.floorKiB
        verify(TS.buildBufferCommands(o).run.indexOf("__TS_LOW_DISK__") === -1)
    }
}

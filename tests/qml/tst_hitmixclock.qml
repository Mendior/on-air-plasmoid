// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui"

TestCase {
    name: "HitMixClock"
    readonly property string station: "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
    readonly property double opened: 1700000042000
    QtObject {
        id: host
        property string last: ""
        property int seq: 0
        function exec(cmd) { last = cmd.replace("; ", "; export LC_ALL=C LANGUAGE=C; "); }
        function nextSeq() { return ++seq; }
    }
    HitMixClock { id: clock; app: host }
    function init() { host.last = ""; clock.open("", "", opened); }

    function test_song_must_cover_the_entire_direct_player_start_window() {
        clock.open(station, "", opened);
        verify(clock.accept(host.last, "1700000000 1700000036 6", opened + 250));
        compare(clock.options(20000, opened + 20250), " --air-delay 5.250 49.500");
        compare(clock.options(0, opened + 20250), "");
        // A decoder which has stalled adds the stall to the actual lag.
        compare(clock.options(20000, opened + 24250), " --air-delay 9.250 53.500");
    }

    function test_buffer_uses_its_own_first_packet() {
        clock.open(station, "/tmp/buffer-9.mka", opened);
        verify(clock.accept(host.last, "1700000021.625 1700000021.625", opened + 800));
        compare(clock.options(20000, opened + 20250), " --air-delay 19.625 21.625");
    }

    function test_identified_native_segment_keeps_the_cover_through_the_song_ending() {
        clock.open(station, "", opened);
        verify(host.last.indexOf(" --native " + opened + " # ") >= 0);
        verify(clock.accept(host.last, "1700000001.5 1700000001.5", opened + 650));
        compare(clock.options(20000, opened + 20250), " --air-delay 39.750 41.750");
        verify(!clock.tap);
        clock.open(station, "", opened);
        verify(clock.accept(host.last, "1700000001 1700000005", opened + 500));
        compare(clock.options(5000, opened + 5200), "");
    }

    function test_a_four_minute_pause_still_dates_the_same_buffer() {
        clock.open(station, "/tmp/buffer-9.mka", opened);
        verify(clock.accept(host.last, "1700000021.625 1700000021.625", opened + 800));
        compare(clock.options(20000, opened + 260250), " --air-delay 259.625 261.625");
    }

    function test_previous_request_cannot_relabel_the_next_station_or_a_repeat_play() {
        clock.open(station, "/tmp/buffer-9.mka", opened);
        var old = host.last;
        clock.open(station, "/tmp/buffer-10.mka", opened + 50);
        verify(clock.accept(old, "1700000021 1700000021", opened + 100));
        compare(clock.options(1000, opened + 1200), "");
        clock.open("https://example.org/playlist.m3u8", "", opened + 1500);
        verify(clock.accept(host.last, "1700000021 1700000021", opened + 1600));
        compare(clock.options(1000, opened + 1700), "");
        verify(!clock.accept(": something else", "", opened + 1800));
    }

    function test_no_clock_from_a_spoofed_address_or_malformed_or_late_reply() {
        clock.open(station + "?other=1", "", opened);
        compare(host.last, "");
        clock.open(station, "", opened);
        verify(clock.accept(host.last, "1700000000 1700000036 0", opened + 200));
        compare(clock.options(20000, opened + 20250), "");
        clock.open(station, "", opened);
        verify(clock.accept(host.last, "1700000000 1700000036 6", opened + 60000));
        compare(clock.options(20000, opened + 60250), "");
    }

    // The title read carries this range in its name. Two reads of one playback differ by
    // milliseconds, and each difference was one more name for the panel's engines to keep.
    function test_one_playback_is_asked_about_in_the_same_words() {
        clock.open(station, "/tmp/buffer-9.mka", opened);
        verify(clock.accept(host.last, "1700000021.625 1700000021.625", opened + 800));
        var first = clock.options(20000, opened + 20250);
        compare(clock.options(25000, opened + 25262), first);
        compare(clock.options(30000, opened + 30180), first);
        verify(clock.options(30000, opened + 31250) !== first, "a stall of a second is news");
        clock.open(station, "/tmp/buffer-10.mka", opened);
        verify(clock.accept(host.last, "1700000021.625 1700000021.625", opened + 800));
        compare(clock.options(20000, opened + 20200), " --air-delay 19.575 21.575");
    }

    function test_redirected_station_and_one_unavailable_anchor() {
        clock.open(station.replace("https:", "http:"), "", opened);
        verify(host.last.indexOf(": HLS_CLOCK;") === 0);
        var first = host.last;
        verify(clock.accept(first, "", opened + 180));
        compare(clock.options(300, opened + 300), "");
        compare(host.last, first);
        compare(clock.options(2400, opened + 2400), "");
        verify(host.last !== first);
        verify(clock.accept(host.last, "1700000000 1700000036 6", opened + 2600));
        verify(clock.options(3000, opened + 3100).indexOf(" --air-delay ") === 0);
        var recovered = host.last;
        clock.options(6000, opened + 6200);
        compare(host.last, recovered);
    }
}

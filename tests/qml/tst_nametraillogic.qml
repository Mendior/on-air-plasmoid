// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui/NameTrailLogic.js" as NameTrailLogic

TestCase {
    name: "NameTrail"

    function test_a_repeat_confirms_the_song_without_moving_its_start() {
        const rows = []
        NameTrailLogic.remember(rows, 1000, "One\t", 60000, 1000)
        NameTrailLogic.remember(rows, 9000, "One\thttps://example.org/one.jpg", 60000, 9000)
        compare(rows.length, 1)
        compare(NameTrailLogic.atTime(rows, 999), null)
        compare(NameTrailLogic.atTime(rows, 1000), "One\thttps://example.org/one.jpg")
        compare(NameTrailLogic.latest(rows, 18999, 10000), "One\thttps://example.org/one.jpg")
        compare(NameTrailLogic.latest(rows, 19000, 10000), null)
        compare(NameTrailLogic.latest(rows, 8999, 10000), null)
    }

    function test_silence_has_a_start_and_a_missing_answer_does_not() {
        const rows = []
        compare(NameTrailLogic.atTime(rows, 0), null)
        NameTrailLogic.remember(rows, 0, "One\t", 600000, 1000)
        NameTrailLogic.remember(rows, 20000, "", 600000, 21000)
        NameTrailLogic.remember(rows, 21000, "", 600000, 22000)
        NameTrailLogic.remember(rows, 320000, null, 600000, 321000)
        compare(NameTrailLogic.atTime(rows, 19999), "One\t")
        compare(NameTrailLogic.atTime(rows, 20000), "")
        compare(NameTrailLogic.atTime(rows, 320000), "")
        compare(NameTrailLogic.latest(rows, 321000, 10000), null)
        compare(rows.length, 2)
    }

    function test_the_window_keeps_the_song_already_on_at_its_start() {
        const rows = []
        for (let i = 0; i <= 420; ++i)
            NameTrailLogic.remember(rows, i * 1000, "Track " + i, 600000, i * 1000)
        compare(rows.length, 400)
        compare(NameTrailLogic.atTime(rows, 20999), null)
        compare(NameTrailLogic.atTime(rows, 21000), "Track 21")
        NameTrailLogic.remember(rows, 430500, "After", 11000, 430500)
        compare(NameTrailLogic.atTime(rows, 419499), null)
        compare(NameTrailLogic.atTime(rows, 419500), "Track 419")
        compare(rows.length, 3)
    }

    function test_a_station_is_asked_no_faster_than_its_usual_step_or_ten_seconds() {
        const stream = "http://127.0.0.1/live"
        compare(NameTrailLogic.interval(false, false, false, stream), 10000)
        compare(NameTrailLogic.interval(false, true, true, stream), 10000)
        compare(NameTrailLogic.interval(false, true, false, stream + ".m3u8"), 22000)
        compare(NameTrailLogic.interval(true, false, false, stream), 30000)
        compare(NameTrailLogic.interval(true, true, false, stream), 60000)
    }

    function test_a_song_past_its_published_end_is_taken_down() {
        const rows = []
        const song = "__STATION_PLAYLIST__\nMeadows\tBirch\t1800000000"
        NameTrailLogic.remember(rows, 1000, song, 60000, 1799999999000)
        compare(NameTrailLogic.latest(rows, 1799999999999, 30000), song)
        compare(NameTrailLogic.latest(rows, 1800000000000, 30000), "")
        compare(NameTrailLogic.latest(rows, 1800000000000, 500), null)
        // A station that publishes no end keeps its song.
        const open = "__STATION_PLAYLIST__\nMeadows\tRowan"
        NameTrailLogic.remember(rows, 2000, open, 60000, 1800000000000)
        compare(NameTrailLogic.latest(rows, 1800000000000, 500), open)
    }

    // The rows run on the buffer's clock, the published end on the wall clock.
    readonly property double wall: 1800000000000
    function listed(title, leftMs) {
        const end = leftMs === undefined ? "" : "\t" + (wall + leftMs) / 1000
        return "__STATION_PLAYLIST__\nMeadows\t" + title + end
    }

    function test_a_song_in_the_buffer_ends_at_its_published_end() {
        const rows = []
        const song = listed("Willow", 50000)
        NameTrailLogic.remember(rows, 20000, song, 600000, wall)
        compare(NameTrailLogic.atTime(rows, 69999), song)
        compare(NameTrailLogic.atTime(rows, 70000), "")
        compare(NameTrailLogic.ended(rows, 69999), false)
        compare(NameTrailLogic.ended(rows, 70000), true)
        compare(NameTrailLogic.ended(rows, 19999), false)
        // The break before the next song has no name either.
        const next = listed("Birch", 300000)
        NameTrailLogic.remember(rows, 90000, next, 600000, wall + 70000)
        compare(NameTrailLogic.atTime(rows, 89999), "")
        compare(NameTrailLogic.atTime(rows, 90000), next)
    }

    function test_the_next_song_wins_over_a_later_end() {
        const rows = []
        NameTrailLogic.remember(rows, 20000, listed("Willow", 50000), 600000, wall)
        const next = listed("Birch", 300000)
        NameTrailLogic.remember(rows, 60000, next, 600000, wall + 40000)
        compare(NameTrailLogic.atTime(rows, 60000), next)
        compare(NameTrailLogic.atTime(rows, 70000), next)
    }

    function test_a_repeat_brings_the_end_up_to_date() {
        const rows = []
        NameTrailLogic.remember(rows, 20000, listed("Willow", 50000), 600000, wall)
        const later = listed("Willow", 80000)
        NameTrailLogic.remember(rows, 50000, later, 600000, wall + 30000)
        compare(rows.length, 1)
        compare(NameTrailLogic.atTime(rows, 99999), later)
        compare(NameTrailLogic.atTime(rows, 100000), "")
        // A writer that slept moves the two clocks apart. The newest answer dates the end.
        NameTrailLogic.remember(rows, 60000, later, 600000, wall + 45000)
        compare(NameTrailLogic.atTime(rows, 94999), later)
        compare(NameTrailLogic.atTime(rows, 95000), "")
        // The station may stop publishing an end.
        const open = listed("Willow")
        NameTrailLogic.remember(rows, 70000, open, 600000, wall + 50000)
        compare(NameTrailLogic.atTime(rows, 500000), open)
    }

    function test_a_repeat_that_arrives_after_the_end_keeps_the_song_ended() {
        const rows = [], song = listed("Willow", 50000)
        NameTrailLogic.remember(rows, 20000, song, 600000, wall)
        NameTrailLogic.remember(rows, 70200, song, 600000, wall + 50200)
        compare(NameTrailLogic.atTime(rows, 69999), song)
        compare(NameTrailLogic.atTime(rows, 70200), "")
    }

    function test_an_earlier_song_does_not_come_back_when_the_next_one_ends_first_data() {
        return [
            { tag: "published end", text: listed("Willow", 280000) },
            { tag: "no end", text: "Meadows - Willow\t" }
        ]
    }
    function test_an_earlier_song_does_not_come_back_when_the_next_one_ends_first(data) {
        const rows = []
        NameTrailLogic.remember(rows, 20000, data.text, 600000, wall)
        const next = listed("Birch", 70000)
        NameTrailLogic.remember(rows, 60000, next, 600000, wall + 40000)
        compare(NameTrailLogic.atTime(rows, 89999), next)
        compare(NameTrailLogic.atTime(rows, 90000), "")
    }

    function test_no_usable_end_leaves_the_song_up_data() {
        return [
            { tag: "none published", text: listed("Willow") },
            { tag: "over before the row starts", text: listed("Willow", -1000) },
            { tag: "over as the row starts", text: listed("Willow", 0) },
            { tag: "unreadable", text: "__STATION_PLAYLIST__\nMeadows\tWillow\tsoon" },
            { tag: "stream title", text: "Meadows - Willow\t" }
        ]
    }
    function test_no_usable_end_leaves_the_song_up(data) {
        const rows = []
        NameTrailLogic.remember(rows, 20000, data.text, 600000, wall)
        compare(NameTrailLogic.atTime(rows, 500000), data.text)
    }

    function test_an_ended_song_stays_ended_when_the_window_passes_its_end() {
        const rows = []
        NameTrailLogic.remember(rows, 1000, listed("Willow", 5000), 60000, wall)
        NameTrailLogic.remember(rows, 100000, null, 60000, wall + 99000)
        compare(rows[0].at, 40000)
        compare(NameTrailLogic.atTime(rows, 39999), null)
        compare(NameTrailLogic.atTime(rows, 40000), "")
    }

    function test_the_longest_list_keeps_each_songs_end() {
        const rows = []
        for (let i = 0; i <= 420; ++i)
            NameTrailLogic.remember(rows, i * 1000, listed("Track " + i, i * 1000 + 1000), 600000, wall + i * 1000)
        compare(rows.length, 400)
        compare(NameTrailLogic.atTime(rows, 420999), listed("Track 420", 421000))
        compare(NameTrailLogic.atTime(rows, 421000), "")
    }

    function test_a_broken_clock_does_not_replace_a_good_name() {
        const rows = []
        NameTrailLogic.remember(rows, 1000, "One", 60000, 1000)
        for (const at of [-1, NaN, Infinity])
            NameTrailLogic.remember(rows, at, "Two", 60000, 2000)
        compare(NameTrailLogic.latest(rows, 3000, 10000), "One")
        compare(NameTrailLogic.skipped(1000, 11050, 10000), 0)
        compare(NameTrailLogic.skipped(1000, 21000, 10000), 0)
        compare(NameTrailLogic.skipped(1000, 21001, 10000), 10001)
        compare(NameTrailLogic.skipped(31000, 1000, 10000), -40000)
        compare(NameTrailLogic.skipped(1000, 3611000, 10000), 3600000)
    }

    function test_an_empty_playlist_is_different_from_a_missing_playlist() {
        compare(NameTrailLogic.title("__STATION_PLAYLIST__"), "")
        compare(NameTrailLogic.title("__STATION_PLAYLIST_UNAVAILABLE__"), null)
        compare(NameTrailLogic.title("__ICY_CLEAR__"), "")
        compare(NameTrailLogic.title(""), null)
        const track = NameTrailLogic.recordingTrack("__STATION_PLAYLIST__\nBand\tOne - Two", "Radio")
        compare(track.artist, "Band")
        compare(track.title, "One - Two")
    }
}

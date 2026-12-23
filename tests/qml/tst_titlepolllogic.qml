// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// When a live stream's song name is asked for: once at the source's first
// sound, and what the answers without a name cost the station.
import QtQuick
import QtTest

import "../../package/contents/ui/TitlePollLogic.js" as TPL

TestCase {
    name: "TitlePollLogic"

    function test_one_question_whichever_comes_first() {
        const clockFirst = TPL.fresh(1000)
        compare(TPL.step(clockFirst, false), "first")
        compare(TPL.step(clockFirst, false), "", "every step of the clock asks")
        compare(TPL.step(clockFirst, true), "filled", "the buffer filling later asks a second time")
        compare(TPL.step(clockFirst, false), "")

        const filledFirst = TPL.fresh(1000)
        compare(TPL.step(filledFirst, true), "first")
        compare(TPL.step(filledFirst, false), "")
    }

    function test_a_refill_after_a_stall_asks_again() {
        const s = TPL.fresh(0)
        TPL.step(s, false)
        TPL.step(s, true)
        compare(TPL.step(s, true), "again")
    }

    function empty(more) {
        return Object.assign({bare: true, ageMs: 60000, empties: 0, fromBuffer: false, misses: 0}, more)
    }

    function test_six_empty_answers_write_a_station_off() {
        compare(TPL.blank(empty({empties: 4})), {empties: 5, pin: false, retryMs: 2000})
        compare(TPL.blank(empty({empties: 5})), {empties: 6, pin: true, retryMs: 0})
    }

    function test_the_first_seconds_count_against_nobody() {
        for (const fromBuffer of [false, true]) {
            const early = TPL.blank(empty({ageMs: 5999, empties: 5, fromBuffer: fromBuffer, misses: 1}))
            compare(early.pin, false)
            compare(early.empties, 5)
            verify(early.retryMs > 0, "nobody asks again")
        }
        compare(TPL.blank(empty({ageMs: 6000, empties: 5})).pin, true)
    }

    function test_the_buffer_file_is_tried_again_soon_and_the_station_later() {
        compare(TPL.blank(empty({ageMs: 0, fromBuffer: true, misses: 1})).retryMs, 500)
        // The third miss hands the question to ICY; that one goes out as soon.
        compare(TPL.blank(empty({ageMs: 0, fromBuffer: true, misses: 3})).retryMs, 500)
        compare(TPL.blank(empty({ageMs: 0, fromBuffer: true, misses: 4})).retryMs, 2000)
        compare(TPL.blank(empty({ageMs: 0})).retryMs, 2000)
    }

    function test_a_change_of_road_keeps_the_readers_already_out() {
        // Asked at generation 3, then the direct stream is let go and the tap taken.
        const atRelease = TPL.routeFrom(-1, 3, true)
        const atTap = TPL.routeFrom(atRelease, 4, true)
        compare(atTap, 3)
        compare(TPL.answers(3, 5, atTap, true), true)
        compare(TPL.answers(3, 5, atTap, false), false, "another station took the old one's name")
        compare(TPL.answers(2, 5, atTap, true), false)
    }

    function test_a_new_station_ends_the_run() {
        compare(TPL.routeFrom(3, 5, false), -1)
        compare(TPL.answers(3, 6, -1, true), false)
        compare(TPL.answers(6, 6, -1, false), true)
    }

    function test_a_name_on_screen_leaves_the_next_question_to_the_poll() {
        compare(TPL.blank(empty({bare: false, empties: 3})), {empties: 3, pin: false, retryMs: 0})
        // Except the buffer's first misses: the name kept over a change of road
        // must not hold the ICY question back for three polls.
        compare(TPL.blank(empty({bare: false, fromBuffer: true, misses: 2})).retryMs, 500)
    }
}

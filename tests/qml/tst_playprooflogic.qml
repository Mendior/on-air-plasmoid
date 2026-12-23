// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// How long a station has been heard: two seconds make it a playing station,
// ten unbroken seconds end an outage.
import QtQuick
import QtTest

import "../../package/contents/ui/PlayProofLogic.js" as PPL

TestCase {
    name: "PlayProofLogic"

    // Quarter-second steps of clock and wall time together; returns the marks crossed.
    function play(run, clock, ms) {
        const marks = []
        for (let t = 0; t < ms; t += 250) {
            clock.wall += 250
            clock.pos += 250
            const crossed = PPL.step(run, clock.pos, clock.wall)
            if (crossed.heard) marks.push("heard " + (t + 250))
            if (crossed.steady) marks.push("steady " + (t + 250))
        }
        return marks
    }

    function start(run) {
        const clock = {pos: 40, wall: 100000}
        PPL.step(run, clock.pos, clock.wall)
        return clock
    }

    function test_two_seconds_then_ten() {
        const run = PPL.fresh()
        compare(play(run, start(run), 30000), ["heard 2000", "steady 10000"])
    }

    function test_a_gap_breaks_the_run_but_keeps_what_was_heard() {
        const run = PPL.fresh()
        const clock = start(run)
        compare(play(run, clock, 9000), ["heard 2000"])
        clock.wall += 5000                                // the decoder sat still
        compare(play(run, clock, 9000), [])
        compare(play(run, clock, 1250), ["steady 1250"])  // the first step back only starts the run
    }

    function test_a_new_run_after_a_break_ends_the_next_outage_too() {
        const run = PPL.fresh()
        const clock = start(run)
        play(run, clock, 11000)
        PPL.broke(run)
        compare(play(run, clock, 10500), ["steady 10250"])
    }

    function test_a_frozen_clock_is_not_audio() {
        const run = PPL.fresh()
        const clock = start(run)
        play(run, clock, 9000)
        for (let t = 0; t < 5000; t += 250) PPL.step(run, clock.pos, clock.wall += 250)
        compare(play(run, clock, 1500), [], "five frozen seconds were counted")
    }

    function test_a_jump_counts_for_the_time_it_took() {
        const run = PPL.fresh()
        const clock = start(run)
        clock.pos += 60000                                // a stream's own timestamps leap
        clock.wall += 100
        compare(PPL.step(run, clock.pos, clock.wall), {heard: false, steady: false})
    }

    function test_the_clock_going_back_starts_over() {
        const run = PPL.fresh()
        const clock = start(run)
        play(run, clock, 9000)
        clock.pos = 100
        compare(play(run, clock, 9000), [])
    }

    function test_no_position_is_no_audio() {
        const run = PPL.fresh()
        compare(PPL.step(run, 0, 1000), {heard: false, steady: false})
        compare(PPL.step(run, NaN, 2000), {heard: false, steady: false})
        compare(run.total, 0)
    }
}

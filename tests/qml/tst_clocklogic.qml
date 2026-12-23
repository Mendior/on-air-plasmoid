// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The rules of the wake-up and recording clocks. tests/test_clock_boxes.py
// drives the boxes themselves.
import QtTest
import "../../package/contents/ui/ClockLogic.js" as ClockLogic

TestCase {
    name: "ClockLogic"

    function test_a_time_of_the_clock_stays() {
        compare(ClockLogic.typed(58, 3, 30, 0, 59), { value: 58, kept: 58, refused: false })
        compare(ClockLogic.typed(0, 2, 30, 0, 59), { value: 0, kept: 0, refused: false })
        compare(ClockLogic.typed(23, 3, 7, 0, 23), { value: 23, kept: 23, refused: false })
    }
    // The first digit of a number that turns out wrong is not the time.
    function test_one_digit_is_not_yet_a_time_to_go_back_to() {
        compare(ClockLogic.typed(7, 1, 30, 0, 59), { value: 7, kept: 30, refused: false })
    }
    function test_a_number_that_is_no_time_goes_back_data() {
        return [{ tag: "hour 24", n: 24, to: 23 }, { tag: "hour 75", n: 75, to: 23 },
                { tag: "minute 60", n: 60, to: 59 }, { tag: "minute 99", n: 99, to: 59 },
                { tag: "empty", n: NaN, to: 59 }]
    }
    function test_a_number_that_is_no_time_goes_back(data) {
        compare(ClockLogic.typed(data.n, 3, 7, 0, data.to), { value: 7, kept: 7, refused: true })
    }

    function test_a_minute_step_lands_on_the_fives_data() {
        // before, where Qt put it, wrap, where it must be
        return [
            { tag: "30 up", before: 30, raw: 35, wrap: true, want: 35 },
            { tag: "30 down", before: 30, raw: 25, wrap: true, want: 25 },
            { tag: "53 up", before: 53, raw: 58, wrap: true, want: 55 },
            { tag: "53 down", before: 53, raw: 48, wrap: true, want: 50 },
            { tag: "55 up, round", before: 55, raw: 0, wrap: true, want: 0 },
            { tag: "58 up, round", before: 58, raw: 0, wrap: true, want: 0 },
            { tag: "0 down, round", before: 0, raw: 59, wrap: true, want: 55 },
            { tag: "3 down, round", before: 3, raw: 59, wrap: true, want: 0 },
            { tag: "5 down", before: 5, raw: 0, wrap: true, want: 0 },
            { tag: "54 up", before: 54, raw: 59, wrap: true, want: 55 },
            { tag: "55 up, at the end", before: 55, raw: 59, wrap: false, want: 55 },
            { tag: "58 up, at the end", before: 58, raw: 59, wrap: false, want: 58 },
            { tag: "58 down", before: 58, raw: 53, wrap: false, want: 55 },
            { tag: "4 down, cut", before: 4, raw: 0, wrap: false, want: 0 },
            { tag: "2 down, cut", before: 2, raw: 0, wrap: false, want: 0 }
        ]
    }
    function test_a_minute_step_lands_on_the_fives(data) {
        compare(ClockLogic.turn(data.before, data.raw, 0, 5, 0, 59, data.wrap),
                { value: data.want, turned: 0 })
    }
    // Nothing moved is nothing to step, at the ends too.
    function test_a_dial_that_did_not_move_stays_data() {
        return [{ tag: "middle", at: 55 }, { tag: "bottom", at: 0 }, { tag: "top", at: 59 }]
    }
    function test_a_dial_that_did_not_move_stays(data) {
        compare(ClockLogic.turn(data.at, data.at, 0, 5, 0, 59, true), { value: data.at, turned: 0 })
    }
    function test_an_hour_step_is_one_hour() {
        compare(ClockLogic.turn(9, 10, 0, 1, 0, 23, true).value, 10)
        compare(ClockLogic.turn(23, 0, 0, 1, 0, 23, true).value, 0)
        compare(ClockLogic.turn(0, 23, 0, 1, 0, 23, true).value, 23)
    }
    // Slices of a notch wait for each other; turning back takes them back.
    function test_slices_add_up_to_a_notch() {
        let turned = 0
        for (let i = 0; i < 4; i++) {
            const slice = ClockLogic.turn(30, 31, turned, 5, 0, 59, false)
            compare(slice.value, 30)
            turned = slice.turned
        }
        compare(ClockLogic.turn(30, 31, turned, 5, 0, 59, false), { value: 35, turned: 0 })
        compare(ClockLogic.turn(30, 29, turned, 5, 0, 59, false), { value: 30, turned: 3 })
    }
}

// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui/SeqLogic.js" as SeqLogic

TestCase {
    name: "SeqLogic"

    function test_the_number_comes_round_after_sixty_four() {
        var n = 0, seen = ({}), first = []
        for (var i = 0; i < 200; i++) {
            n = SeqLogic.next(n)
            if (i < 3) first.push(n)
            seen[n] = true
            verify(n >= 1 && n <= 64, "out of the ring: " + n)
        }
        compare(first.join(), "1,2,3")
        compare(Object.keys(seen).length, 64)
        compare(SeqLogic.next(63), 64)
        compare(SeqLogic.next(64), 1)
    }

    // Zero stands for "none" where a number is waited for, so the ring never hands it out.
    function test_no_number_is_zero() {
        for (var n = 0; n <= 64; n++) verify(SeqLogic.next(n) !== 0, "after " + n)
    }

    function test_the_one_left_out_is_skipped() {
        compare(SeqLogic.next(4, 5), 6)
        compare(SeqLogic.next(63, 64), 1)
        compare(SeqLogic.next(64, 1), 2)
        compare(SeqLogic.next(4, 4), 5)
        compare(SeqLogic.next(4, 0), 5)
    }

    function test_a_measured_value_holds_while_the_fresh_one_is_near() {
        compare(SeqLogic.steady(100.5, 100.6, 0.25), 100.5)
        compare(SeqLogic.steady(100.5, 100.4, 0.25), 100.5)
        compare(SeqLogic.steady(100.5, 100.75, 0.25), 100.75)
        compare(SeqLogic.steady(100.5, 99, 0.25), 99)
        // Nothing kept yet: any clock reading is far from zero.
        compare(SeqLogic.steady(0, 1784000000.5, 0.25), 1784000000.5)
    }
}

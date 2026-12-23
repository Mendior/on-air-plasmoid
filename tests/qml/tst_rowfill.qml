// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// A long list goes into a model a piece at a time, so the settings pages open
// at once. Whoever needs all of it asks for the rest first.
import QtQuick
import QtTest

import "../../package/contents/ui" as ARP

TestCase {
    id: tc
    name: "RowFill"

    property var got: []
    ARP.RowFill { id: rows; piece: 10 }

    function numbers(n) { return Array.from({ length: n }, (_, i) => i) }
    function put(n) { got.push(n) }
    function init() {
        rows.finish()
        got = []
    }

    function test_a_short_list_goes_in_at_once() {
        rows.fill(numbers(10), put)
        compare(got.length, 10)
        verify(!rows.running, "a timer for nothing")
    }

    function test_a_long_list_goes_in_piece_by_piece_and_in_order() {
        rows.fill(numbers(35), put)
        compare(got.length, 10, "the first piece is there at once")
        verify(rows.running)
        tryVerify(() => !rows.running)
        compare(got.join(), numbers(35).join())
    }

    function test_the_rest_can_be_asked_for_at_once() {
        rows.fill(numbers(35), put)
        rows.finish()
        compare(got.join(), numbers(35).join())
        verify(!rows.running)
        wait(30)
        compare(got.length, 35, "a row went in twice")
        rows.finish()
        compare(got.length, 35)
    }

    function test_an_empty_list_is_nothing_to_do() {
        rows.fill([], put)
        compare(got.length, 0)
        verify(!rows.running)
    }
}

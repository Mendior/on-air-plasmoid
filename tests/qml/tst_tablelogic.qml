// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// Dropping a key from a table by building the table again.
import QtTest
import "../../package/contents/ui/TableLogic.js" as TableLogic

TestCase {
    name: "TableLogic"

    function test_the_key_is_gone_and_the_rest_stay_in_order() {
        var kept = TableLogic.without({ "https://a.example/": 1, "https://b.example/": 2, c: 3 }, "https://b.example/")
        compare(Object.keys(kept), ["https://a.example/", "c"])
        compare([kept["https://a.example/"], kept.c], [1, 3])
    }

    function test_the_table_handed_in_is_left_as_it_was() {
        var row = { v: 2 }
        var table = { a: 1, b: row }
        var kept = TableLogic.without(table, "a")
        verify(kept !== table)
        compare(Object.keys(table), ["a", "b"])
        verify(kept.b === row, "the rows move over, they are not copied")
    }

    function test_the_last_key_leaves_an_empty_table() {
        compare(Object.keys(TableLogic.without({ a: 0 }, "a")), [])
    }

    function test_a_key_that_is_not_there_gives_the_same_table_back() {
        var table = { a: 1 }, empty = {}
        verify(TableLogic.without(table, "b") === table)
        verify(TableLogic.without(table, "") === table)
        verify(TableLogic.without(empty, "a") === empty)
        // Only the prototype has this one: there is no row to drop.
        verify(TableLogic.without(table, "toString") === table)
    }

    // A row holding nothing is still a row.
    function test_a_key_holding_undefined_is_dropped() {
        compare(Object.keys(TableLogic.without({ a: undefined, b: 2 }, "a")), ["b"])
    }

    function test_a_number_names_the_row_its_text_does() {
        compare(Object.keys(TableLogic.without({ "7": 1, b: 2 }, 7)), ["b"])
    }
}

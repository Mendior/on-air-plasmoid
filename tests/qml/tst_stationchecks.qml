// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The check of the search results' addresses, on a list that counts how
// often it is read: when a pass asks for another one, and what a row keeps
// when its address is exchanged for its other one.
import QtQuick
import QtTest

import "../../package/contents/ui" as Ui

TestCase {
    id: tc
    name: "StationChecks"

    property var knocks: []
    function _armXhrTimeout() { return null }
    function _clearXhrTimeout() {}

    // What the check uses of a ListModel, with every read counted.
    function shelf(rows) {
        const list = {
            count: rows.length, reads: 0,
            get: function(i) { list.reads++; return rows[i] },
            setProperty: function(i, role, value) { rows[i][role] = value },
            remove: function(i) { rows.splice(i, 1); list.count = rows.length }
        }
        return list
    }

    Component {
        id: checksComp
        Ui.StationAvailability {
            timerOwner: tc
            addressRole: "url"
            fallbackRole: "rawUrl"
            makeRequest: () => ({DONE: 4, HEADERS_RECEIVED: 2, open: function(method, url) { this.url = url },
                setRequestHeader: function() {}, send: function() { tc.knocks.push(this.url) }})
        }
    }

    // The list is handed over after the check exists: given along at its
    // creation it would arrive as a copy, and the rows read here would not
    // be the ones the check writes to.
    function checksOn(list, verdicts) {
        knocks = []
        const now = Date.now(), book = {}
        for (const url in verdicts) book[url] = {v: verdicts[url], t: now}
        const checks = createTemporaryObject(checksComp, tc, {model: null, verdicts: book})
        checks.model = list
        return checks
    }

    // A row the listener's preview gave up on keeps its mark although its
    // headers answer. Nothing is left to learn about it, so the list must be
    // left alone until something else changes.
    function test_a_row_that_keeps_its_mark_does_not_keep_the_check_running() {
        const rows = [{url: "https://example.org/quiet", rawUrl: "", alive: 0},
                      {url: "https://example.org/plays", rawUrl: "", alive: -1}]
        const list = shelf(rows)
        const checks = checksOn(list, {"https://example.org/quiet": 1, "https://example.org/plays": 1})
        checks.check()
        wait(50)
        compare(rows[0].alive, 0)
        compare(rows[1].alive, 1)
        const read = list.reads
        verify(read > 0)
        wait(150)
        compare(list.reads, read, "the list was read again and again with nothing left to learn")
        compare(knocks, [])
    }

    // The mark is about the address the listener tried. When that mount is
    // found missing and the row gets its other address, nobody has tried
    // that one yet.
    function test_the_other_address_of_a_missing_mount_starts_unjudged() {
        const gone = "https://example.org/gone", other = "https://example.org/other"
        const rows = [{url: gone, rawUrl: other, alive: 0}], verdicts = {}
        verdicts[gone] = 0
        verdicts[other] = 1
        const checks = checksOn(shelf(rows), verdicts)
        checks.check()
        compare(rows[0].url, other)
        compare(rows[0].alive, -1, "the address nobody has tried took over the mark of the one that failed")
        tryVerify(() => rows[0].alive === 1)
        compare(knocks, [])
    }

    // What makes another pass necessary: an exchanged address has to be
    // looked at, and a removed row lets the next one into view.
    function test_an_exchanged_address_is_checked_in_the_next_pass() {
        const gone = "https://example.org/gone", other = "https://example.org/other"
        const rows = [{url: gone, rawUrl: other, alive: -1}], verdicts = {}
        verdicts[gone] = 0
        const checks = checksOn(shelf(rows), verdicts)
        checks.check()
        compare(rows[0].url, other)
        compare(knocks, [])
        tryVerify(() => knocks.length === 1)
        compare(knocks, [other])
    }
}

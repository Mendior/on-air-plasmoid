// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The requests a settings page still has out, given up when it closes.
import QtQuick
import QtTest

import "../../package/contents/ui/OpenRequests.js" as OpenRequests

TestCase {
    name: "OpenRequests"

    // A request that says what was done to it, and runs its handler on abort
    // the way XMLHttpRequest does.
    function request(log, name, broken) {
        return {
            onreadystatechange: function() { log.push(name + " answered") },
            abort: function() {
                if (broken) throw new Error("cannot abort")
                log.push(name + " aborted")
                this.onreadystatechange()
            }
        }
    }

    function test_closing_gives_up_what_is_out_without_running_its_handler() {
        var open = [], log = []
        var first = request(log, "first"), second = request(log, "second")
        OpenRequests.add(open, first, "timer 1")
        OpenRequests.add(open, second, "timer 2")
        OpenRequests.close(open)
        compare(log.join(", "), "first aborted, second aborted")
        compare(open.length, 0)
        first.onreadystatechange()
        compare(log.length, 2, "a handler was left on a request given up")
    }

    function test_an_answered_request_is_left_alone() {
        var open = [], log = []
        OpenRequests.add(open, request(log, "first"), "timer 1")
        OpenRequests.add(open, request(log, "second"), "timer 2")
        OpenRequests.drop(open, "timer 1")
        OpenRequests.drop(open, "a timer never added")
        OpenRequests.close(open)
        compare(log.join(", "), "second aborted")
    }

    function test_one_request_that_will_not_stop_leaves_the_rest_given_up() {
        var open = [], log = []
        OpenRequests.add(open, request(log, "first", true), "timer 1")
        OpenRequests.add(open, request(log, "second"), "timer 2")
        OpenRequests.close(open)
        compare(log.join(", "), "second aborted")
    }
}

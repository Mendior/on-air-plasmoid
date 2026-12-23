// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The one book of logo addresses that failed, as the rows use it.
import QtQuick
import QtTest

import "../../package/contents/ui"

TestCase {
    name: "LogoBook"

    LogoBook { id: book }

    function init() {
        book.online = true
        book.failures = ({})
    }

    function test_failures_heard_in_one_turn_all_rest() {
        book.failed("http://a.example/x")
        book.failed("http://b.example/y")
        compare(book.usable("http://a.example/x"), "http://a.example/x", "written while the Image was still reporting")
        tryCompare(book, "_heard", [])
        compare(book.usable("http://a.example/x"), "")
        compare(book.usable("http://b.example/y"), "")
    }

    function test_the_network_coming_back_lets_every_logo_be_asked() {
        book.failed("http://a.example/x")
        tryCompare(book, "_heard", [])
        book.online = false
        compare(book.usable("http://a.example/x"), "")
        book.online = true
        compare(book.usable("http://a.example/x"), "http://a.example/x")
    }

    function test_a_press_forgives_its_own_logo_only() {
        book.failed("http://a.example/x")
        book.failed("http://b.example/y")
        tryCompare(book, "_heard", [])
        book.forgive("http://a.example/x")
        compare(book.usable("http://a.example/x"), "http://a.example/x")
        compare(book.usable("http://b.example/y"), "")
    }

    function test_nothing_is_asked_of_an_empty_address() {
        compare(book.usable(""), "")
        compare(book.usable(undefined), "")
    }
}

// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui/StationHealth.js" as Health

TestCase {
    name: "StationHealth"

    readonly property double day: 86400000
    readonly property double start: Date.UTC(2026, 8, 1, 23, 59)
    readonly property string first: Qt.md5("first")
    readonly property string second: Qt.md5("second")

    function test_midnight_and_retries_do_not_count_as_another_day() {
        let data = Health.record("", first, start)
        const once = data
        for (const delay of [0, 30000, 120000, day - 1]) {
            data = Health.record(data, first, start + delay)
            verify(!Health.recurring(data, first, start + delay))
        }
        compare(data, once)
        verify(!Health.recurring(data, first, start + day))
        data = Health.record(data, first, start + day)
        verify(Health.recurring(data, first, start + day))
    }

    function test_old_failures_expire_even_without_more_requests() {
        let data = Health.record("{}", first, start)
        data = Health.record(data, first, start + 5 * day)
        verify(Health.recurring(data, first, start + 30 * day - 1))
        verify(!Health.recurring(data, first, start + 30 * day))
        data = Health.record(data, first, start + 30 * day)
        verify(Health.recurring(data, first, start + 30 * day))
        data = Health.record(data, second, start + 61 * day)
        verify(!data.includes(first))
    }

    function test_success_clears_only_the_station_that_played() {
        let data = "{}"
        for (const t of [start, start + day]) {
            data = Health.record(data, first, t)
            data = Health.record(data, second, t)
        }
        data = Health.clear(data, first)
        verify(!data.includes(first))
        verify(Health.recurring(data, second, start + day))
        data = Health.record(data, first, start + 2 * day)
        verify(!Health.recurring(data, first, start + 2 * day))
    }

    function test_future_failures_do_not_count_after_a_clock_change() {
        let data = Health.record("{}", first, start + day)
        data = Health.record(data, first, start + 2 * day)
        verify(!Health.recurring(data, first, start + day))
        data = Health.record(data, first, start)
        verify(!Health.recurring(data, first, start + 2 * day))
        for (const bad of [0, -4, NaN, Infinity, "1234", null]) {
            verify(!Health.recurring(data, first, bad))
            compare(Health.record(data, first, bad), data)
        }
    }

    function test_only_digests_and_valid_times_survive_a_write() {
        const address = "https://radio.example/live"
        const damaged = {}
        damaged[address] = [start]
        damaged[second] = [address, start.toString(), false, -1]
        const saved = Health.record(JSON.stringify(damaged), first, start)
        verify(saved.includes(first))
        verify(!saved.includes(address))
        verify(!saved.includes(second))
        for (const key of [address, "", first + "x", "__proto__", null]) {
            compare(Health.record(saved, key, start), saved)
            verify(!Health.recurring(saved, key, start))
        }
        for (const bad of ["{", "[]", "false", "null", "23", null]) {
            verify(!Health.recurring(bad, first, start))
            compare(Health.record(bad, first, start), saved)
        }
        const padded = Health.record(saved, first, start + day) + " ".repeat(81920)
        verify(!Health.recurring(padded, first, start + day))
        compare(Health.record(padded, first, start), saved)
    }

    function test_oldest_station_is_evicted_first() {
        let data = Health.record("{}", first, start)
        for (let i = 1; i <= 128; ++i)
            data = Health.record(data, Qt.md5(String(i)), start + i)
        verify(!data.includes(first))
        verify(data.includes(Qt.md5("128")))
    }
}

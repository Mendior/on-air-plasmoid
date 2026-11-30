// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui" as OnAir

TestCase {
    id: testCase
    name: "BufferBitrate"

    readonly property string buffer: "/onair-test-missing/O'Brien FM.ogg"
    Component { id: factory; OnAir.BufferBitrate {} }
    SignalSpy { id: reads; signalName: "sourceConnected" }

    function createMeter(thrifty) {
        const meter = createTemporaryObject(factory, testCase)
        verify(meter !== null)
        meter.thrifty = thrifty
        meter.path = buffer
        reads.target = meter
        verify(reads.valid)
        reads.clear()
        return meter
    }

    function test_title_poll_adds_the_measurement_only_for_the_open_buffer() {
        const meter = createMeter(false)
        const cmd = meter.titleCommand(buffer, 8, 12)
        verify(cmd.endsWith(" --oggbuf-info '/onair-test-missing/O'\\''Brien FM.ogg' # ICYGEN 8 12"))
        verify(meter.titleCommand("/other.ogg", 8, 13).endsWith(" --oggbuf '/other.ogg' # ICYGEN 8 13"))
        compare(meter.readInfo(cmd, '{"title":"Artist :: Song","kbps":2468}'), "Artist :: Song\t")
        compare(meter.kbps, 2468)
        compare(reads.count, 0, "The existing title job does both reads")
        meter.path = ""
        compare(meter.kbps, 0)
        verify(meter.titleCommand(buffer, 8, 14).includes(" --oggbuf "))
        meter.refreshIfDue()
        compare(reads.count, 0)
    }

    function test_reopening_the_same_buffer_rejects_its_old_reply() {
        const meter = createMeter(false)
        const previous = meter.titleCommand(buffer, 1, 1)
        meter.path = ""
        meter.path = buffer
        const current = meter.titleCommand(buffer, 1, 2)
        compare(meter.readInfo(previous, '{"title":"Old","kbps":5555}'), "Old\t")
        compare(meter.kbps, 0)
        compare(meter.readInfo(current, '{"title":"","kbps":1061}'), "")
        compare(meter.kbps, 1061)
        meter.readInfo(previous, '{"kbps":5555}')
        compare(meter.kbps, 1061)
    }

    function test_invalid_measurement_clears_the_previous_number_data() {
        return [
            {tag: "empty", raw: "", title: ""},
            {tag: "malformed", raw: "{", title: ""},
            {tag: "null", raw: "null", title: ""},
            {tag: "no-rate", raw: '{"title":"Next"}', title: "Next\t"},
            {tag: "rate-as-text", raw: '{"kbps":"1061","title":7}', title: ""},
            {tag: "zero", raw: '{"kbps":0}', title: ""},
            {tag: "negative", raw: '{"kbps":-1}', title: ""},
            {tag: "fraction", raw: '{"kbps":12.5}', title: ""}
        ]
    }

    function test_invalid_measurement_clears_the_previous_number(data) {
        const meter = createMeter(false)
        meter.readInfo(meter.titleCommand(buffer, 1, 1), '{"kbps":1061}')
        compare(meter.kbps, 1061)
        compare(meter.readInfo(meter.titleCommand(buffer, 1, 2), data.raw), data.title)
        compare(meter.kbps, 0)
    }

    function test_first_read_waits_for_the_title_poll_data() {
        return [{tag: "normal", thrifty: false, delay: 6500},
                {tag: "power-saving", thrifty: true, delay: 10000}]
    }

    function test_first_read_waits_for_the_title_poll(data) {
        const meter = createMeter(data.thrifty)
        meter._due -= data.delay - 500
        meter.refreshIfDue()
        compare(reads.count, 0)
        meter._due -= 1000
        meter.refreshIfDue()
        compare(reads.count, 1)
        tryVerify(function() { return meter.connectedSources.length === 0 })
    }

    function test_title_reads_postpone_the_fallback_data() {
        return [{tag: "normal", thrifty: false, interval: 30000},
                {tag: "power-saving", thrifty: true, interval: 60000}]
    }

    function test_title_reads_postpone_the_fallback(data) {
        const meter = createMeter(data.thrifty)
        meter.titleCommand(buffer, 3, 1)
        // Shift the deadline instead of making every suite wait a minute.
        meter._due -= data.interval - 2000
        meter.refreshIfDue()
        compare(reads.count, 0)
        meter._due -= 4000
        meter.refreshIfDue()
        compare(reads.count, 1)
        const fallback = reads.signalArguments[0][0]
        verify(fallback.includes(" --oggbuf-info '/onair-test-missing/O'\\''Brien FM.ogg'"))
        meter._due -= data.interval + 2000
        meter.refreshIfDue()
        compare(reads.count, 1, "An outstanding read must not be launched twice")
        const newer = meter.titleCommand(buffer, 3, 2)
        meter.readInfo(fallback, '{"kbps":777}')
        compare(meter.kbps, 0, "A late fallback cannot replace the newer title read")
        meter.readInfo(newer, '{"kbps":4877}')
        compare(meter.kbps, 4877)
        tryVerify(function() { return meter.connectedSources.length === 0 })
        compare(meter.kbps, 4877, "The pending read finished after the title read")
        meter._due -= data.interval + 2000
        meter.refreshIfDue()
        compare(reads.count, 2)
        const next = reads.signalArguments[1][0]
        verify(next !== fallback)
        tryCompare(meter, "kbps", 0)
        compare(meter.connectedSources.length, 0, "The missing buffer has no measured rate")
    }
}

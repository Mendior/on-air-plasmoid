// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui" as Ui

TestCase {
    id: suite
    name: "CastPlaybackWatcher"

    Component {
        id: fixture
        Ui.CastPlaybackWatcher {
            property var calls: []
            property bool unreachable: false
            onProbe: (serial, station, devices) => {
                calls.push([serial, station, JSON.parse(devices)])
                if (unreachable) answer(serial, "__CAST_UNKNOWN__")
            }
            interval: 100
            station: "https://radio.example/live"
            targets: [{uuid: "a"}, {uuid: "b"}, {uuid: "c"}]
        }
    }

    function test_only_confirmed_receivers_are_queried_when_needed() {
        const w = createTemporaryObject(fixture, suite)
        w.confirmed = {a: true, b: true, c: false}
        wait(120)
        compare(w.calls.length, 0)
        w.enabled = true
        tryCompare(w.calls, "length", 1)
        compare(w.calls[0][1], w.station)
        compare(w.calls[0][2], [{uuid: "a"}, {uuid: "b"}])
        verify(!w.playing)
        w.answer(w.calls[0][0], "__CAST_PLAYING__\n")
        verify(w.playing)
        w.enabled = false
        verify(!w.playing)
        wait(130)
        compare(w.calls.length, 1)
    }

    function test_pause_resume_and_poll_timeout() {
        const w = createTemporaryObject(fixture, suite, {enabled: true, confirmed: {a: true}})
        tryCompare(w.calls, "length", 1)
        w.answer(w.calls[0][0], "__CAST_PLAYING__")
        verify(w.playing)
        tryCompare(w.calls, "length", 2)
        w.answer(w.calls[1][0], "__CAST_INACTIVE__")
        verify(!w.playing)
        tryCompare(w.calls, "length", 3)
        w.answer(w.calls[2][0], "__CAST_PLAYING__")
        verify(w.playing)
        tryCompare(w.calls, "length", 4)
        w.answer(w.calls[3][0], "__CAST_UNKNOWN__")
        verify(w.playing)
        // The helper that follows never replies. Its predecessor cannot keep the PC awake.
        tryCompare(w, "playing", false, 300)
    }

    function test_late_answer_after_station_target_change_or_teardown() {
        const w = createTemporaryObject(fixture, suite, {enabled: true, confirmed: {a: true}})
        tryCompare(w.calls, "length", 1)
        const first = w.calls[0][0]
        w.confirmed = {b: true}
        tryCompare(w.calls, "length", 2)
        w.answer(first, "__CAST_PLAYING__")
        verify(!w.playing)
        const second = w.calls[1][0]
        w.station = ""
        w.station = "https://radio.example/live"
        tryCompare(w.calls, "length", 3)
        w.answer(second, "__CAST_PLAYING__")
        verify(!w.playing)
        w.answer(w.calls[2][0], "noise __CAST_PLAYING__")
        verify(!w.playing)
        tryCompare(w.calls, "length", 4)
        w.answer(w.calls[3][0], "__CAST_PLAYING__")
        verify(w.playing)
        w.confirmed = {}
        verify(!w.playing)
        wait(130)
        compare(w.calls.length, 4)
    }

    function test_dropped_query_cannot_restore_an_old_lease() {
        const w = createTemporaryObject(fixture, suite, {enabled: true, confirmed: {a: true}})
        tryCompare(w.calls, "length", 2)
        w.answer(w.calls[0][0], "__CAST_PLAYING__")
        verify(!w.playing)
        w.enabled = false
        w.enabled = true
        tryCompare(w.calls, "length", 3)
        w.answer(w.calls[1][0], "__CAST_PLAYING__")
        verify(!w.playing)
        w.answer(w.calls[2][0], "__CAST_PLAYING__")
        verify(w.playing)
    }

    function test_unreachable_receiver_cannot_renew_its_last_positive_answer() {
        const w = createTemporaryObject(fixture, suite, {enabled: true, confirmed: {a: true}})
        tryCompare(w.calls, "length", 1)
        w.answer(w.calls[0][0], "__CAST_PLAYING__")
        verify(w.playing)
        w.unreachable = true
        tryCompare(w, "playing", false, 4 * w.interval)
        verify(w.calls.length >= 2)
    }

    function test_positive_answers_keep_the_same_uninterrupted_request() {
        const w = createTemporaryObject(fixture, suite, {confirmed: {a: true}})
        const transitions = []
        w.playingChanged.connect(() => transitions.push(w.playing))
        w.probe.connect(serial => w.answer(serial, "__CAST_PLAYING__"))
        w.enabled = true
        tryVerify(() => w.calls.length >= 4)
        compare(transitions, [true])
    }

    function test_a_handoff_expires_even_if_the_first_query_never_returns() {
        const w = createTemporaryObject(fixture, suite, {enabled: true, localPlaying: true})
        verify(!w.keepAwake)
        w.confirmed = {a: true}
        w.localPlaying = false
        verify(w.keepAwake)
        verify(!w.playing)
        tryCompare(w, "keepAwake", false, 4 * w.interval)
        tryVerify(() => w.calls.length >= 2)
        verify(!w.keepAwake)
    }

    function test_a_stopped_handoff_cannot_be_revived_by_a_late_answer() {
        const w = createTemporaryObject(fixture, suite, {enabled: true, localPlaying: true})
        w.confirmed = {a: true}
        w.localPlaying = false
        tryCompare(w.calls, "length", 1)
        verify(w.keepAwake)
        w.station = ""
        verify(!w.keepAwake)
        w.answer(w.calls[0][0], "__CAST_PLAYING__")
        verify(!w.keepAwake)
    }
}

// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtTest
import "../../package/contents/ui" as OnAir

TestCase {
    name: "StreamProgress"
    QtObject { id: decoder; property string source: "a"; property real position: 0 }
    OnAir.StreamProgress { id: watch; player: decoder; interval: 60000 }

    function init() {
        watch.stop()
        decoder.source = "a"
        decoder.position = 0
        watch.start()
    }
    function test_first_frame_then_a_stall_then_live_audio() {
        compare(watch.advancing, false)
        decoder.position = 278
        watch.triggered()
        compare(watch.advancing, true)
        for (var i = 0; i < 3; ++i) watch.triggered()
        compare(watch.advancing, false)
        decoder.position += 500
        watch.triggered()
        compare(watch.advancing, true)
    }
    function test_source_switch_stop_and_seek_drop_previous_progress() {
        decoder.position = 5000
        watch.triggered()
        compare(watch.advancing, true)
        decoder.source = "b"
        compare(watch.advancing, false)
        watch.triggered()
        compare(watch.advancing, false)
        decoder.position += 500
        watch.triggered()
        compare(watch.advancing, true)
        decoder.position = 1
        watch.triggered()
        compare(watch.advancing, false)
        decoder.position = 400
        watch.triggered()
        watch.stop()
        watch.start()
        compare(watch.advancing, false)
    }
}

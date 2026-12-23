/*
 * SPDX-FileCopyrightText: 2026 Egon Greenberg
 * SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQuick
import "SeqLogic.js" as SeqLogic

QtObject {
    id: watch

    property bool enabled: false
    property bool localPlaying: false
    property string station: ""
    property var confirmed: ({})
    property var targets: []
    property int interval: 30000
    readonly property bool playing: lease.fresh
    readonly property bool keepAwake: playing || handoff.running
    signal probe(int serial, string url, string devices)

    // Include the address as well as the selection: discover can replace an
    // endpoint while the same device remains ticked.
    readonly property string devices: {
        if (!enabled) return ""
        const selected = targets.filter(d => confirmed[d.uuid] === true)
        return selected.length ? JSON.stringify(selected) : ""
    }

    property bool ready: false
    property int serial: 0
    property int pending: 0
    readonly property Timer refresh: Timer {
        interval: watch.interval
        repeat: true
        triggeredOnStart: true
        onTriggered: watch.check()
    }
    readonly property Timer validity: Timer {
        id: lease
        property bool fresh: false
        interval: 2 * watch.interval
        onTriggered: fresh = false
        function clear() { stop(); fresh = false }
    }
    // Play has succeeded. If local sound stops before the first status
    // arrives, keep its existing request briefly. A remote-only start
    // still needs a positive status before it can request anything.
    readonly property Timer handoff: Timer {
        interval: Math.min(5000, watch.interval)
    }

    Component.onCompleted: { ready = true; reset() }
    onDevicesChanged: if (ready) reset()
    onStationChanged: if (ready) reset()

    function reset() {
        pending = 0
        lease.clear()
        handoff.stop()
        refresh.stop()
        if (station && devices) {
            if (localPlaying) handoff.start()
            refresh.start()
        }
    }

    function check() {
        if (!station || !devices) return
        pending = serial = SeqLogic.next(serial)
        probe(pending, station, devices)
    }

    function answer(request, output) {
        if (pending === 0 || request !== pending) return
        pending = 0
        const state = (output || "").trim()
        if (state === "__CAST_PLAYING__") {
            lease.fresh = true
            lease.restart()
        } else if (state === "__CAST_INACTIVE__") {
            lease.clear()
        }
        handoff.stop()
        // A missing receiver cannot extend the last positive answer.
    }
}

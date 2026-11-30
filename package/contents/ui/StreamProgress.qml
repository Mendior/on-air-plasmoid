// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import "ViewLogic.js" as ViewLogic

Timer {
    id: watch
    required property var player
    readonly property string source: player ? String(player.source) : ""
    property double previous: 0
    property int missed: 3
    readonly property bool advancing: running && missed < 3

    interval: 500
    repeat: true
    onRunningChanged: reset()
    onSourceChanged: reset()
    onTriggered: {
        var position = player.position
        if (ViewLogic.positionAdvanced(previous, position)) missed = 0
        else missed = position < previous ? 3 : Math.min(3, missed + 1)
        previous = position
    }
    function reset() {
        previous = player ? player.position : 0
        missed = 3
    }
}

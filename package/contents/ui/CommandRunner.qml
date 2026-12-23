// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import org.kde.plasma.plasma5support as P5Support

// Shell commands with the face of an executable DataSource, and no DataSource
// kept. Plasma adds the name of every finished command to every executable
// DataSource that is alive and never takes it out. Measured with 3000 commands
// of 300 characters and nine engines kept: 6.7 MB grew to 135 MB and a round of
// 1000 commands from 8 s to 48 s. So a command gets an engine of its own, and
// the engine goes with the answer.
QtObject {
    id: runner

    signal sourceConnected(string source)
    signal newData(string sourceName, var data)

    // The commands still out.
    property var connectedSources: []
    property var _engines: Object.create(null)
    property Component _engine: Component {
        P5Support.DataSource {
            id: one
            objectName: "commandEngine"
            engine: "executable"
            connectedSources: []
            onNewData: (sourceName, data) => runner._answered(one, sourceName, data)
        }
    }

    function connectSource(cmd) {
        // A command that is still out runs once and answers once.
        if (!cmd || _engines[cmd]) return
        const one = _engine.createObject(runner) as P5Support.DataSource
        // Entered before it is sent: the engine answers a name it has just answered inside connectSource.
        _engines[cmd] = one
        connectedSources = Object.keys(_engines)
        one.connectSource(cmd)
        sourceConnected(cmd)
    }

    // Stops the process, and its answer is not passed on.
    function disconnectSource(cmd) {
        const one = _engines[cmd]
        if (!one) return
        delete _engines[cmd]
        connectedSources = Object.keys(_engines)
        one.disconnectSource(cmd)
        one.destroy()
    }

    function _answered(one, sourceName, data) {
        if (_engines[sourceName] !== one) return
        // Let go before anyone hears it: the handler may send the same command again.
        disconnectSource(sourceName)
        newData(sourceName, data)
    }
}

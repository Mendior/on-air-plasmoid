// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import org.kde.plasma.plasma5support as P5Support
import "PodcastLogic.js" as PodcastLogic

P5Support.DataSource {
    id: meter
    engine: "executable"
    connectedSources: []

    property string path: ""
    property bool thrifty: false
    property int kbps: 0
    property string _owner: ""
    property string _probe: ""
    property int _serial: 0
    property double _due: 0
    readonly property string _reader: decodeURIComponent(Qt.resolvedUrl("reader.py").toString().substring(7))

    onPathChanged: {
        kbps = 0
        _owner = ""
        // Give the ordinary title poll the first chance to read the same bytes.
        _due = Date.now() + (thrifty ? 10000 : 6500)
    }

    function command(file, mode, tag) {
        return "python3 " + PodcastLogic.shQuote(_reader) + " " + mode + " " + PodcastLogic.shQuote(file) + tag
    }

    function own(cmd) {
        _owner = cmd
        _due = Date.now() + (thrifty ? 60000 : 30000)
        return cmd
    }

    function titleCommand(file, generation, serial) {
        const tag = " # ICYGEN " + generation + " " + serial
        if (path === "" || file !== path)
            return command(file, "--oggbuf", tag)
        return own(command(file, "--oggbuf-info", tag))
    }

    // Some stations get titles elsewhere. Only the open player's progress
    // signal can request this local read, and a recent title read postpones it.
    function refreshIfDue() {
        if (!path || _probe || Date.now() < _due) return
        _probe = own(command(path, "--oggbuf-info", " # bitrate " + (++_serial)))
        connectSource(_probe)
    }

    function readInfo(cmd, raw) {
        let info = null
        try { info = JSON.parse(raw) }
        catch (error) { info = null }
        if (cmd === _owner) {
            kbps = info && Number.isInteger(info.kbps) && info.kbps > 0 ? info.kbps : 0
            _owner = ""
        }
        // Keep the title reader's existing title/TAB protocol, even when
        // the listener closed the popup while the process was running.
        return info && typeof info.title === "string" && info.title ? info.title + "\t" : ""
    }

    onNewData: function(sourceName, data) {
        disconnectSource(sourceName)
        if (sourceName !== _probe) return
        _probe = ""
        readInfo(sourceName, data["exit code"] === 0 ? data.stdout : "")
    }
}

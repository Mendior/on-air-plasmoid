// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import org.kde.plasma.plasma5support as P5Support
import "PodcastLogic.js" as PodcastLogic

P5Support.DataSource {
    id: directory
    engine: "executable"
    connectedSources: []

    property string scriptPath: decodeURIComponent(Qt.resolvedUrl("directorysearch.py").toString().substring(7))
    property int generation: 0
    property string _active: ""
    property var _receive: null
    property var _pending: null
    property int _serial: 0
    onGenerationChanged: {
        _pending = null
        _receive = null
    }

    // One page of the selected catalogues. A newer request takes the callback.
    function request(spec, offset, limit, receive, retryFailed) {
        const audio = spec.audio || {}
        const args = [scriptPath, "--query=" + spec.query, "--mode=" + spec.mode,
                      "--offset=" + offset, "--limit=" + limit, "--order=" + (spec.order || "relevance")]
        if (spec.country) args.push("--country=" + spec.country)
        if (audio.codec) args.push("--codec=" + audio.codec)
        if (audio.min) args.push("--min-rate=" + audio.min)
        if (audio.max) args.push("--max-rate=" + audio.max)
        if (retryFailed === true) args.push("--retry-failed")
        // The engine keys and caches its answers by command, including retries.
        const cmd = "env ONAIR_QUERY=" + Date.now() + "_" + (++_serial)
                    + " python3 " + args.map(value => PodcastLogic.shQuote(String(value))).join(" ")
        // Disconnecting kills the helper. Let a cold index finish once while
        // the listener types, then run only the newest query against it.
        _pending = {command: cmd, receive: receive}
        if (!_active) _startPending()
    }

    function _startPending() {
        _active = _pending.command
        _receive = _pending.receive
        _pending = null
        connectSource(_active)
    }

    onNewData: function(sourceName, data) {
        if (sourceName !== _active) return
        const callback = _receive
        _active = ""
        _receive = null
        disconnectSource(sourceName)
        if (_pending) {
            _startPending()
            return
        }
        if (!callback) return
        let reply = null
        try {
            if (data["exit code"] === 0) reply = JSON.parse(data["stdout"])
        } catch (e) {}
        if (!reply || !Array.isArray(reply.rows) || typeof reply.more !== "boolean"
                || typeof reply.error !== "boolean" || typeof reply.partial !== "boolean")
            reply = {rows: [], more: false, error: true, partial: false}
        callback(reply)
    }
}

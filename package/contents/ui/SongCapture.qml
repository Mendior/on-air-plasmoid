// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import org.kde.plasma.plasma5support as P5Support
import "PodcastLogic.js" as PodcastLogic

P5Support.DataSource {
    id: capture
    engine: "executable"
    connectedSources: []

    property string musicDir: ""
    property bool trimSpeech: false
    property string toolsState: ""
    property string _toolsCommand: ""
    property string status: ""
    readonly property bool waiting: _command !== ""
    readonly property bool active: waiting || _trimCommand !== ""
    property string _command: ""
    property string _trimCommand: ""
    property string _cancelCommand: ""
    property string _captureKey: ""
    property string _captureDir: ""
    property string _originalName: ""
    property bool _requestedTrim: false
    property double _serial: 0
    readonly property string _recorder: decodeURIComponent(Qt.resolvedUrl("songcapture.py").toString().substring(7))
    readonly property string _trimmer: decodeURIComponent(Qt.resolvedUrl("speechtrim.py").toString().substring(7))

    function speechTools(install) {
        if (_toolsCommand || active) return
        toolsState = install ? "installing" : "checking"
        _toolsCommand = "exec env ONAIR_SETUP=" + (++_serial) + " python3 "
                      + PodcastLogic.shQuote(_trimmer) + (install ? " setup" : " status")
        connectSource(_toolsCommand)
    }

    function start(stationId, query, artist, title) {
        if (active || !musicDir || !query || !/^[0-9a-f-]{36}$/.test(stationId)) return
        _requestedTrim = trimSpeech
        _captureDir = musicDir
        _captureKey = Date.now() + "_" + (++_serial) + "_" + Math.floor(Math.random() * 0x100000000)
        const args = [_recorder, stationId, query, _captureDir, artist, title]
        _command = "exec env ONAIR_CAPTURE=" + _captureKey
                   + " python3 " + args.map(s => PodcastLogic.shQuote(s)).join(" ")
        status = i18n("Waiting up to one hour for the next match.")
        connectSource(_command)
    }

    function cancel() {
        if (!waiting || _cancelCommand) return
        _cancelCommand = "exec python3 " + PodcastLogic.shQuote(_recorder) + " cancel " + _captureKey
        connectSource(_cancelCommand)
    }

    onNewData: function(sourceName, data) {
        if (sourceName === _toolsCommand) {
            _toolsCommand = ""
            disconnectSource(sourceName)
            let ready = false
            try { ready = JSON.parse(data.stdout).available === true } catch (error) {}
            toolsState = ready ? "ready" : (toolsState === "installing" ? "failed" : "missing")
            return
        }
        if (sourceName === _cancelCommand) {
            _cancelCommand = ""
            disconnectSource(sourceName)
            return
        }
        let answer = {}
        try { answer = JSON.parse(data.stdout) } catch (error) {}
        if (sourceName === _trimCommand) {
            _trimCommand = ""
            disconnectSource(sourceName)
            if (answer.trim === "trimmed")
                status = i18n("Saved %1 and %2 in My Music.", _originalName, answer.copy)
            else if (answer.trim === "unchanged")
                status = i18n("Saved %1. No clear spoken intro or outro was found.", _originalName)
            else
                status = i18n("Saved %1. Speech trimming was unavailable for this recording.", _originalName)
            return
        }
        if (sourceName !== _command) return
        _command = ""
        disconnectSource(sourceName)
        if (_cancelCommand) {
            disconnectSource(_cancelCommand)
            _cancelCommand = ""
        }
        if (answer.result === "saved") {
            status = i18n("Saved %1 in My Music.", answer.name)
            if (_requestedTrim && answer.name && !answer.name.includes("/")) {
                _originalName = answer.name
                _trimCommand = "exec env ONAIR_FINISH=" + _captureKey + " python3 " + PodcastLogic.shQuote(_trimmer)
                             + " process " + PodcastLogic.shQuote(_captureDir + "/" + answer.name)
                connectSource(_trimCommand)
            }
        } else if (answer.result === "cancelled")
            status = i18n("Recording cancelled.")
        else if (answer.result === "expired")
            status = i18n("No complete match was received within one hour.")
        else if (answer.result === "unsupported")
            status = i18n("This station does not supply MP3 audio with song boundaries.")
        else
            status = i18n("Recording interrupted before a complete song could be saved.")
    }
}

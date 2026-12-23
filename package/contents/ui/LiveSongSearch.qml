// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import "SongSearchLogic.js" as SongSearchLogic

QQC2.Dialog {
    id: root
    title: i18n("Find a song on air")
    modal: true
    // Composite the themed surface before painting the search controls.
    // Otherwise partial software repaints can draw station icons through it.
    background.layer.enabled: root.visible
    anchors.centerIn: parent
    // The desktop style adds an outer margin even at full width. At 288 px
    // it pushed the close button 18 px past the edge of the player.
    margins: 0
    width: Math.min(parent ? parent.width : 550, Kirigami.Units.gridUnit * 32)
    height: Math.min(parent ? parent.height : 480, Kirigami.Units.gridUnit * 26)
    standardButtons: QQC2.Dialog.Close

    signal listen(var station, string artist, string title)
    property string musicDir: ""
    property string _lastQuery: ""
    property var matches: []
    property string message: ""
    property var _request: null
    property double _retryAt: 0
    property double _clock: 0
    readonly property bool busy: _request !== null

    function makeRequest() { return new XMLHttpRequest() }

    // A station search stays local to the station directories until Search
    // or Enter in this dialog sends the words to the song service.
    function openFor(stationQuery) {
        const seed = stationQuery.trim()
        if (seed.length && seed.length <= queryBox.maximumLength) queryBox.text = seed
        open()
    }

    function cancelRequest() {
        deadline.stop()
        const old = _request
        _request = null
        if (old) {
            old.onreadystatechange = null
            old.abort()
        }
    }

    function get(path, callback) {
        cancelRequest()
        if (Date.now() < _retryAt) {
            message = i18n("The song directory is busy. Try again later.")
            return
        }
        const url = "https://api.tuneping.com/v1/" + path
        const req = makeRequest()
        _request = req
        req.onreadystatechange = function() {
            if (req.readyState !== 4 || _request !== req) return
            _request = null
            deadline.stop()
            if (req.status === 429 || req.status === 503) {
                _retryAt = SongSearchLogic.retryTime(req.getResponseHeader("Retry-After"), Date.now())
                message = i18n("The song directory is busy. Try again later.")
                return
            }
            // Qt displays decoded query text in responseURL. Compare the fixed API endpoint.
            if (req.status !== 200 || req.responseURL.split("?")[0] !== url.split("?")[0]
                    || req.responseText.length > 524288) {
                message = i18n("Could not confirm what is playing.")
                return
            }
            try {
                var reply = JSON.parse(req.responseText)
                callback(reply)
            } catch (err) {
                message = i18n("Could not read the song directory's answer.")
            }
        }
        req.open("GET", url)
        deadline.start()
        req.send()
    }

    function expireMatches() {
        const now = Date.now()
        _clock = now
        const fresh = matches.filter(function(row) { return row.expires > now })
        if (fresh.length !== matches.length) {
            matches = fresh
            if (!fresh.length) message = i18n("These results have expired. Search again.")
        }
        if (fresh.length) {
            expiry.interval = Math.max(1, Math.min.apply(null, fresh.map(function(r) { return r.expires - now })))
            expiry.restart()
        }
    }

    function search(query) {
        cancelRequest()
        expiry.stop()
        matches = []
        const q = query.trim()
        _lastQuery = q
        if (q.length < 2 || q.length > 120) {
            message = i18n("Enter at least two characters.")
            return
        }
        message = ""
        get("now-playing/search?q=" + encodeURIComponent(q) + "&classification=song&max_age_seconds=120&limit=100", function(body) {
            if (!Array.isArray(body.data)) {
                message = i18n("Could not read the song directory's answer.")
                return
            }
            matches = SongSearchLogic.results(body, q, Date.now())
            if (!matches.length) message = i18n("No station currently reports a matching song.")
            expireMatches()
        })
    }

    function startCapture(station, query, artist, title) { capture.start(station.stationuuid, query, artist, title) }

    function selectMatch(row, recordNext) {
        if (!row || !SongSearchLogic.playable(row) || row.expires <= Date.now()) {
            expireMatches()
            return
        }
        message = ""
        get("stations/" + row.station.stationuuid + "/now-playing", function(body) {
            var current = SongSearchLogic.matchRow(body, Date.now())
            if (!SongSearchLogic.sameSong(row, current) || !SongSearchLogic.playable(current)) {
                // By station and not by object: the list hands its row over as
                // a copy, no stored row is that object, and the row stayed.
                matches = matches.filter(function(other) { return other.station.stationuuid !== row.station.stationuuid })
                message = i18n("This station is no longer available for this song.")
                return
            }
            if (recordNext) {
                if (current.station.directMp3 && row.station.directMp3 && !capture.active)
                    startCapture(current.station, _lastQuery, current.artist, current.title)
                else
                    message = i18n("This station cannot record the next match.")
                return
            }
            if (!capture.active) close()
            listen(current.station, current.artist, current.title)
        })
    }

    onOpened: queryBox.forceActiveFocus()
    onAboutToHide: {
        capture.cancel()
        cancelRequest()
        expiry.stop()
        matches = []
        message = ""
    }
    SongCapture { id: capture; musicDir: root.musicDir; trimSpeech: trimBox.checked }

    Timer { id: expiry; onTriggered: root.expireMatches() }
    Timer {
        running: root.visible && root.matches.length > 0
        interval: 1000
        repeat: true
        onTriggered: root._clock = Date.now()
    }
    Timer {
        id: deadline
        interval: 8000
        onTriggered: {
            root.cancelRequest()
            root.message = i18n("The song directory took too long to answer.")
        }
    }

    contentItem: ColumnLayout {
        spacing: Kirigami.Units.smallSpacing
        RowLayout {
            Layout.fillWidth: true
            QQC2.TextField {
                id: queryBox
                objectName: "liveSongQuery"
                Layout.fillWidth: true
                placeholderText: i18n("Artist or song title")
                maximumLength: 120
                onAccepted: root.search(text)
                onTextEdited: {
                    root.cancelRequest()
                    root.matches = []
                    root.message = ""
                    expiry.stop()
                }
            }
            QQC2.Button {
                text: i18n("Search")
                enabled: queryBox.text.trim().length >= 2
                onClicked: root.search(queryBox.text)
            }
        }
        QQC2.Label {
            visible: root.busy || root.message.length > 0
            Layout.fillWidth: true
            text: root.busy ? i18n("Checking the live broadcast…") : root.message
            wrapMode: Text.Wrap
        }
        ListView {
            id: list
            objectName: "liveSongList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: root.matches
            QQC2.ScrollBar.vertical: QQC2.ScrollBar { id: songBar }
            delegate: QQC2.ItemDelegate {
                id: resultButton
                required property var modelData
                width: Math.max(0, ListView.view.width - songBar.implicitWidth)
                enabled: SongSearchLogic.playable(modelData) && !root.busy
                Accessible.name: i18n("Play %1 on %2", modelData.title, modelData.station.name)
                onClicked: root.selectMatch(modelData)
                contentItem: RowLayout {
                    Kirigami.Icon {
                        source: "media-playback-start"
                        implicitWidth: Kirigami.Units.iconSizes.smallMedium
                        implicitHeight: implicitWidth
                        Accessible.ignored: true
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        QQC2.Label {
                            objectName: "liveSongTitle"
                            Layout.fillWidth: true
                            text: resultButton.modelData.artist + " – " + resultButton.modelData.title
                            textFormat: Text.PlainText
                            maximumLineCount: 2
                            wrapMode: Text.Wrap
                            elide: Text.ElideRight
                        }
                        QQC2.Label {
                            Layout.fillWidth: true
                            text: resultButton.modelData.station.name
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            opacity: 0.85
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: resultButton.width < Kirigami.Units.gridUnit * 18 ? 1 : 2
                            rowSpacing: 0
                            QQC2.Label {
                                objectName: "liveSongDetails"
                                readonly property var station: resultButton.modelData.station
                                Layout.fillWidth: true
                                text: [station.countrycode, station.codec, station.bitrate > 0
                                      ? i18n("%1 kb/s", station.bitrate) : ""].filter(Boolean).join(" · ")
                                textFormat: Text.PlainText
                                font: Kirigami.Theme.smallFont
                                elide: Text.ElideRight
                                opacity: 0.75
                            }
                            QQC2.Label {
                                objectName: "liveSongAge"
                                readonly property double confirmed: resultButton.modelData.expires - SongSearchLogic.maxAgeMs
                                Layout.maximumWidth: resultButton.width * (parent.columns === 1 ? 0.6 : 0.45)
                                text: SongSearchLogic.playable(resultButton.modelData)
                                      ? i18n("Confirmed %1 s ago", Math.max(0, Math.floor((root._clock - confirmed) / 1000)))
                                      : i18n("Playback unavailable")
                                font: Kirigami.Theme.smallFont
                                elide: Text.ElideRight
                                opacity: 0.8
                            }
                        }
                    }
                    // An icon, with its words in the tooltip. They are 17
                    // characters in English and 28 to 45 in the translations:
                    // spelled out, the button was 124 px wide in English, and
                    // in a popup drawn down to 288 px the title beside it was
                    // left 102 px of the row's 258.
                    QQC2.ToolButton {
                        objectName: "recordNextMatch"
                        visible: resultButton.modelData.station.directMp3
                        enabled: !capture.active && (!trimBox.checked || capture.toolsState === "ready")
                        display: QQC2.AbstractButton.IconOnly
                        icon.name: "media-record"
                        text: i18n("Record next match")
                        Accessible.name: text
                        QQC2.ToolTip.text: text
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onClicked: root.selectMatch(resultButton.modelData, true)
                    }
                }
            }
        }
        // As wide as the dialog and no wider: left at the width of its own
        // words the box was the widest thing here, and the search field and
        // the list were laid out to it, past the popup's edge.
        QQC2.CheckBox {
            id: trimBox
            objectName: "trimSpeech"
            Layout.fillWidth: true
            enabled: !capture.active
            text: i18n("Trim spoken intros and outros (keep original)")
            onToggled: if (checked) capture.speechTools(false)
        }
        QQC2.Button {
            visible: trimBox.checked && ["missing", "failed", "installing"].includes(capture.toolsState)
            enabled: capture.toolsState !== "installing"
            text: capture.toolsState === "installing" ? i18n("Installing speech tools…") : i18n("Download speech tools")
            onClicked: capture.speechTools(true)
        }
        QQC2.Label {
            visible: trimBox.checked && capture.toolsState === "failed"
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: i18n("Setup failed. Check your connection, FFmpeg and Python venv support.")
        }
        QQC2.Label {
            Layout.fillWidth: true
            visible: capture.active || capture.status !== ""
            text: capture.status
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        QQC2.Label {
            Layout.fillWidth: true
            visible: capture.waiting
            text: i18n("Wait for the next matching song on this station. Keep this window open.")
            wrapMode: Text.Wrap
        }
        QQC2.Button {
            visible: capture.waiting
            text: i18n("Cancel recording")
            onClicked: capture.cancel()
        }
        QQC2.Label {
            Layout.alignment: Qt.AlignRight
            text: "<a href='https://tuneping.com'>" + i18n("Data by Tuneping") + "</a>"
            onLinkActivated: (link) => Qt.openUrlExternally(link)
        }
    }
}

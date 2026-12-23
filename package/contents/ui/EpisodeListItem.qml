/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtMultimedia
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasmoid

import "PodcastLogic.js" as PodcastLogic

// One podcast episode row: title, date · duration · resume badge, and a
// single honest primary action — play/stop when the file is here,
// download when it is not. Modeled on MediaListItem, without the parts
// an episode has no use for (reorder, favorites, liveness).
PlasmaComponents3.ItemDelegate {
    id: epItem

    // Explicit per-role declarations — a `required property var model`
    // (or a role named "model") shadows the delegate's model object and
    // rows render blank; the 2026.8 cast menu paid for that lesson.
    required property int index
    required property string title
    required property string url
    required property string guid
    required property double pubMs
    required property int durationSec
    required property double sizeBytes
    required property string notes
    required property string image

    // Supplied by the page: file URL under Podcasts/ when downloaded.
    property string localUrl: ""
    // The show's cover, supplied by the page as a fallback for episodes that
    // carry no artwork of their own. Already http(s)-gated upstream.
    property string showArt: ""
    readonly property string episodeArt: image || showArt
    // The page owns which row is expanded (one at a time); the row asks it
    // to toggle through this signal.
    property bool expanded: false
    signal detailsToggled()

    readonly property bool hasDetails: notes !== ""
    // The tappable timestamps and links pulled from the sanitized notes —
    // computed only for the open row, so the closed list stays cheap.
    readonly property var noteStamps: expanded ? PodcastLogic.extractTimestamps(notes) : []
    readonly property var noteLinks: expanded ? PodcastLogic.extractLinks(notes) : []

    readonly property string epKey: PodcastLogic.episodeKey(guid, url)
    readonly property bool downloaded: localUrl !== ""
        readonly property bool isThisPlaying: (root._podPlayingRawUrl !== ""
                                           && (root._podPlayingRawUrl === epItem.localUrl
                                               || root._podPlayingRawUrl === epItem.url))
                                          && root.onOrKept
    readonly property bool isDownloading: root.podcastIsDownloading(epItem.epKey, root.podcastEpisodesFor)
    // The maps are mutated in place; the rev ticks are their change signals.
    readonly property var bookmark: {
        void root._podPosRev
        return root._podPositions[PodcastLogic.historyKey(epKey, root.podcastEpisodesFor)]
    }
    readonly property int resumeSec: bookmark && bookmark.sec > 0 ? bookmark.sec : 0
    // The downloaded audio can have a different length from the one in the feed.
    readonly property int playbackDurationSec: bookmark && bookmark.dur > 0 ? bookmark.dur : durationSec
    readonly property bool played: {
        void root._podPlayedRev
        return root.isEpisodePlayed(epKey, root.podcastEpisodesFor)
    }
    readonly property string shownTitle: title !== "" ? title : i18n("Episode")

    readonly property string metaLine: {
        var parts = []
        if (pubMs > 0) {
            var d = new Date(pubMs)
            parts.push(Qt.formatDate(d, Qt.locale(), Locale.ShortFormat))
        }
        if (playbackDurationSec > 0) parts.push(PodcastLogic.fmtTime(playbackDurationSec))
        // The download size, but only while it is still a download — once the
        // file is here it SAYS so instead: the play-shaped action button alone
        // read as "the download option disappeared" to real users.
        if (epItem.downloaded) parts.push(i18n("Downloaded"))
        else if (sizeBytes > 0) parts.push(PodcastLogic.fmtSize(sizeBytes))
        if (resumeSec > 0) {
            if (playbackDurationSec >= resumeSec)
                parts.push(i18n("%1 left", PodcastLogic.fmtTime(playbackDurationSec - resumeSec)))
            else
                parts.push(i18n("resume at %1", PodcastLogic.fmtTime(resumeSec)))
        }
        return parts.join(" · ")
    }

    width: ListView.view
           ? ListView.view.width - ListView.view.leftMargin - ListView.view.rightMargin
           : 0
    // Buttons that come and go take room only while the row is looked at, so
    // at rest the title has it. It showed about 18 letters, 4 to 6 in a narrow
    // window, with the date cut in half.
    readonly property bool revealed: hovered || activeFocus || Kirigami.Settings.tabletMode
                                     || markButton.activeFocus || notesButton.activeFocus
                                     || queueButton.activeFocus || actionButton.activeFocus
    readonly property real rowHeight: Kirigami.Units.gridUnit * 3
    height: rowHeight + (expanded && hasDetails
                         ? detailsCol.implicitHeight + Kirigami.Units.smallSpacing : 0)
    padding: 0
    hoverEnabled: true
    Accessible.name: shownTitle
    Accessible.role: Accessible.Button

    // The row plays. Downloaded plays the file; not-downloaded STREAMS the
    // enclosure right now — 'listen' must never cost a wait it does not
    // have to. The ⬇ button remains the explicit take-it-offline word.
    function primaryAction() {
        root.playPodcastEpisode(epItem.localUrl || epItem.url, epItem.shownTitle, epItem.epKey,
                                root.podcastEpisodesTitle, epItem.episodeArt, root.podcastEpisodesFor)
    }

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter
            || event.key === Qt.Key_Space) {
            if (!event.isAutoRepeat) epItem.primaryAction()
            event.accepted = true
        }
    }
    Accessible.onPressAction: epItem.primaryAction()

    background: Item {
        anchors.fill: parent
        anchors.margins: Kirigami.Units.smallSpacing / 2

        Rectangle {
            anchors.fill: parent
            radius: Kirigami.Units.smallSpacing * 1.5
            color: {
                if (epItem.isThisPlaying) return Qt.alpha(root.accent, 0.15)
                if (epItem.hovered) return Qt.alpha(root.accent, 0.07)
                return Qt.alpha(Kirigami.Theme.textColor, 0.045)
            }
            border.width: 1
            border.color: epItem.isThisPlaying
                          ? Qt.alpha(root.accent, 0.55)
                          : epItem.hovered ? Qt.alpha(root.accent, 0.25)
                                           : Qt.alpha(Kirigami.Theme.textColor, 0.06)
            Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
        }
    }

    contentItem: Item {

    RowLayout {
        id: epMainRow
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: epItem.rowHeight
        spacing: Kirigami.Units.smallSpacing * 1.5
        anchors.leftMargin: Kirigami.Units.smallSpacing * 1.5
        anchors.rightMargin: Kirigami.Units.smallSpacing

        // Cover tile — the episode's own art, or the show's as a fallback.
        // This is a STATUS column, never a second action: it shows the cover
        // (dimmed when heard), bars over it while playing, and a small offline
        // badge when the file is on disk — so a row never shows two play
        // triangles, and "already downloaded" reads at a glance.
        Item {
            id: artTile
            Layout.preferredWidth: Kirigami.Units.gridUnit * 2.2
            Layout.preferredHeight: Kirigami.Units.gridUnit * 2.2
            Layout.alignment: Qt.AlignVCenter

            Rectangle {
                anchors.fill: parent
                radius: Kirigami.Units.smallSpacing
                color: artInk.plate || Qt.alpha(Kirigami.Theme.textColor, 0.08)
                clip: true
                LogoInk { id: artInk; picture: artImg }

                Image {
                    id: artImg
                    anchors.fill: parent
                    source: epItem.episodeArt
                    asynchronous: true
                    cache: true
                    fillMode: Image.PreserveAspectCrop
                    // Feed art can be a pixel-flood — cap the decode; the tile
                    // is only a couple of grid units wide.
                    sourceSize.width: 128
                    sourceSize.height: 128
                    visible: status === Image.Ready
                    opacity: epItem.isThisPlaying ? 0.35
                             : (epItem.played ? 0.5 : 1.0)
                }
                // No art (or it failed): a quiet RSS glyph placeholder.
                Kirigami.Icon {
                    anchors.centerIn: parent
                    width: parent.width * 0.5
                    height: width
                    visible: artImg.status !== Image.Ready && !epItem.isThisPlaying
                    source: "application-rss+xml"
                    opacity: 0.45
                }
            }

            // Now-playing: bars over the cover, on their own dark scrim —
            // accent-bright bars straight on a light cover (or the light
            // theme's tile) were nearly invisible.
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * 0.66
                height: width
                radius: Kirigami.Units.smallSpacing
                color: Qt.alpha("black", 0.45)
                visible: epItem.isThisPlaying
            }
            EqBars {
                anchors.centerIn: parent
                visible: epItem.isThisPlaying
                paused: root._pausedFile !== null
                animating: visible && root.faceShown && !root.thrifty
                bars: 3
                barWidth: 3
                minHeight: 4
                maxHeight: parent.height * 0.45
                barColor: root.accentBright
            }

            // Offline badge — a quiet mark that the file is on disk, so the
            // absent download button reads as "already here", not "gone".
            Rectangle {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 1
                width: Kirigami.Units.iconSizes.small
                height: width
                radius: width / 2
                color: root.accent
                visible: epItem.downloaded && !epItem.isThisPlaying
                Kirigami.Icon {
                    anchors.centerIn: parent
                    width: parent.width * 0.68
                    height: width
                    // Symbolic download arrow — the established "available
                    // offline" mark. Ink follows the accent's own on-color
                    // (white on emerald was ~1.9:1, unreadable).
                    source: "download"
                    color: root.accentTextOn
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0

            PlasmaComponents3.Label {
                Layout.fillWidth: true
                text: epItem.shownTitle
                // Untrusted (feed content) — never interpret as HTML
                textFormat: Text.PlainText
                font.weight: epItem.isThisPlaying ? Font.DemiBold : Font.Normal
                // A played episode dims, so the unheard ones stand out.
                color: epItem.isThisPlaying ? root.accentBrightText : Kirigami.Theme.textColor
                opacity: epItem.played && !epItem.isThisPlaying ? 0.55 : 1.0
                elide: Text.ElideRight
                maximumLineCount: 1
            }
            PlasmaComponents3.Label {
                Layout.fillWidth: true
                text: epItem.metaLine
                textFormat: Text.PlainText
                visible: text !== ""
                opacity: 0.6
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                elide: Text.ElideRight
                maximumLineCount: 1
            }
        }

        // A quiet status mark before the meta is read: a check when heard,
        // a dot when half-listened.
        Kirigami.Icon {
            Layout.preferredWidth: Kirigami.Units.iconSizes.small
            Layout.preferredHeight: Kirigami.Units.iconSizes.small
            Layout.alignment: Qt.AlignVCenter
            source: "checkmark"
            color: Kirigami.Theme.textColor
            opacity: 0.45
            visible: epItem.played && !epItem.isThisPlaying
        }
        Rectangle {
            Layout.alignment: Qt.AlignVCenter
            width: Kirigami.Units.smallSpacing * 1.5
            height: width
            radius: width / 2
            color: root.accent
            visible: epItem.resumeSec > 0 && !epItem.played && !epItem.isThisPlaying
            opacity: 0.8
        }

        // Mark heard / unheard — a hover toggle so catching up needs no menu.
        CircleButton {
            id: markButton
            Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
            Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
            Layout.alignment: Qt.AlignVCenter
            iconName: epItem.played ? "edit-undo" : "checkmark"
            iconScale: 0.5
            opacity: epItem.revealed ? 0.7 : 0.0
            enabledState: opacity > 0
            visible: !epItem.isDownloading && epItem.revealed
            tooltipText: epItem.played ? i18n("Mark as unplayed")
                                       : i18n("Mark as played")
            onClicked: root.toggleEpisodePlayed(epItem.epKey, root.podcastEpisodesFor)
        }

        // Show notes toggle — only when the feed carried any.
        CircleButton {
            id: notesButton
            Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
            Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
            Layout.alignment: Qt.AlignVCenter
            visible: epItem.hasDetails && !epItem.isDownloading && (epItem.revealed || epItem.expanded)
            iconName: "documentinfo"
            iconScale: 0.5
            checked: epItem.expanded
            opacity: (epItem.expanded || epItem.revealed) ? 0.7 : 0.0
            enabledState: opacity > 0
            tooltipText: epItem.expanded ? i18n("Hide episode notes")
                                         : i18n("Show episode notes")
            onClicked: epItem.detailsToggled()
        }

        // Up next: the listener's own cross-show queue. One tap in, the
        // second out; the tick lights while the episode waits its turn. It
        // stands beside the play button, where a lit one stays put, and an
        // open row holds its place for it so the notes button does not move.
        CircleButton {
            id: queueButton
            Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
            Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
            Layout.alignment: Qt.AlignVCenter
            readonly property bool queued: {
                void root._podUpNextRev
                return root.podcastQueueHas(epItem.epKey, root.podcastEpisodesFor)
            }
            iconName: "media-playlist-append"
            iconScale: 0.5
            checked: queued
            opacity: (queued || epItem.revealed) ? (queued ? 0.95 : 0.7) : 0.0
            enabledState: opacity > 0
            visible: !epItem.isDownloading && !epItem.isThisPlaying
                     && (queued || epItem.revealed || epItem.expanded)
            tooltipText: queued ? i18n("Remove from Up next")
                                : i18n("Play next (add to the queue)")
            onClicked: root.podcastQueueToggle({
                "key": epItem.epKey, "title": epItem.shownTitle,
                "show": root.podcastEpisodesTitle, "art": epItem.episodeArt,
                "feed": root.podcastEpisodesFor, "url": epItem.url,
                "fileTitle": epItem.shownTitle
            })
        }

        PlasmaComponents3.BusyIndicator {
            Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
            Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
            Layout.alignment: Qt.AlignVCenter
            running: visible
            visible: epItem.isDownloading
        }

        CircleButton {
            id: actionButton
            Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
            Layout.preferredHeight: Kirigami.Units.gridUnit * 1.8
            Layout.alignment: Qt.AlignVCenter
            visible: !epItem.isDownloading
            iconName: {
                if (epItem.isThisPlaying) return "media-playback-stop"
                if (epItem.downloaded) return "media-playback-start"
                return "download"
            }
            iconScale: 0.55
            opacity: (epItem.downloaded || epItem.revealed) ? 0.85 : 0.4
            tooltipText: {
                if (epItem.isThisPlaying) return i18n("Stop")
                if (epItem.downloaded)
                    return epItem.resumeSec > 0
                           ? i18n("Resume from %1", PodcastLogic.fmtTime(epItem.resumeSec))
                           : i18n("Play episode")
                return i18n("Download episode for offline listening")
            }
            onClicked: {
                // Three honest roles: stop what plays, play the file, or
                // TAKE IT OFFLINE — the row tap is the listen-now word
                // (streaming when no file), this button is the download.
                if (epItem.isThisPlaying) root.stopWithFade()
                else if (epItem.downloaded)
                    epItem.primaryAction()
                else
                    root.downloadEpisode(epItem.shownTitle, epItem.url, epItem.guid, epItem.episodeArt)
            }
        }

        // Tapping the main row plays/downloads; the details area below has
        // its own taps, so the row's own tap lives here, not on the whole
        // (taller-when-expanded) delegate.
        TapHandler {
            onTapped: epItem.primaryAction()
        }
    }

    // ── Episode notes (expanded) ─────────────────────────────────────────
    // Sanitized plain text, with the timestamps and links pulled out as
    // tappable chips. Feed content never reaches a rich-text sink.
    ColumnLayout {
        id: detailsCol
        anchors.top: epMainRow.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: Kirigami.Units.gridUnit * 2.5
        anchors.rightMargin: Kirigami.Units.smallSpacing * 2
        anchors.topMargin: Kirigami.Units.smallSpacing / 2
        visible: epItem.expanded && epItem.hasDetails
        spacing: Kirigami.Units.smallSpacing

        PlasmaComponents3.Label {
            Layout.fillWidth: true
            text: epItem.notes
            // Untrusted feed content — PLAIN TEXT ONLY, never rich/styled.
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            opacity: 0.8
            font.pointSize: Kirigami.Theme.smallFont.pointSize
        }

        // Tappable chapter timestamps — seek straight into the episode.
        Flow {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing
            visible: epItem.downloaded && epItem.noteStamps.length > 0
            Repeater {
                model: epItem.noteStamps
                QQC2.Button {
                    required property var modelData
                    text: modelData.label
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                    onClicked: {
                        // Already the playing track: seek now. Otherwise start
                        // AND arm the deferred seek — an immediate position
                        // write is lost while the new source loads.
                        if (epItem.isThisPlaying)
                            playMusic.position = modelData.sec * 1000
                        else
                            root.playPodcastEpisodeAt(epItem.localUrl, epItem.shownTitle,
                                                      epItem.epKey, modelData.sec, epItem.episodeArt)
                    }
                }
            }
        }

        // Links from the notes — each opens externally, gated by HostGuard.
        Repeater {
            model: epItem.noteLinks
            PlasmaComponents3.Label {
                required property var modelData
                Layout.fillWidth: true
                text: modelData
                textFormat: Text.PlainText
                elide: Text.ElideRight
                maximumLineCount: 1
                color: root.accentText
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.openExternalLink(parent.text)
                }
            }
        }
    }
    }
}

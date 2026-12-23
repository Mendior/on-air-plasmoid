/*
 *  SPDX-FileCopyrightText: 2022-2023 Yuri Saurov <dr@i-glu4it.ru>
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.plasma.core as PlasmaCore
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import org.kde.kcmutils as KCM
import org.kde.iconthemes as KIconThemes
import Qt.labs.platform as Labs
import ".." as OnAir
import "../ColorLogic.js" as ColorLogic
import "../PathLogic.js" as PathLogic
import "../PodcastLogic.js" as PodcastLogic

KCM.SimpleKCM {
    id: root
    property alias cfg_lastplay: middleLastPlay.checked
    property alias cfg_speedfactor: slider.speedFactor
    property alias cfg_defaultVolume: volumeSlider.value
    property alias cfg_fadeEnabled: fadeCheck.checked
    property alias cfg_fadeDuration: fadeDurationSpin.value
    property alias cfg_evenLoudness: evenLoudnessCheck.checked
    property alias cfg_albumArtEnabled: albumArtCheck.checked
    property alias cfg_blurBackdrop: blurCheck.checked
    property alias cfg_mprisEnabled: mprisCheck.checked
    property alias cfg_preventSleep: preventSleepCheck.checked
    property alias cfg_autoBitrate: autoBitrateCheck.checked
    property alias cfg_autoHeal: autoHealCheck.checked
    property alias cfg_reportClicks: reportClicksCheck.checked
    // Two keys for one answer: followSystemAccent is from before the Accent
    // list existed, and a config can still hold a yes there under accentMode
    // 0. Both controls show _accent, the reading the player uses too, and a
    // choice in either writes both keys. Left as it was, the old yes would
    // outvote a later "On Air green", and a version from before the list
    // reads nothing else.
    property bool cfg_followSystemAccent: false
    property int cfg_accentMode: 0
    readonly property int _accent: ColorLogic.accentMode(cfg_accentMode, cfg_followSystemAccent)
    function _chooseAccent(mode) {
        cfg_accentMode = mode
        cfg_followSystemAccent = (mode === 1)
    }
    property alias cfg_saveOnBattery: batteryCheck.checked
    property alias cfg_aiHelperEnabled: aiCheck.checked
    property alias cfg_downloadDir: dirField.text
    property alias cfg_simpleView: simpleViewCheck.checked
    property alias cfg_showMusicTab: musicTabCheck.checked
    property alias cfg_showPodcastsTab: podcastsTabCheck.checked
    property alias cfg_showTimersTab: timersTabCheck.checked
    property alias cfg_showSearchRow: searchRowCheck.checked
    property alias cfg_showDiscoveryRow: discoveryRowCheck.checked
    property alias cfg_showExtraDirectories: extraDirectoryCheck.checked
    property alias cfg_showLiveSongSearch: liveSongCheck.checked
    property alias cfg_showReorderHandles: reorderCheck.checked
    property alias cfg_compactRows: compactRowsCheck.checked
    property alias cfg_showStationsTab: stationsTabCheck.checked
    property alias cfg_showPlayingTab: playingTabCheck.checked
    property alias cfg_rememberLastTab: rememberTabCheck.checked
    property alias cfg_autoSwitchToPlaying: autoPlayingCheck.checked
    property alias cfg_showBitrateBadge: bitrateCheck.checked
    property alias cfg_showCoverArt: coverCheck.checked
    property string cfg_downloadFormat
    property string cfg_icon
    property alias cfg_panelShowTrack: panelTrackCheck.checked
    property alias cfg_panelTextWidth: panelTextWidthSpin.value

    // cfg_defaultVolume is a SNAPSHOT taken when the dialog opened. The
    // popup's volume knob writes the real key while this page sits here, and
    // Apply then wrote the stale copy back over it — the same trap the station
    // list closed with its _lastSynced guard. A slider the user has not moved
    // follows the live value; one they have moved keeps their edit.
    property real _volumeSynced: -1
    Component.onCompleted: _volumeSynced = cfg_defaultVolume
    Connections {
        target: plasmoid.configuration
        function onDefaultVolumeChanged() {
            const live = plasmoid.configuration.defaultVolume
            if (root.cfg_defaultVolume === root._volumeSynced) root.cfg_defaultVolume = live
            root._volumeSynced = live
        }
    }

    // A folder that cannot be made or written to is said under the field right
    // away, not by the first recording that fails. Asked once the typing
    // pauses, because "/h" and "/ho" on the way to a home folder cannot be
    // written either.
    property bool folderRefused: false
    property string _folderAsked: ""
    property int _folderSeq: 0
    function _checkFolder() {
        const home = PathLogic.localPath(Labs.StandardPaths.writableLocation(Labs.StandardPaths.HomeLocation).toString())
        _folderAsked = PathLogic.folderCheckCommand(PathLogic.absoluteDir(dirField.text, home),
                                                    PodcastLogic.shQuote, ++_folderSeq)
        // An empty field means the default folder, which is not asked about.
        if (_folderAsked === "") folderRefused = false
        else folderShell.connectSource(_folderAsked)
    }
    Timer {
        id: folderPause
        interval: 400
        onTriggered: root._checkFolder()
    }
    OnAir.CommandRunner {
        id: folderShell
        onNewData: (source, data) => {
            disconnectSource(source)
            if (source === root._folderAsked) root.folderRefused = data["exit code"] === 1
        }
    }


    FittingForm {
        QQC2.CheckBox {
            id: simpleViewCheck
            Kirigami.FormData.label: i18n("Layout:")
            text: i18n("Simple view")
        }
        QQC2.Label {
            text: i18n("Show only Stations and Playing. Turn this off to restore your usual layout.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        Item {
            Kirigami.FormData.label: i18n("Colours")
            Kirigami.FormData.isSection: true
        }

        // Three answers rather than a colour picker: every shade has to
        // stay readable on both light and dark Plasma schemes, and one
        // that nobody measured is a promise the widget cannot keep.
        QQC2.ComboBox {
            id: accentModeBox
            Kirigami.FormData.label: i18n("Accent:")
            model: [i18n("On Air green"), i18n("System accent colour"), i18n("Plain — no colour of its own")]
            currentIndex: root._accent
            onActivated: root._chooseAccent(currentIndex)
        }

        Item {
            Kirigami.FormData.label: i18n("Tabs")
            Kirigami.FormData.isSection: true
            visible: !simpleViewCheck.checked
        }

        // The individual choices belong to the regular layout. Hide them
        // while the player uses its two fixed tabs, keeping their values.
        QQC2.CheckBox {
            id: stationsTabCheck
            visible: !simpleViewCheck.checked
            Kirigami.FormData.label: i18n("Show:")
            text: i18n("Stations")
        }
        QQC2.CheckBox {
            id: playingTabCheck
            visible: !simpleViewCheck.checked
            text: i18n("Playing")
        }
        QQC2.CheckBox {
            id: musicTabCheck
            visible: !simpleViewCheck.checked
            text: i18n("My Music")
        }
        QQC2.CheckBox {
            id: podcastsTabCheck
            visible: !simpleViewCheck.checked
            text: i18n("Podcasts")
        }
        QQC2.CheckBox {
            id: timersTabCheck
            visible: !simpleViewCheck.checked
            text: i18n("Timers")
        }

        Item {
            Kirigami.FormData.label: i18n("Stations page")
            Kirigami.FormData.isSection: true
        }

        // Both asked for in Discussions by someone who listens to their own
        // handful of stations: the search field and the discovery row are
        // the door to the world catalogue, and the reorder controls earn
        // their width on a long list — but neither is worth its space to a
        // listener who set their stations up once. On by default: nobody's
        // widget changes unless they ask.
        QQC2.CheckBox {
            id: searchRowCheck
            visible: !simpleViewCheck.checked
            Kirigami.FormData.label: i18n("Show:")
            text: i18n("Search field")
        }
        QQC2.CheckBox {
            id: discoveryRowCheck
            visible: !simpleViewCheck.checked
            text: i18n("Discovery row (Trending, country, genres)")
        }
        QQC2.CheckBox {
            id: extraDirectoryCheck
            visible: !simpleViewCheck.checked
            text: i18n("Show additional station directories")
            checked: true
        }
        QQC2.CheckBox {
            id: liveSongCheck
            visible: !simpleViewCheck.checked
            text: i18n("Search for a song on the radio")
        }
        QQC2.CheckBox {
            id: reorderCheck
            visible: !simpleViewCheck.checked
            text: i18n("Reorder and remove controls on each row")
        }
        QQC2.CheckBox {
            id: compactRowsCheck
            Kirigami.FormData.label: i18n("Layout:")
            text: i18n("Compact rows (three-quarter height)")
        }

        Item {
            Kirigami.FormData.label: i18n("Playing page")
            Kirigami.FormData.isSection: true
        }

        QQC2.CheckBox {
            id: coverCheck
            Kirigami.FormData.label: i18n("Show:")
            text: i18n("Cover picture")
        }
        QQC2.CheckBox {
            id: bitrateCheck
            text: i18n("Bitrate badge")
        }
        QQC2.CheckBox {
            id: rememberTabCheck
            visible: !simpleViewCheck.checked
            Kirigami.FormData.label: i18n("On opening:")
            text: i18n("Return to the tab I was last on")
        }
        QQC2.CheckBox {
            id: autoPlayingCheck
            Kirigami.FormData.label: i18n("While playing:")
            text: i18n("Jump to Playing soon after a station starts")
        }

        QQC2.Button {
            Kirigami.FormData.label: i18n("Everything back:")
            visible: !simpleViewCheck.checked
            icon.name: "edit-undo"
            text: i18n("Show all of it again")
            // The way out of a widget somebody switched down to nothing —
            // one button, no memory required of which switch did what.
            onClicked: {
                stationsTabCheck.checked = true;
                playingTabCheck.checked = true;
                musicTabCheck.checked = true;
                podcastsTabCheck.checked = true;
                timersTabCheck.checked = true;
                searchRowCheck.checked = true;
                discoveryRowCheck.checked = true;
                reorderCheck.checked = true;
                coverCheck.checked = true;
                bitrateCheck.checked = true;
            }
        }

        Item {
            Kirigami.FormData.label: i18n("Panel")
            Kirigami.FormData.isSection: true
        }

        Flow {
            Kirigami.FormData.label: i18n("Panel icon:")
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing

            QQC2.Button {
                id: iconButton
                // The icon may be a picture from the disk, and then its whole path stands here
                width: Math.min(implicitWidth, parent.width)
                icon.name: root.cfg_icon
                text: root.cfg_icon
                onClicked: iconPicker.open()
                KIconThemes.IconDialog {
                    id: iconPicker
                    onIconNameChanged: if (iconName !== "") root.cfg_icon = iconName
                }
            }

            QQC2.Button {
                text: i18n("Reset")
                icon.name: "edit-undo"
                enabled: root.cfg_icon !== "audio-radio-symbolic"
                onClicked: root.cfg_icon = "audio-radio-symbolic"
            }
        }

        // Said plainly, because the alternative is a listener staring at an
        // empty panel with nothing to go on. Reported from openSUSE: the
        // default name is Breeze's own, and a different icon theme simply
        // does not carry it.
        QQC2.Label {
            visible: iconProbe.status === Kirigami.Icon.Error
            text: i18n("Your icon theme does not have this icon — the widget is using its own.")
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 20
            opacity: 0.75
            font: Kirigami.Theme.smallFont

            // Kept at zero opacity rather than visible:false. Measured on
            // this stack, both forms load and report Error for a missing
            // name — the icon loader does not care about visibility — but
            // a probe that stays in the scene never invites that doubt.
            Kirigami.Icon {
                id: iconProbe
                source: root.cfg_icon
                opacity: 0
                width: Kirigami.Units.iconSizes.small
                height: width
            }
        }

        // Artist over title to the right of the icon (GitHub #14). Only on
        // a horizontal panel and only while the widget is on, so an idle
        // widget keeps the square it always had.
        QQC2.CheckBox {
            id: panelTrackCheck
            Kirigami.FormData.label: i18n("Now playing:")
            text: i18n("Show artist and title next to the icon")
        }
        RowLayout {
            Kirigami.FormData.label: i18n("Maximum text width:")
            enabled: panelTrackCheck.checked
            spacing: Kirigami.Units.smallSpacing

            OnAir.NumberBox {
                id: panelTextWidthSpin
                Accessible.name: i18n("Maximum text width")
                from: 4
                to: 40
            }
            // The setting counts in the theme's grid units, which follow
            // the font. Pixels are what a person can hold against a panel.
            QQC2.Label {
                text: i18nc("@info a width in pixels, after a number box", "about %1 px",
                            panelTextWidthSpin.value * Kirigami.Units.gridUnit)
                opacity: 0.75
            }
        }

        Item {
            Kirigami.FormData.label: i18n("Audio")
            Kirigami.FormData.isSection: true
        }

        ColumnLayout {
            Kirigami.FormData.label: i18n("Default volume:")
            Kirigami.FormData.buddyFor: volumeSlider

            QQC2.Slider {
                id: volumeSlider
                Accessible.name: i18n("Default volume")
                Layout.fillWidth: true
                from: 0
                to: 100
                stepSize: 1
                snapMode: QQC2.Slider.SnapAlways
                // A tick for every step says nothing. Same way as on the seek bar.
                Component.onCompleted: if (background && "activeControl" in background) background["activeControl"] = ""
            }
            QQC2.Label {
                text: Math.round(volumeSlider.value) + "%"
                opacity: 0.7
            }
        }

        QQC2.CheckBox {
            id: fadeCheck
            Kirigami.FormData.label: i18n("Smooth fade:")
            text: i18n("Fade volume when changing stations")
        }

        OnAir.NumberBox {
            id: fadeDurationSpin
            Kirigami.FormData.label: i18n("Fade duration (ms):")
            Accessible.name: i18n("Fade duration (ms)")
            from: 0
            to: 2000
            stepSize: 50
            enabled: fadeCheck.checked
        }

        QQC2.CheckBox {
            id: evenLoudnessCheck
            Kirigami.FormData.label: i18n("Loudness:")
            text: i18n("Even out loudness between stations")
        }
        QQC2.Label {
            text: i18n("Saved stations that are louder than the rest are turned down on this computer; to learn how loud a station is, it is listened to in the background for 20 seconds, at most once a day.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        QQC2.CheckBox {
            id: autoBitrateCheck
            Kirigami.FormData.label: i18n("Stream quality:")
            text: i18n("Automatically switch to the highest-bitrate variant of a station")

            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: i18n("Looks the station up on radio-browser.info and picks the best-quality stream URL")
        }

        QQC2.CheckBox {
            id: autoHealCheck
            text: i18n("Find a station's new address when its stream dies")

            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: i18n("Stations move servers; when playback fails, the station is looked up on radio-browser.info and the address it is reachable at now is saved to your list")
        }

        QQC2.CheckBox {
            id: reportClicksCheck
            text: i18n("Count my listening in the worldwide station catalog")

            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: i18n("When a station starts playing, a click is reported to radio-browser.info — the request carries the station id only, no account or personal data is added; popular stations become easier to find for everyone")
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
        }

        Item {
            Kirigami.FormData.label: i18n("Visuals")
            Kirigami.FormData.isSection: true
        }

        QQC2.CheckBox {
            id: albumArtCheck
            Kirigami.FormData.label: i18n("Album art:")
            text: i18n("Look up cover art online (Deezer, iTunes)")
        }

        QQC2.CheckBox {
            id: blurCheck
            Kirigami.FormData.label: i18n("Backdrop:")
            text: i18n("Blurred album art behind now playing")
            enabled: albumArtCheck.checked
        }

        QQC2.CheckBox {
            id: accentCheck
            Kirigami.FormData.label: i18n("Accent colour:")
            text: i18n("Follow the system accent colour instead of the built-in emerald")
            // The Accent list's second answer as a box of its own, from
            // before there was a list. It shows and writes what the list does.
            checked: root._accent === 1
            onToggled: root._chooseAccent(checked ? 1 : 0)
        }

        QQC2.CheckBox {
            id: batteryCheck
            Kirigami.FormData.label: i18n("On battery:")
            text: i18n("Hold the animations still and check less often")
        }

        QQC2.Label {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 22
            text: i18n("Unplugged, the record stops spinning and the equalizer bars hold still; background checks slow down. Sound and every control work exactly as before. The system's power-saver profile counts too.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.Wrap
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
        }

        Item {
            Kirigami.FormData.label: i18n("Integration")
            Kirigami.FormData.isSection: true
        }

        QQC2.CheckBox {
            id: mprisCheck
            Kirigami.FormData.label: i18n("System integration:")
            text: i18n("Allow control via media keys (MPRIS)")
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
        }

        Item {
            Kirigami.FormData.label: i18n("Downloads")
            Kirigami.FormData.isSection: true
        }

        QQC2.ComboBox {
            id: formatCombo
            Kirigami.FormData.label: i18n("Format:")
            model: [
                { value: "best", text: i18n("Best quality (no re-encode)") },
                { value: "mp3",  text: i18n("MP3") },
                { value: "opus", text: i18n("Opus") },
                { value: "mp4",  text: i18n("MP4 (video)") }
            ]
            textRole: "text"
            valueRole: "value"
            Component.onCompleted: currentIndex = Math.max(0, indexOfValue(root.cfg_downloadFormat))
            onActivated: root.cfg_downloadFormat = currentValue
        }

        QQC2.TextField {
            id: dirField
            Kirigami.FormData.label: i18n("Save to folder:")
            // The folder an empty field really means, from the same rule the
            // widget downloads by. Without a music folder at all the widget
            // falls back to its runtime directory, which is no name to offer
            // anybody; the conventional one stands in for the hint only.
            placeholderText: {
                const home = PathLogic.localPath(Labs.StandardPaths.writableLocation(Labs.StandardPaths.HomeLocation).toString())
                const music = Labs.StandardPaths.writableLocation(Labs.StandardPaths.MusicLocation).toString()
                return PathLogic.shownDir(PathLogic.defaultDir(music, home + "/Music"), home)
            }
            Layout.fillWidth: true
            onTextChanged: {
                root._folderAsked = ""
                folderPause.restart()
            }
        }
        QQC2.Label {
            visible: root.folderRefused
            text: i18n("Recordings and downloads cannot be saved in this folder.")
            font: Kirigami.Theme.smallFont
            color: ColorLogic.readable(Kirigami.Theme.negativeTextColor, Kirigami.Theme.backgroundColor, "")
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 22
        }

        QQC2.CheckBox {
            id: aiCheck
            Kirigami.FormData.label: i18n("Title cleanup:")
            text: i18n("Use Claude CLI to clean up messy titles before download (optional)")
        }

        Kirigami.Separator {
            Kirigami.FormData.isSection: true
        }

        Item {
            Kirigami.FormData.label: i18n("Behavior")
            Kirigami.FormData.isSection: true
        }

        QQC2.CheckBox {
            id: preventSleepCheck
            text: i18n("Keep the computer awake during playback")
            enabled: sleepControl.supported
            Accessible.description: enabled ? i18n("The screen can still lock.") : sleepRequirement.text
            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: Accessible.description
            OnAir.PlaybackSleepControl { id: sleepControl }
        }

        QQC2.Label {
            id: sleepRequirement
            visible: !sleepControl.supported
            text: i18n("Requires KDE Frameworks 6.23 or later.")
            font: Kirigami.Theme.smallFont
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        ColumnLayout {
            Kirigami.FormData.label: i18n("Scrolling text speed:")
            Kirigami.FormData.buddyFor: slider

            QQC2.Slider {
                id: slider
                Accessible.name: i18n("Scrolling text speed")
                property double speedFactor
                Layout.fillWidth: true
                from: -1.5
                to: 1.5
                stepSize: 0.25
                snapMode: QQC2.Slider.SnapAlways
                value: -(Math.log(speedFactor) / Math.log(2))
                onMoved: {
                    speedFactor = 1.0 / Math.pow(2, value)
                }
                // Thirteen steps, the same bare groove.
                Component.onCompleted: if (background && "activeControl" in background) background["activeControl"] = ""
            }

            RowLayout {
                QQC2.Label { text: i18n("Slower") }
                Item { Layout.fillWidth: true }
                QQC2.Label { text: i18n("Faster") }
            }
        }

        QQC2.CheckBox {
            id: middleLastPlay
            Kirigami.FormData.label: i18n("Panel click:")
            text: i18n("Middle click to toggle last station")
            enabled: plasmoid.formFactor !== PlasmaCore.Types.Planar

            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.text: i18n("Middle-click the panel icon to play or stop the last station")
        }
    }
}

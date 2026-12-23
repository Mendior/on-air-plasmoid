/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Everything the widget does BY ITSELF, each behind its own switch — the
// automations live here so nobody has to discover a checkbox inside a
// popup to find out why episodes appear (or disappear) on their disk.

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

import ".." as OnAir
import "../RecLogic.js" as RecLogic

KCM.SimpleKCM {
    id: root

    // A plain property, not an alias: currentValue is read-only, and the
    // dialog host must be able to SET the stored value on load.
    property int cfg_podcastAutoRefreshHours: 12
    property alias cfg_autoRetry: autoRetryCheck.checked
    property alias cfg_autoRetryKnocks: autoRetryKnocks.value
    property alias cfg_podcastAutoDownload: autoDownload.checked
    property alias cfg_podcastAutoClean: autoClean.checked
    property alias cfg_podcastContinuous: continuous.checked
    property alias cfg_podcastSkipSilence: skipSilence.checked
    property alias cfg_syncAutoCare: autoCare.checked
    // The popup's sync switches write syncAutoCare directly; with this page
    // open, Apply wrote its opening snapshot back over that choice. An
    // untouched box follows the live value, a touched one keeps the edit.
    property bool _autoCareSynced: false
    Component.onCompleted: _autoCareSynced = cfg_syncAutoCare
    Connections {
        target: plasmoid.configuration
        function onSyncAutoCareChanged() {
            const live = plasmoid.configuration.syncAutoCare
            if (root.cfg_syncAutoCare === root._autoCareSynced) root.cfg_syncAutoCare = live
            root._autoCareSynced = live
        }
    }
    // "Set the delay by ear" in the output menu. The engine runs no check of
    // its own while that is on, so the box below is greyed and says why. It
    // is read live and has no cfg_ key here: the menu can flip it while this
    // dialog is open, and Apply would write an opening snapshot back over it.
    readonly property bool _byEar: plasmoid.configuration.syncManualOnly === true
    property alias cfg_timeshiftEnabled: tsEnabled.checked
    property alias cfg_timeshiftWindowMin: tsWindow.value

    // Wrapped like every other settings page. A bare FormLayout has no
    // title property for Plasma to set, and no scroll area — so this page
    // alone came up without the header the others have, and its last
    // switch went out of reach in a shortened window.
    FittingForm {

        Kirigami.Separator {
            Kirigami.FormData.label: i18n("Podcasts")
            Kirigami.FormData.isSection: true
        }

        QQC2.ComboBox {
            id: refreshHours
            Kirigami.FormData.label: i18n("Check the shows for new episodes:")
            textRole: "text"
            valueRole: "value"
            model: [
                { text: i18n("Never"), value: 0 },
                { text: i18n("Every 6 hours"), value: 6 },
                { text: i18n("Every 12 hours"), value: 12 },
                { text: i18n("Once a day"), value: 24 }
            ]
            currentIndex: {
                for (var i = 0; i < model.length; i++)
                    if (model[i].value === root.cfg_podcastAutoRefreshHours) return i
                return 2
            }
            onActivated: root.cfg_podcastAutoRefreshHours = currentValue
        }

        QQC2.CheckBox {
            id: autoDownload
            Kirigami.FormData.label: i18n("New episodes:")
            text: i18n("Download the newest one automatically")
        }
        QQC2.Label {
            text: i18n("When a check finds a show has something new, its newest episode is queued for download — ready before the commute, no taps needed.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        QQC2.CheckBox {
            id: autoClean
            Kirigami.FormData.label: i18n("Storage:")
            text: i18n("Quietly remove old played downloads")
        }
        QQC2.Label {
            text: i18n("Played episodes older than three days go, and past ten files per show the oldest played go. An unheard episode is never touched.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        QQC2.CheckBox {
            id: continuous
            Kirigami.FormData.label: i18n("Listening:")
            text: i18n("Continue the show when an episode ends")
        }

        QQC2.CheckBox {
            id: skipSilence
            text: i18n("Skip stretches of dead air in episodes")
        }

        Kirigami.Separator {
            Kirigami.FormData.label: i18n("Speaker sync")
            Kirigami.FormData.isSection: true
        }

        // Greyed, not unticked: the tick is cfg_syncAutoCare itself, and the
        // choice has to be there again when tuning by ear is switched off.
        QQC2.CheckBox {
            id: autoCare
            Kirigami.FormData.label: i18n("Auto-care:")
            text: i18n("Keep sync tuned automatically")
            enabled: !root._byEar
            Accessible.description: root._byEar ? byEarNote.text : ""
        }
        // The reason is the menu's switch by the name it has there.
        RowLayout {
            visible: root._byEar
            spacing: Kirigami.Units.smallSpacing
            Layout.fillWidth: true
            Kirigami.Icon {
                source: "dialog-information"
                implicitWidth: Kirigami.Units.iconSizes.small
                implicitHeight: Kirigami.Units.iconSizes.small
            }
            QQC2.Label {
                id: byEarNote
                text: i18n("Set the delay by ear (no microphone)")
                font: Kirigami.Theme.smallFont
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                Layout.maximumWidth: Kirigami.Units.gridUnit * 22
            }
        }
        QQC2.Label {
            text: i18n("Listens with the microphone every few minutes while music is playing and quietly re-tunes the sync when the speakers have drifted apart. The check rides on a tone too high to hear — the music keeps playing and most people hear nothing. It runs only while a Bluetooth speaker is in the group, never during a recording or an alarm, and audio never leaves this computer.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        Kirigami.Separator {
            Kirigami.FormData.label: i18n("Live radio")
            Kirigami.FormData.isSection: true
        }

        QQC2.CheckBox {
            id: autoRetryCheck
            Kirigami.FormData.label: i18n("When a stream dies:")
            text: i18n("Try to get it back")
        }
        QQC2.Label {
            text: i18n("A station that goes quiet is tried again at widening intervals: half a minute, then a minute, then two. A stream that really dropped is back well inside that. If it is still silent afterwards the widget lets it go and stays quiet — it will not put the station on again by itself when your connection returns later, and that part is the whole point. Turn this off and a dead stream stops at once, the way most players behave. An alarm is bound by none of it: a wake-up keeps trying.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }
        // The count the text above describes. It was a setting with no control:
        // the release notes told people to set autoRetryKnocks to 0 "in the
        // widget's configuration", and there was nowhere to do it.
        OnAir.NumberBox {
            id: autoRetryKnocks
            Kirigami.FormData.label: i18n("Tries:")
            enabled: autoRetryCheck.checked
            from: 0
            to: 10
            textFromValue: function(v) { return v === 0 ? i18n("Until it answers") : String(v) }
            valueFromText: function(t) { var n = parseInt(t, 10); return n > 0 ? Math.min(10, n) : 0 }
            Accessible.name: i18n("How many times a quiet station is tried again")
            // As wide as its widest value, always. Sized by its own text it
            // measured 148 px at "Until it answers" and 120 px at "1", so the
            // arrows moved out from under the pointer: seven clicks on "up"
            // from 0 gave 1, the other six went into the text.
            Layout.preferredWidth: Math.max(implicitWidth, triesWidest.implicitWidth)
        }
        // Never shown. The style decides how wide a spin box is, and the
        // only honest measure of "wide enough for Until it answers" is a
        // spin box saying it.
        OnAir.NumberBox {
            id: triesWidest
            visible: false
            from: autoRetryKnocks.from
            to: autoRetryKnocks.to
            value: 0
            textFromValue: function(v, locale) { return autoRetryKnocks.textFromValue(v, locale) }
        }

        QQC2.CheckBox {
            id: tsEnabled
            Kirigami.FormData.label: i18n("Timeshift:")
            text: i18n("Pause live radio")
        }
        QQC2.Label {
            text: i18n("While a station plays, a rolling copy of the broadcast is kept on this computer. Pause parks it; Play picks up within a few seconds of where you paused, behind live, and one tap on the pill catches back up. Stay paused longer than the buffer holds and buffering stops: what was kept plays out, then live radio returns. Stop, or a change of station, deletes the copy, and it never leaves this machine.")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            wrapMode: Text.WordWrap
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
        }

        OnAir.NumberBox {
            id: tsWindow
            Kirigami.FormData.label: i18n("Buffer up to:")
            Accessible.name: i18n("Buffer up to")
            enabled: tsEnabled.checked
            from: 5
            to: 240
            stepSize: 5
            textFromValue: function(v) { return i18n("%1 min", v) }
            valueFromText: function(t) { return RecLogic.typedMinutes(t, 60) }
        }
    }
}

// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3

RowLayout {
    id: controls
    required property bool directoriesAvailable
    required property bool extraDirectories
    required property bool songSearchAvailable
    signal selectDirectory(bool extra)
    signal searchSongs()
    visible: directoriesAvailable || songSearchAvailable
    spacing: Kirigami.Units.smallSpacing

    PlasmaComponents3.ToolButton {
        id: directoryButton
        objectName: "stationDirectoryButton"
        visible: controls.directoriesAvailable
        onVisibleChanged: if (!visible) directoryMenu.close()
        icon.name: "view-list-details"
        Accessible.name: i18n("Station directory")
        PlasmaComponents3.ToolTip {
            text: i18n("%1 (%2)", i18n("Station directory"), controls.extraDirectories
                       ? "IPRD, Icecast, laut.fm" : "Radio Browser")
        }
        onClicked: directoryMenu.open()
        QQC2.Menu {
            id: directoryMenu
            y: directoryButton.height
            QQC2.MenuItem {
                text: "Radio Browser"
                checkable: true
                checked: !controls.extraDirectories
                onTriggered: {
                    controls.selectDirectory(false)
                    checked = Qt.binding(() => !controls.extraDirectories)
                }
            }
            QQC2.MenuItem {
                text: i18n("%1 (%2)", i18n("More directories"), "IPRD, Icecast, laut.fm")
                checkable: true
                checked: controls.extraDirectories
                onTriggered: {
                    controls.selectDirectory(true)
                    checked = Qt.binding(() => controls.extraDirectories)
                }
            }
        }
    }
    PlasmaComponents3.ToolButton {
        objectName: "liveSongSearchButton"
        visible: controls.songSearchAvailable
        icon.name: "edit-find"
        Accessible.name: i18n("Search for a song on the radio")
        PlasmaComponents3.ToolTip { text: i18n("Search for a song on the radio") }
        onClicked: if (controls.songSearchAvailable) controls.searchSongs()
    }
}

// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3

// Keep the actions in the station list so a missed notification is harmless.
Rectangle {
    id: notice
    required property string station
    required property string detail
    required property bool canSearch
    signal retry()
    signal similar()
    signal keep()

    implicitHeight: body.implicitHeight + 4 * Kirigami.Units.smallSpacing
    radius: Kirigami.Units.smallSpacing
    color: Qt.alpha(Kirigami.Theme.neutralTextColor, 0.09)
    border.color: Qt.alpha(Kirigami.Theme.neutralTextColor, 0.32)

    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: Kirigami.Units.smallSpacing * 2
        spacing: Kirigami.Units.smallSpacing

        RowLayout {
            Layout.fillWidth: true
            Kirigami.Icon {
                source: "network-disconnect"
                Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                Layout.preferredHeight: Layout.preferredWidth
                color: Kirigami.Theme.neutralTextColor
                isMask: true
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                PlasmaComponents3.Label {
                    Layout.fillWidth: true
                    text: notice.station
                    textFormat: Text.PlainText
                    font.bold: true
                    elide: Text.ElideRight
                }
                PlasmaComponents3.Label {
                    Layout.fillWidth: true
                    text: notice.detail
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    font.pointSize: Kirigami.Theme.smallFont.pointSize
                }
            }
            PlasmaComponents3.ToolButton {
                objectName: "keepStation"
                icon.name: "dialog-close"
                Accessible.name: i18n("Keep station")
                PlasmaComponents3.ToolTip { text: i18n("Stop retrying and keep this station in your list") }
                onClicked: notice.keep()
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columnSpacing: Kirigami.Units.smallSpacing
            rowSpacing: columnSpacing
            columns: again.implicitWidth + find.implicitWidth + columnSpacing <= width ? 2 : 1
            PlasmaComponents3.Button {
                id: again
                objectName: "retryStation"
                Layout.fillWidth: true
                icon.name: "view-refresh"
                text: i18n("Try again")
                onClicked: notice.retry()
            }
            PlasmaComponents3.Button {
                id: find
                objectName: "similarStations"
                visible: notice.canSearch
                Layout.fillWidth: true
                icon.name: "edit-find"
                text: i18n("Find similar")
                onClicked: notice.similar()
            }
        }
    }
}

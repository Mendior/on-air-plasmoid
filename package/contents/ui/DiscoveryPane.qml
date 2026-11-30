// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3

Flickable {
    id: pane

    default property alias buttons: chipFlow.data
    required property real pageHeight

    Layout.fillWidth: true
    Layout.preferredHeight: contentHeight
    Layout.maximumHeight: Math.floor(pageHeight / 3)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    flickableDirection: Flickable.VerticalFlick
    contentWidth: width
    contentHeight: chipFlow.implicitHeight

    readonly property Flow chips: Flow {
        id: chipFlow
        parent: pane.contentItem
        width: Math.max(0, pane.width - bar.implicitWidth)
        spacing: Kirigami.Units.smallSpacing
    }
    PlasmaComponents3.ScrollBar.vertical: PlasmaComponents3.ScrollBar { id: bar }

    Connections {
        target: pane.Window.window
        function onActiveFocusItemChanged() {
            const button = pane.Window.window.activeFocusItem
            if (!button || button.parent !== chipFlow) return
            if (button.y < pane.contentY) pane.contentY = button.y
            else if (button.y + button.height > pane.contentY + pane.height)
                pane.contentY = button.y + button.height - pane.height
        }
    }
}

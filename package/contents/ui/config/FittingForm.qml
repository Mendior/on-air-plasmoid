/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// A settings form that stays inside its window. A check box is as wide as its
// text, and a longer language or a larger font took the whole form out of the
// window with it. Told to fill the form, the text wraps. The click area stays
// as wide as the text, up to the 32 units a form of one column gives itself.

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.FormLayout {
    Component.onCompleted: {
        for (const item of children) {
            if (item instanceof QQC2.CheckBox)
                item.Layout.maximumWidth = Qt.binding(() => Math.min(Math.ceil(item.implicitWidth), Kirigami.Units.gridUnit * 32))
            if (item instanceof QQC2.CheckBox || item instanceof QQC2.Label) item.Layout.fillWidth = true
        }
    }
}

/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// A number box that is typed into. The old number is selected whenever the
// keyboard comes to the box, by Tab or by a click, so what is typed replaces
// it. A click used to put the cursor beside the old number: 55 typed into an
// alarm volume of 40% gave 100%, and 90 behind "60 min" ten hours.
import QtQuick
import QtQuick.Controls as QQC2

QQC2.SpinBox {
    id: box

    function _selectNumber(shown) {
        const field = contentItem as TextInput
        // A digit typed in the meantime belongs to the new number.
        if (field.activeFocus && field.text === shown) field.selectAll()
    }

    Connections {
        target: box.contentItem
        function onActiveFocusChanged() {
            const shown = (box.contentItem as TextInput).text
            box._selectNumber(shown)
            // Again once the click is over: it may place its cursor after this signal.
            Qt.callLater(box._selectNumber, shown)
        }
    }
}

/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtQuick
import "ViewLogic.js" as ViewLogic

// A trash can that deletes on the second click. The first one turns it red.
// A click pressed within the double-click time of the one before, half a
// second at the most, is the same gesture, so a double click on a row leaves
// the question standing. A button that goes away takes its question with it,
// and an unseen one asks nothing. The question is about what `about` names,
// not about the place on screen: when a list read from a folder gives a row
// another file, the question ends. Every one of them asks in the same words.
CircleButton {
    id: confirmRoot

    // Armed is only a look: the button stays a button, not a checkbox
    property bool armed: false
    // False while a click takes nothing away, and then it acts at once.
    property bool asks: true
    // Filled for a reason of its own, under no question.
    property bool lit: false
    // What the tip says while no question is standing.
    property string restingTip: ""
    // What a second click would remove, for a row that can change hands.
    property string about: ""
    // When the last click that asked or answered was pressed.
    property double _lastPressAt: 0
    signal confirmed()

    iconName: "edit-delete"
    iconScale: 0.55
    checked: armed || lit
    checkedColor: armed ? "#E0463C" : root.accent
    checkedIconColor: armed ? "#FFFFFF" : root.accentTextOn
    tooltipText: armed ? i18n("Click again to confirm removal") : restingTip

    onClicked: {
        // Press to press: a double click held on its second press lets go
        // late. A key's click is its own press.
        const at = clickPressedAt || Date.now()
        clickPressedAt = 0
        if (!asks) { confirmed(); return }
        const sameGesture = ViewLogic.sameGesture(_lastPressAt, at, Qt.styleHints.mouseDoubleClickInterval)
        _lastPressAt = at
        if (!armed) {
            armed = visible
            lapse.restart()
        } else if (!sameGesture) {
            armed = false
            confirmed()
        }
    }

    onVisibleChanged: if (!visible) armed = false
    onAboutChanged: armed = false

    Timer { id: lapse; interval: 2500; onTriggered: confirmRoot.armed = false }
}

/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// An hour or a minute of the clock. Every time can be typed and stays as typed;
// the buttons, the arrow keys and the wheel go to the next or previous multiple
// of stepSize. A number that is not a time leaves the box on the time it had.
// The style's own limit made another time of it: 25 typed for the hour left 02,
// because the box reads "02" after the first digit and "025" was refused.
import QtQuick
import "ClockLogic.js" as ClockLogic

NumberBox {
    id: box

    property int _kept: 0      // the time a wrong number goes back to
    property int _typed: -1    // what was just read from the field
    property int _now: 0
    property int _before: 0    // where the box stood before this change
    property int _turned: 0    // wheel slices short of a notch

    textFromValue: function(v) { return ("0" + v).slice(-2) }
    // Wider than any clock, so that the last digit of a wrong number arrives
    // here and can be refused.
    validator: IntValidator { bottom: 0; top: 99 }
    valueFromText: function(text, locale) {
        const read = ClockLogic.typed(Number.fromLocaleString(locale, text), text.length,
                                      box._kept, box.from, box.to)
        box._kept = read.kept
        box._typed = read.value
        Qt.callLater(box._forgetTyped)
        if (read.refused) box._putBack(read.value)
        return read.value
    }

    function _forgetTyped() { _typed = -1 }

    function _putBack(time) {
        const field = contentItem as TextInput
        value = time
        // Qt writes nothing when the value did not move, and its displayText
        // repeats whatever the field says. So write the time first, and only
        // then let the field follow the box again, as the style had it.
        field.text = textFromValue(time)
        field.text = Qt.binding(() => box.displayText)
        field.selectAll()
    }

    Component.onCompleted: { _now = value; _before = value }
    onValueChanged: { _before = _now; _now = value }
    onActiveFocusChanged: if (activeFocus) _kept = value
    // Typing and stepping both arrive here. A typed number is left alone.
    onValueModified: {
        if (value === _typed) return
        const step = ClockLogic.turn(_before, value, _turned, stepSize, from, to, wrap)
        _turned = step.turned
        value = step.value
        _before = step.value
        _kept = step.value
    }
}

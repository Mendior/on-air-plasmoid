// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The wake-up's notice as the desktop gets it: one button, and a press of it
// calls what the alarm handed over. Nothing is sent from here.
import QtQuick
import QtTest
import "../../package/contents/ui"

TestCase {
    id: tc
    name: "AlarmNotice"
    property int pressed: 0
    Component { id: message; AlarmNotice {} }

    function test_the_button_calls_what_the_alarm_handed_over() {
        var notice = createTemporaryObject(message, tc, { actionLabel: "Stop", stopRadio: function() { tc.pressed++ } });
        verify(notice !== null);
        compare(notice.actions.length, 1);
        compare(notice.actions[0].label, "Stop");
        verify(!notice.defaultAction, "a click on the notice itself would stop the radio");
        compare(tc.pressed, 0);
        notice.actions[0].activated();
        compare(tc.pressed, 1);
    }
}

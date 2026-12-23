// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later

import QtQuick
import QtTest
import "../../package/contents/ui"
import "../../package/contents/ui/ViewLogic.js" as ViewLogic

Item {
    id: root
    width: 120
    height: 80
    property color accent: "green"
    property color accentTextOn: "black"
    property int confirmations: 0
    function i18n(s) { return s }

    ConfirmButton {
        id: trash
        anchors.centerIn: parent
        onConfirmed: root.confirmations++
    }

    TestCase {
        name: "ConfirmButton"
        when: windowShown

        readonly property int clickTime: Qt.styleHints.mouseDoubleClickInterval

        function init() {
            trash.visible = true
            wait(clickTime + 50)
            trash.armed = false
            root.confirmations = 0
        }

        function test_the_first_click_only_asks() {
            mouseClick(trash)
            verify(trash.armed)
            compare(root.confirmations, 0)
        }

        function test_a_double_click_is_not_an_answer() {
            mouseDoubleClickSequence(trash)
            compare(root.confirmations, 0)
            verify(trash.armed)
        }

        function test_a_burst_of_clicks_never_answers() {
            for (let i = 0; i < 6; i++) {
                mouseClick(trash)
                wait(clickTime / 4)
            }
            compare(root.confirmations, 0)
        }

        function test_a_click_after_the_double_click_time_confirms_once() {
            mouseClick(trash)
            wait(clickTime + 100)
            mouseClick(trash)
            compare(root.confirmations, 1)
            verify(!trash.armed)
        }

        function test_a_key_held_down_is_one_press() {
            const held = { key: Qt.Key_Return, isAutoRepeat: true, accepted: false }
            trash.forceActiveFocus()
            keyClick(Qt.Key_Return)
            verify(trash.armed)
            wait(clickTime + 100)
            ViewLogic.pressRow(held, trash)
            compare(root.confirmations, 0, "the repeats of one key press deleted")
            keyClick(Qt.Key_Return)
            compare(root.confirmations, 1)
        }

        function test_a_question_goes_with_its_button() {
            mouseClick(trash)
            verify(trash.armed)
            trash.visible = false
            verify(!trash.armed)
            trash.clicked()
            verify(!trash.armed, "a button nobody can see asked")
        }

        // ViewLogic.sameGesture: two presses, one gesture or two.
        function test_a_gesture_is_half_a_second_at_most() {
            const at = 1797900000000
            const same = (gap, system) => ViewLogic.sameGesture(at, at + gap, system)
            compare(same(120, 400), true)
            compare(same(400, 400), false, "at the system's time")
            compare(same(150, 100), false, "a shorter system time is kept")
            compare(same(499, 2000), true, "KDE set to two seconds")
            compare(same(500, 2000), false, "half a second later")
            // A clock set back between them: one press is lost, no file.
            compare(same(-60000, 400), true)
            compare(ViewLogic.sameGesture(0, at, 2000), false, "the first press ever")
        }

        // Time runs from press to press. A button held on the second press of
        // a double click let go long after the double-click time, and that
        // release deleted.
        function test_a_second_press_held_down_is_still_a_double_click() {
            mouseClick(trash)
            wait(clickTime / 2)
            mousePress(trash)
            wait(clickTime)
            mouseRelease(trash)
            compare(root.confirmations, 0, "a double click deleted")
            verify(trash.armed)
        }

        function test_two_presses_far_enough_apart_are_two_clicks() {
            mousePress(trash)
            wait(clickTime * 3 / 4)
            mouseRelease(trash)
            wait(clickTime / 2)
            mouseClick(trash)
            compare(root.confirmations, 1, "the second press was taken for half of a double click")
        }

        // A press dragged off the button leaves nothing behind for the next
        // click, which may come from the keyboard.
        function test_a_press_given_up_is_not_counted() {
            mouseClick(trash)
            wait(clickTime + 100)
            mousePress(trash)
            mouseMove(trash, -50, -50)
            mouseRelease(trash, -50, -50)
            compare(root.confirmations, 0)
            wait(clickTime + 100)
            trash.forceActiveFocus()
            keyClick(Qt.Key_Return)
            compare(root.confirmations, 1)
        }

        // A row given another file under the pointer: the question was about
        // the one before.
        function test_a_question_does_not_outlive_what_it_was_asked_about() {
            trash.about = "/music/one.mp3"
            mouseClick(trash)
            verify(trash.armed)
            trash.about = "/music/two.mp3"
            verify(!trash.armed)
            wait(clickTime + 100)
            mouseClick(trash)
            compare(root.confirmations, 0, "a click answered about another file")
            verify(trash.armed)
        }

        function test_an_unanswered_question_lapses() {
            mouseClick(trash)
            tryCompare(trash, "armed", false, 4000)
            mouseClick(trash)
            compare(root.confirmations, 0, "a click after the lapse answered the old question")
            verify(trash.armed)
        }
    }
}

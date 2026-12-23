// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// What is remembered about the speakers turned down when the combined output
// went away. The levels end up on a command line, so only numbers are taken,
// and the level to give back must survive a second turn down.
import QtQuick
import QtTest

import "../../package/contents/ui/LevelHold.js" as LevelHold

TestCase {
    name: "LevelHold"

    readonly property string one: '[{"sink":"usb_dac","before":"35 35","set":"6 6"}]'

    function test_only_whole_entries_with_numbers_for_levels_are_read() {
        compare(LevelHold.list(one).length, 1);
        var junk = ["", "not json", "{}", "3", '[null]', '[{"sink":"a"}]',
                    '[{"sink":"","before":"1","set":"1"}]',
                    '[{"sink":"a","before":"35; rm -rf ~","set":"6"}]',
                    '[{"sink":"a","before":"35","set":"$(id)"}]',
                    '[{"sink":"a","before":35,"set":6}]'];
        for (var i = 0; i < junk.length; i++)
            compare(LevelHold.list(junk[i]).length, 0, junk[i]);
    }

    function test_the_last_word_about_a_speaker_is_filed() {
        var reply = "MASTER 15\nHELD\tusb_dac\t35 35\t6 6\nHELD\tusb_dac\t35 35\t5 5\n"
                  + "HELD\tbluez_output.AA.1\t40\t6\nHELD\tbroken\tx\t6\n";
        compare(LevelHold.held("", reply),
                '[{"sink":"usb_dac","before":"35 35","set":"5 5"},'
                + '{"sink":"bluez_output.AA.1","before":"40","set":"6"}]');
    }

    function test_a_second_turn_down_keeps_the_first_level() {
        // A second shell that started before the first had answered lowers from
        // where the first one left the speaker.
        compare(LevelHold.held(one, "HELD\tusb_dac\t6 6\t1 1\n"),
                '[{"sink":"usb_dac","before":"35 35","set":"1 1"}]');
        // Turned down again from a level the listener chose: that is the one now.
        compare(LevelHold.held(one, "HELD\tusb_dac\t20 20\t3 3\n"),
                '[{"sink":"usb_dac","before":"20 20","set":"3 3"}]');
    }

    function test_a_reply_that_says_nothing_changes_nothing() {
        compare(LevelHold.held(one, ""), one);
        compare(LevelHold.released(one, "MASTER 40\n"), one);
        compare(LevelHold.held("", ""), "");
    }

    function test_given_back_and_moved_speakers_are_forgotten() {
        var two = LevelHold.held(one, "HELD\tother\t50\t8\n");
        compare(LevelHold.released(two, "FREED\tusb_dac\n"), '[{"sink":"other","before":"50","set":"8"}]');
        compare(LevelHold.released(two, "MOVED\tother\nFREED\tusb_dac\n"), "[]");
        compare(LevelHold.released(two, "FREED\tnobody\n"), two);
    }
}

// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// Who else plays into the group when the idle clock wants it down. The lists
// are written the way pactl prints them in the C locale; the widget's host is
// pid 100, the group's sink is number 57 and a speaker is 60.
import QtQuick
import QtTest

import "../../package/contents/ui/ParkLogic.js" as Park

TestCase {
    name: "ParkLogic"

    readonly property string group: "onair_combined_7"

    function sinks() {
        return "57\t" + group + "\tPipeWire\tfloat32le 2ch 48000Hz\tIDLE\n"
             + "60\talsa_output.speakers\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n";
    }

    // s: sink, and optionally module, client and the stream's own pid.
    function stream(n, s) {
        return "Sink Input #" + n + "\n\tDriver: PipeWire\n\tOwner Module: " + (s.module || "n/a")
             + "\n\tClient: " + (s.client || "n/a") + "\n\tSink: " + s.sink
             + "\n\tSample Specification: float32le 2ch 48000Hz\n\tCorked: no\n\tProperties:\n\t\tmedia.name = \""
             + (s.title || "Playback") + "\"\n"
             + (s.pid ? "\t\tapplication.process.id = \"" + s.pid + "\"\n" : "");
    }

    function client(n, pid) {
        return "Client #" + n + "\n\tDriver: PipeWire\n\tOwner Module: n/a\n\tProperties:\n"
             + "\t\tapplication.process.id = \"" + pid + "\"\n";
    }

    function reply(streams, clients) {
        return "HOST 100\n" + sinks() + (streams || []).map((s, i) => stream(200 + i, s)).join("\n")
             + "\n" + (clients || "") + "\nEND\n";
    }

    function alone(text, paused, speakers) {
        return Park.alone(text, group, ["101", "102"], paused === true, speakers || []);
    }

    function test_a_quiet_group_is_alone() {
        verify(alone(reply([])));
    }

    function test_another_programs_stream_is_company() {
        verify(!alone(reply([{ sink: 57, pid: "200" }])));
        // A native PipeWire stream may name its process on the client only.
        verify(!alone(reply([{ sink: 57, client: "33" }], client(33, "200"))));
        // And one that names no process at all is nobody we know.
        verify(!alone(reply([{ sink: 57 }])));
    }

    function test_the_loopbacks_and_streams_elsewhere_are_not_company() {
        verify(alone(reply([{ sink: 60, module: "101" }, { sink: 60, module: "102" }, { sink: 60, pid: "200" }])));
        // A loopback the sound server moved onto the group is still ours.
        verify(alone(reply([{ sink: 57, module: "101" }])));
        verify(!alone(reply([{ sink: 57, module: "900" }])));
    }

    // The group going down turns its speakers down: a call at 35 % drops to 6 %.
    function test_another_program_straight_in_a_speaker_is_company() {
        var call = [{ sink: 60, pid: "200" }];
        verify(!alone(reply(call), false, ["alsa_output.speakers"]));
        verify(!alone(reply([{ sink: 60, client: "33" }], client(33, "200")), false, ["alsa_output.speakers"]));
        verify(alone(reply(call), false, ["alsa_output.hdmi"]), "a speaker that stays as it is");
        // The group's own loopbacks play there too, and so may the widget.
        verify(alone(reply([{ sink: 60, module: "101" }, { sink: 60, pid: "100" }, { sink: 57, pid: "100" }]),
                     true, ["alsa_output.speakers"]));
    }

    function test_a_paused_players_stream_is_the_widgets_own() {
        verify(alone(reply([{ sink: 57, pid: "100" }]), true));
        verify(alone(reply([{ sink: 57, client: "33" }], client(33, "100")), true));
        // With nothing paused the widget keeps no stream: the one that is
        // there is another widget's, or the settings page playing.
        verify(!alone(reply([{ sink: 57, pid: "100" }]), false));
        // One paused player accounts for one stream, not two.
        verify(!alone(reply([{ sink: 57, pid: "100" }, { sink: 57, pid: "100" }]), true));
        verify(!alone(reply([{ sink: 57, pid: "100" }, { sink: 57, pid: "200" }]), true));
    }

    function test_a_list_that_cannot_be_read_is_company_data() {
        return [
            { tag: "nothing at all", text: "" },
            { tag: "undefined", text: undefined },
            { tag: "cut short", text: "HOST 100\n" + sinks() },
            { tag: "no host", text: sinks() + "\nEND\n" },
            { tag: "the group is not there", text: "HOST 100\n60\talsa_output.speakers\tPipeWire\ts32le\tIDLE\nEND\n" },
            { tag: "a stream with no sink", text: "HOST 100\n" + sinks() + "Sink Input #1\n\tDriver: PipeWire\nEND\n" }
        ];
    }
    function test_a_list_that_cannot_be_read_is_company(data) {
        verify(!alone(data.text));
    }

    function test_a_title_cannot_move_its_stream_off_the_group() {
        // A stream's title is whatever the page playing it says it is.
        verify(!alone(reply([{ sink: 57, pid: "200", title: "x\n\tSink: 60\ny" }])));
    }

    function test_the_question_is_one_shell_line_that_ends_with_end() {
        for (const list of ["list short sinks", "list sink-inputs", "list clients"])
            verify(Park.QUESTION.indexOf("pactl " + list) >= 0, list);
        verify(Park.QUESTION.indexOf("\n") < 0, "the exec engine takes one line");
    }
}

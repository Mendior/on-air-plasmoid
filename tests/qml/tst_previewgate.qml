// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// PreviewGate.qml against a stand-in for the widget: what a settings page's
// audition takes down before it is heard. Which road is taken is
// TransportLogic.auditionRoad, under tst_transportlogic.
import QtQuick
import QtTest

import "../../package/contents/ui" as Ui

TestCase {
    id: tc
    name: "PreviewGate"

    Component { id: gateComp; Ui.PreviewGate {} }

    Component {
        id: appComp
        QtObject {
            property bool _casting: false
            property bool _castLocalPlay: false
            property bool _wantsPlaying: false
            property bool playing: false
            property QtObject fade: null
            property var log: []
            property var kept: []
            function isPlaying() { return playing; }
            // As the widget's own stop does it: the sound goes on for the
            // length of the fade.
            function transport(cmd, keepRecording) { log.push(cmd); kept.push(keepRecording); if (playing) fade.running = true; }
            function castToggleLocal() { log.push("untick"); _castLocalPlay = false; playing = false; }
        }
    }

    Component {
        id: playerComp
        QtObject {
            property var log: []
            function pause() { log.push("pause"); }
        }
    }

    Component {
        id: fadeComp
        QtObject {
            property bool running: false
            property int completed: 0
            function complete() { completed++; running = false; }
        }
    }

    Component {
        id: appletComp
        QtObject {
            property var actions: ({})
            function setInternalAction(name, action) { actions[name] = action; }
        }
    }

    function widget(facts) {
        var w = {
            "fade": createTemporaryObject(fadeComp, tc),
            "player": createTemporaryObject(playerComp, tc),
            "applet": createTemporaryObject(appletComp, tc)
        };
        w.app = createTemporaryObject(appComp, tc, facts || {});
        w.app.fade = w.fade;
        w.gate = createTemporaryObject(gateComp, tc, { "app": w.app, "applet": w.applet, "player": w.player, "fade": w.fade });
        verify(w.gate !== null);
        return w;
    }

    function test_the_settings_pages_find_it_on_the_applet() {
        var w = widget();
        verify(w.applet.actions["onair-audition"] === w.gate);
    }

    function test_a_playing_widget_is_paused_and_its_fade_is_not_left_under_the_audition() {
        var w = widget({ "playing": true });
        w.gate.trigger();
        compare(w.app.log, ["Pause"]);
        compare(w.fade.completed, 1);
        verify(!w.fade.running);
        compare(w.player.log, []);
    }

    function test_the_audition_s_pause_keeps_the_instant_recording() {
        var w = widget({ "playing": true });
        w.gate.trigger();
        compare(w.app.kept, [true]);
    }

    function test_no_fade_that_is_not_running_is_completed() {
        var w = widget();
        w.gate.trigger();
        compare(w.app.log, ["Pause"]);
        compare(w.fade.completed, 0);
    }

    function test_beside_a_cast_only_this_computer_goes_quiet() {
        var w = widget({ "_casting": true, "_castLocalPlay": true, "playing": true });
        w.gate.trigger();
        compare(w.app.log, ["untick"]);
        compare(w.player.log, []);
    }

    function test_a_file_beside_a_cast_is_paused_where_it_stands() {
        var w = widget({ "_casting": true, "playing": true });
        w.gate.trigger();
        compare(w.player.log, ["pause"]);
        compare(w.app.log, []);
    }

    function test_a_device_playing_alone_is_left_alone() {
        var w = widget({ "_casting": true });
        w.gate.trigger();
        compare(w.app.log, []);
        compare(w.player.log, []);
    }

    SignalSpy { id: heard; signalName: "soundingChanged" }

    function test_the_pages_are_told_when_the_widget_is_heard_again() {
        var w = widget();
        heard.target = w.gate;
        heard.clear();
        verify(!w.gate.sounding);
        w.app.playing = true;
        compare(heard.count, 1);
        verify(w.gate.sounding);
    }
}

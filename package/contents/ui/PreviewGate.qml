/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The settings pages audition a station with a player of their own, and both
// players were heard at once. A page reaches the widget through this action
// on the applet: it is there with MPRIS switched off, belongs to this widget
// alone, and leaves nothing on disk that a later start could read.
import QtQuick
import org.kde.plasma.core as PlasmaCore

import "TransportLogic.js" as TransportLogic

PlasmaCore.Action {
    id: gate

    // main.qml, its player and its stop fade.
    required property var app
    property var applet: null
    property var player: null
    property var fade: null

    // The page stops its audition when the widget is heard again.
    readonly property bool sounding: app.isPlaying()

    onTriggered: {
        var road = TransportLogic.auditionRoad(app._casting, app._castLocalPlay, app.isPlaying(), app._wantsPlaying);
        if (road === "untick") app.castToggleLocal();
        else if (road === "local") player.pause();
        else if (road === "pause") {
            // The recorder has its own connection, and a show cut off by an
            // audition is lost.
            app.transport("Pause", true);
            // A stop fade may be two seconds long, and the audition would be
            // heard over it.
            if (fade.running) fade.complete();
        }
    }

    Component.onCompleted: if (applet) applet.setInternalAction("onair-audition", gate)
}

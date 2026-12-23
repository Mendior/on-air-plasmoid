/*
 * SPDX-FileCopyrightText: 2026 Egon Greenberg
 * SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQuick

Loader {
    id: control

    property bool preventSleep: false
    property bool playing: false
    property bool casting: false
    readonly property bool supported: sourceComponent !== null && sourceComponent.status === Component.Ready

    // Compiling the optional KDE type also lets Settings check for it without
    // requesting a power change. Each playing widget owns its own request.
    sourceComponent: Qt.createComponent(Qt.resolvedUrl("SleepInhibitor.qml"), Component.PreferSynchronous, control)
    active: supported && preventSleep && (playing || casting)
}

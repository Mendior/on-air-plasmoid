/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// The logo addresses that failed, one book for every list and face that draws
// a station. An address rests for ten minutes, until the network comes back or
// until the listener presses its station. Nothing ticks: the wait is judged
// the next time something asks for the address.
import QtQuick

import "FaviconLogic.js" as FaviconLogic

QtObject {
    // main.qml binds this to the network state.
    property bool online: true
    // address -> when it failed
    property var failures: ({})
    property var _heard: []

    onOnlineChanged: if (online) failures = ({})

    function usable(url) {
        return FaviconLogic.logoToAsk(failures, String(url || ""), Date.now());
    }
    // Heard from an Image's own status handler. Writing the book there would
    // change that Image's source under its feet, so it is written a turn later.
    function failed(url) {
        _heard.push(String(url));
        Qt.callLater(_write);
    }
    function forgive(url) {
        failures = FaviconLogic.logoForgiven(failures, String(url || ""));
    }
    function _write() {
        failures = FaviconLogic.logoFailures(failures, _heard.splice(0), Date.now());
    }
}

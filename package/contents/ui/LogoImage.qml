/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// A station's logo where a list or the Playing page draws it. Qt reads a
// network picture to its end, and an icon address that is really the station's
// stream has none: the download went on for as long as the picture stood.
// Clearing the source is what closes the connection, so a picture still
// loading after a minute says it has given up, and the owner rests the address
// in the logo book. It does not clear the source itself: that would break the
// binding the owner put there.
import QtQuick

Image {
    id: picture

    property int patienceMs: 60000
    signal gaveUp()

    asynchronous: true
    onSourceChanged: if (patience.running) patience.restart()

    Timer {
        id: patience
        interval: picture.patienceMs
        running: picture.status === Image.Loading
        onTriggered: picture.gaveUp()
    }
}

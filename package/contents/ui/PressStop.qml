/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// Laid behind the content of a message that lies over a list. A message lets
// a press through, and under it are the rows' own buttons: one meant for the
// line hid a station, another added one.
import QtQuick

MouseArea {
    anchors.fill: parent
    z: -1
    acceptedButtons: Qt.AllButtons
    hoverEnabled: true
}

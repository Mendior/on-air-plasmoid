/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
// What stands around a station's logo on the Playing page. Where the logo
// leaves room, a calm ground in the accent colour, so no empty box is left
// around it. Where the logo would be lost on what is behind it, a plate of its
// own.

import QtQuick
import org.kde.kirigami as Kirigami

import "ColorLogic.js" as ColorLogic

Item {
    id: frame

    // The Image that draws the logo, centred in this item.
    required property Image picture
    required property color accent
    // Set where the logo leaves room around itself.
    property bool ground: false

    // Without a ground the page's own frame shows through, a faint wash of
    // the text colour.
    readonly property color surface: ColorLogic.washed(Kirigami.Theme.backgroundColor,
        ground ? accent : Kirigami.Theme.textColor, ground ? 0.18 : 0.06)
    readonly property alias plate: ink.plate

    Rectangle {
        anchors.fill: parent
        visible: frame.ground
        color: frame.surface
        radius: Kirigami.Units.smallSpacing * 2
    }
    LogoInk {
        id: ink
        picture: frame.picture
        surface: frame.surface
        neutralOnly: false
    }
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(frame.width, frame.picture.width + Kirigami.Units.largeSpacing * 2)
        height: Math.min(frame.height, frame.picture.height + Kirigami.Units.largeSpacing * 2)
        radius: Kirigami.Units.smallSpacing
        visible: ink.plate !== ""
        color: ink.plate || "transparent"
    }
}

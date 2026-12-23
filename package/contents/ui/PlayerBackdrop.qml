// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtQuick.Effects
import org.kde.kirigami as Kirigami

Item {
    id: backdrop
    required property bool plain
    required property bool motionAllowed
    required property bool streamActive
    required property bool playingPage
    required property color accent
    required property color accentTeal
    required property string artwork
    // What the cover found out about a picture whose address does not say.
    property bool largeDrawing: false

    function cssRgba(c, a) {
        return "rgba(" + Math.round(c.r * 255) + "," + Math.round(c.g * 255)
               + "," + Math.round(c.b * 255) + "," + a + ")"
    }

    Item {
        id: aurora
        anchors.fill: parent
        clip: true
        // Plain colours mean plain: the drifting light is the most
        // decorative thing on the page, and a listener who asked the
        // widget to stop having a colour of its own did not ask for grey
        // blobs instead. Off costs nothing and saves the canvas repaints.
        visible: !backdrop.plain
        readonly property bool drifting: visible && backdrop.motionAllowed
                                         && Kirigami.Units.longDuration > 0
        opacity: backdrop.streamActive ? 0.7 : 0.42
        Behavior on opacity { NumberAnimation { duration: 1200; easing.type: Easing.InOutQuad } }

        Canvas {
            id: blobA
            readonly property color tint: backdrop.accent
            onTintChanged: requestPaint()
            width: Kirigami.Units.gridUnit * 16
            height: width
            x: -width * 0.3
            y: -height * 0.25
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                var g = ctx.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, width / 2)
                g.addColorStop(0, backdrop.cssRgba(tint, 0.30))
                g.addColorStop(0.55, backdrop.cssRgba(tint, 0.10))
                g.addColorStop(1, backdrop.cssRgba(tint, 0))
                ctx.fillStyle = g
                ctx.fillRect(0, 0, width, height)
            }

            SequentialAnimation on x {
                loops: Animation.Infinite
                running: aurora.drifting
                NumberAnimation { to: backdrop.width * 0.35; duration: 26000; easing.type: Easing.InOutSine }
                NumberAnimation { to: -blobA.width * 0.3; duration: 26000; easing.type: Easing.InOutSine }
            }
            SequentialAnimation on y {
                loops: Animation.Infinite
                running: aurora.drifting
                NumberAnimation { to: backdrop.height * 0.2; duration: 19000; easing.type: Easing.InOutSine }
                NumberAnimation { to: -blobA.height * 0.25; duration: 19000; easing.type: Easing.InOutSine }
            }
        }

        Canvas {
            id: blobB
            readonly property color tint: backdrop.accentTeal
            onTintChanged: requestPaint()
            width: Kirigami.Units.gridUnit * 13
            height: width
            x: backdrop.width - width * 0.4
            y: backdrop.height - height * 0.35
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                var g = ctx.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, width / 2)
                g.addColorStop(0, backdrop.cssRgba(tint, 0.26))
                g.addColorStop(0.55, backdrop.cssRgba(tint, 0.09))
                g.addColorStop(1, backdrop.cssRgba(tint, 0))
                ctx.fillStyle = g
                ctx.fillRect(0, 0, width, height)
            }

            SequentialAnimation on x {
                loops: Animation.Infinite
                running: aurora.drifting
                NumberAnimation { to: backdrop.width * 0.1; duration: 31000; easing.type: Easing.InOutSine }
                NumberAnimation { to: backdrop.width - blobB.width * 0.4; duration: 31000; easing.type: Easing.InOutSine }
            }
            SequentialAnimation on y {
                loops: Animation.Infinite
                running: aurora.drifting
                NumberAnimation { to: backdrop.height * 0.35; duration: 23000; easing.type: Easing.InOutSine }
                NumberAnimation { to: backdrop.height - blobB.height * 0.35; duration: 23000; easing.type: Easing.InOutSine }
            }
        }
    }

    // The blur samples a margin around its source, so the picture is cut to
    // the window one level further in.
    Item {
        id: backdropPicture
        anchors.fill: parent
        visible: false
        // The cover's own component, so Qt is asked for the picture the same
        // way and both hold one decoded copy. Asked for at another size it was
        // fetched twice. Its source size still bounds the read: the address can
        // be a favicon from a catalog anyone may write to. Nothing is fetched
        // while the blur is off, and a page swipe fades what is already read.
        CoverImage {
            id: backdropImage
            anchors.fill: parent
            source: backdrop.artwork
            prepared: true
            preparedDrawing: backdrop.largeDrawing
        }
    }

    // Dark text needs a pale surface. Darkened under a light theme, a cover
    // took the Playing page's small text down to 1.3:1.
    readonly property bool lightTheme: Kirigami.Theme.backgroundColor.hslLightness >= 0.5

    MultiEffect {
        // The picture, not the page: a child hears of the page's new size before
        // the children above it do, and the blur kept the picture's old shape.
        anchors.fill: backdropPicture
        source: backdropPicture
        blurEnabled: true
        blur: 1.0
        blurMax: 64
        brightness: backdrop.lightTheme ? 0.75 : -0.25
        saturation: 0.2
        opacity: backdropImage.status === Image.Ready
                 && backdrop.artwork !== "" && backdrop.playingPage ? 0.55 : 0.0

        Behavior on opacity {
            NumberAnimation { duration: Kirigami.Units.veryLongDuration; easing.type: Easing.InOutQuad }
        }
    }
}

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

    Image {
        id: backdropImage
        anchors.fill: parent
        // With the blur setting off the texture is pure waste — don't
        // even fetch it. (Not gated on the view: page swipes must fade
        // the ready image, not reload it.)
        source: backdrop.artwork
        fillMode: Image.PreserveAspectCrop
        // The source can be a catalog-controlled station favicon, and the
        // catalog is publicly writable — a pixel-flood image (30000×30000)
        // would otherwise decode full-res into plasmashell and exhaust
        // memory. It only feeds a blurred backdrop; 512² is plenty.
        sourceSize.width: 512
        sourceSize.height: 512
        asynchronous: true
        visible: false
    }

    MultiEffect {
        anchors.fill: parent
        source: backdropImage
        blurEnabled: true
        blur: 1.0
        blurMax: 64
        brightness: -0.25
        saturation: 0.2
        opacity: backdropImage.status === Image.Ready
                 && backdrop.artwork !== "" && backdrop.playingPage ? 0.55 : 0.0

        Behavior on opacity {
            NumberAnimation { duration: Kirigami.Units.veryLongDuration; easing.type: Easing.InOutQuad }
        }
    }
}

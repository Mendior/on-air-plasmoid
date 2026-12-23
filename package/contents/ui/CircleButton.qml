/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ViewLogic.js" as ViewLogic

Item {
    id: circleRoot

    property string iconName: ""
    property color baseColor: "transparent"
    property color hoverColor: Qt.alpha(Kirigami.Theme.textColor, 0.12)
    property color iconColor: Kirigami.Theme.textColor
    property real iconScale: 0.5
    property bool primary: false
    property bool enabledState: true
    property bool checked: false
    // Whether this button is a toggle (checkbox) rather than a momentary button.
    // This is a *capability*, set by the caller — it must not change with state,
    // otherwise a screen reader would hear the role flip between Button/CheckBox.
    property bool checkable: false
    property color checkedColor: root.accent
    property color checkedIconColor: root.accentTextOn
    property string tooltipText: ""
    // A filled button paints its icon in checkedIconColor. A full-colour glyph
    // that should keep its own colours says so.
    property bool keepIconColors: false
    // 2026: soft pulsing ring (e.g. the play button while playback is active)
    property bool glowPulse: false
    // Read-only hover state for callers (e.g. the station row resurfaces
    // its position number while a reorder arrow is hovered).
    readonly property bool hovered: pressArea.containsMouse
    // The pointer is on the button, pressable or not. A row that has a tip of
    // its own holds it back while one of its buttons is pointed at.
    readonly property bool pointed: tipHover.hovered

    // When the press behind a mouse click went down, in ms. A click from a
    // key or an assistive tool has no press and leaves it 0.
    property double clickPressedAt: 0
    signal clicked()
    onClicked: rippleAnim.restart()

    // Accessibility: expose this custom control to screen readers (Orca) and
    // make it keyboard-reachable/activatable — it is not a native Button.
    // Role/checkable reflect the fixed capability; only checked reflects state.
    Accessible.role: circleRoot.checkable ? Accessible.CheckBox : Accessible.Button
    Accessible.name: tooltipText
    Accessible.description: tooltipText
    Accessible.checkable: circleRoot.checkable
    // Only expose checked for real toggles — some momentary buttons reuse the
    // checked *visual* (e.g. armed delete confirmation) without checkbox semantics.
    Accessible.checked: circleRoot.checkable && circleRoot.checked
    Accessible.onPressAction: if (enabledState) circleRoot.clicked()
    // CheckBox role's default AT action is Toggle; without this handler Qt would
    // flip the checked property directly (breaking the binding) instead of clicking.
    Accessible.onToggleAction: if (enabledState) circleRoot.clicked()
    activeFocusOnTab: enabledState
    // A key held down is one press here: its repeats answered a trash can's question
    Keys.onPressed: (event) => { if (enabledState) ViewLogic.pressRow(event, circleRoot) }

    opacity: enabledState ? 1.0 : 0.4
    scale: pressArea.pressed && enabledState ? 0.92 : (pressArea.containsMouse && enabledState ? 1.04 : 1.0)

    Behavior on opacity { NumberAnimation { duration: Kirigami.Units.shortDuration } }
    Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutBack; easing.overshoot: 1.4 } }

    implicitWidth: Kirigami.Units.gridUnit * 2.2
    implicitHeight: implicitWidth

    // Visible keyboard-focus ring (accent), so Tab navigation is discoverable.
    Rectangle {
        anchors.fill: parent
        anchors.margins: -2
        radius: width / 2
        color: "transparent"
        border.width: 2
        border.color: root.accent
        visible: circleRoot.activeFocus
    }

    // Pulsing "breathing" ring — driven by glowPulse
    Rectangle {
        id: pulseRing
        anchors.centerIn: parent
        width: parent.width
        height: width
        radius: width / 2
        color: "transparent"
        border.width: 2
        border.color: Qt.alpha(circleRoot.checkedColor, 0.75)
        visible: circleRoot.glowPulse
        opacity: 0

        ParallelAnimation {
            // longDuration is 0 when animations are disabled system-wide
            running: circleRoot.glowPulse && Kirigami.Units.longDuration > 0
            loops: Animation.Infinite
            NumberAnimation { target: pulseRing; property: "scale"; from: 1.0; to: 1.38; duration: 1900; easing.type: Easing.OutQuad }
            NumberAnimation { target: pulseRing; property: "opacity"; from: 0.6; to: 0; duration: 1900; easing.type: Easing.OutQuad }
            // Speed flipped to Instant mid-cycle: land on the rest frame, not a ghost ring
            onStopped: { pulseRing.scale = 1.0; pulseRing.opacity = 0 }
        }
    }

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: width / 2
        color: {
            if (circleRoot.primary) return circleRoot.checkedColor
            if (circleRoot.checked) return circleRoot.checkedColor
            if (pressArea.containsMouse) return circleRoot.hoverColor
            return circleRoot.baseColor
        }

        Behavior on color {
            ColorAnimation { duration: Kirigami.Units.shortDuration }
        }
    }

    Rectangle {
        anchors.fill: bg
        radius: bg.radius
        color: pressArea.containsMouse && (circleRoot.primary || circleRoot.checked)
               ? Qt.alpha("white", 0.12)
               : "transparent"
        Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
    }

    // Ripple effect on click
    Rectangle {
        id: ripple
        anchors.centerIn: parent
        width: 0
        height: width
        radius: width / 2
        color: circleRoot.primary || circleRoot.checked
               ? Qt.alpha("white", 0.35)
               : Qt.alpha(Kirigami.Theme.highlightColor, 0.3)
        opacity: 0
    }

    ParallelAnimation {
        id: rippleAnim
        NumberAnimation { target: ripple; property: "width"; from: circleRoot.width * 0.35; to: circleRoot.width * 1.05; duration: 340; easing.type: Easing.OutQuad }
        NumberAnimation { target: ripple; property: "opacity"; from: 0.85; to: 0; duration: 340; easing.type: Easing.OutQuad }
    }

    Kirigami.Icon {
        anchors.centerIn: parent
        width: parent.width * circleRoot.iconScale
        height: width
        source: circleRoot.iconName
        // A theme icon with a colour of its own (Breeze edit-delete and
        // media-record are red) ignores `color` and disappeared into the red
        // circle until it was drawn as a mask.
        isMask: (circleRoot.primary || circleRoot.checked) && !circleRoot.keepIconColors
        color: {
            if (circleRoot.primary) return circleRoot.checkedIconColor
            if (circleRoot.checked) return circleRoot.checkedIconColor
            return circleRoot.iconColor
        }
        smooth: true
    }

    MouseArea {
        id: pressArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: enabledState ? Qt.PointingHandCursor : Qt.ArrowCursor
        enabled: circleRoot.enabledState
        property double downAt: 0
        onPressed: downAt = Date.now()
        onClicked: {
            circleRoot.clickPressedAt = downAt
            circleRoot.clicked()
        }
    }

    // The tip is drawn inside the button's own window. A tip that is a window
    // of its own (PlasmaCore.ToolTipArea) is placed by the button's position
    // inside its window, read as a place on the screen: right in a popup
    // Plasma positions itself, and in the player's own window the Stop button
    // at (800, 686) got its tip at (162, 473). Its own hover, not the press
    // area's: a button that is switched off still says what it is.
    HoverHandler { id: tipHover }
    PlasmaComponents3.ToolTip {
        text: circleRoot.tooltipText
        visible: tipHover.hovered && text.length > 0
    }
}

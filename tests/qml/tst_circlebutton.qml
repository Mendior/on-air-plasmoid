// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later

import QtQuick
import QtTest
import "../../package/contents/ui"

Item {
    id: root
    width: 200
    height: 60
    property color accent: "#E0463C"
    property color accentTextOn: "white"

    Row {
        CircleButton { id: resting; iconName: "media-record" }
        CircleButton { id: filled; iconName: "edit-delete"; checked: true; checkedIconColor: "white" }
        CircleButton { id: main; iconName: "media-playback-start"; primary: true }
        CircleButton { id: kept; iconName: "video-display"; checked: true; keepIconColors: true }
    }

    function glyph(button) {
        for (const child of button.children)
            if (child.isMask !== undefined)
                return child
        return null
    }

    TestCase {
        name: "CircleButton"
        when: windowShown

        // A theme icon with a colour of its own (Breeze draws edit-delete and
        // media-record in red) ignores `color` unless it is used as a mask, and
        // vanished into the red circle.
        function test_the_icon_on_a_filled_button_is_painted() {
            verify(root.glyph(filled).isMask, "a checked button shows the theme's own colours")
            verify(Qt.colorEqual(root.glyph(filled).color, "white"))
            verify(root.glyph(main).isMask, "the main button shows the theme's own colours")
        }

        function test_an_icon_on_an_empty_button_keeps_its_own_colours() {
            verify(!root.glyph(resting).isMask)
        }

        function test_a_full_colour_glyph_can_be_kept() {
            verify(!root.glyph(kept).isMask)
        }

        function test_the_mask_follows_the_state() {
            filled.checked = false
            verify(!root.glyph(filled).isMask)
            filled.checked = true
            verify(root.glyph(filled).isMask)
        }
    }
}

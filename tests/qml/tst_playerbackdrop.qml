// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The blurred cover behind the Playing page fills the page at any size.
// Qt tells the last child of a resized item first, so a blur that followed the
// page worked out its share of the picture from the size the picture had
// before. A window that left full screen showed the cover as a strip along the
// top, and it stayed so until the next resize.
import QtQuick
import QtTest

import "../../package/contents/ui"

TestCase {
    id: tc
    name: "PlayerBackdrop"
    width: 1200
    height: 900
    visible: true
    when: windowShown

    readonly property string cover: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='60' height='60'><rect width='60' height='60' fill='teal'/></svg>"

    Component {
        id: page

        PlayerBackdrop {
            plain: false
            motionAllowed: false
            streamActive: false
            playingPage: true
            accent: "#3BEE96"
            accentTeal: "teal"
            artwork: tc.cover
        }
    }

    function blurOf(backdrop) {
        for (var i = 0; i < backdrop.children.length; i++)
            if (backdrop.children[i].blurMax !== undefined)
                return backdrop.children[i];
        fail("the page has no blurred picture");
    }

    function test_the_picture_fills_the_page_after_a_jump_data() {
        return [
            { tag: "out of full screen", from: Qt.size(1100, 880), to: Qt.size(378, 420) },
            { tag: "popup to window", from: Qt.size(378, 420), to: Qt.size(637, 706) },
            { tag: "narrower only", from: Qt.size(900, 600), to: Qt.size(320, 600) },
            { tag: "lower only", from: Qt.size(400, 860), to: Qt.size(400, 200) },
            { tag: "a flat window made tall", from: Qt.size(1100, 200), to: Qt.size(320, 880) }
        ];
    }

    // One built at the size is what one resized to it has to look like.
    function test_the_picture_fills_the_page_after_a_jump(row) {
        var fresh = blurOf(createTemporaryObject(page, tc, { width: row.to.width, height: row.to.height }));
        var backdrop = createTemporaryObject(page, tc, { width: row.from.width, height: row.from.height });
        var blur = blurOf(backdrop);
        wait(0);
        backdrop.width = row.to.width;
        backdrop.height = row.to.height;
        wait(0);
        compare(blur.width, row.to.width);
        compare(blur.height, row.to.height);
        compare(blur.itemRect, fresh.itemRect);
    }
}

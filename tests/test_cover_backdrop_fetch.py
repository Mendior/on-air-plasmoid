# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The blur behind the page is drawn from the cover already read.

Every cover was fetched twice: at 600 pixels for the frame, then again at 512
with another fitting mode for the blur, which on a slow server arrived seconds
after the cover. Qt hands two Images one decoded copy only when the address,
the source size and the fitting mode are all the same, so a server on the
loopback counts what the real components ask of it.
"""

import shutil

import pytest
from test_cover_larger_fetch import RUNNER, UI, _fetches

HARNESS = """import QtQuick
import QtTest
import "%(ui)s"

Item {
    width: 300
    height: 500
    // The page's cover and the blur behind it, wired as FullRepresentation.qml wires them.
    CoverImage { id: cover; width: 200; height: 200; source: "%(url)s" }
    PlayerBackdrop {
        id: backdrop
        anchors.fill: parent
        plain: false
        motionAllowed: false
        streamActive: true
        playingPage: true
        accent: "#3BEE96"
        accentTeal: "#22AABB"
        artwork: cover.status === Image.Ready ? cover.displaySource.toString() : ""
        WIRING
    }
    TestCase {
        name: "CoverBackdropFetch"
        when: windowShown
        function blur() {
            for (let i = 0; i < backdrop.children.length; ++i)
                if (String(backdrop.children[i]).startsWith("QQuickMultiEffect")) return backdrop.children[i];
        }
        // Every picture the blur draws from.
        function pictures(item) {
            let found = String(item).startsWith("QQuickImage") && item.source.toString() ? [item] : [];
            for (let i = 0; i < item.children.length; ++i) found = found.concat(pictures(item.children[i]));
            return found;
        }
        function test_the_blur_is_drawn_from_the_cover_already_read() {
            tryCompare(cover, "status", Image.Ready, 10000);
            tryVerify(function() { return blur().opacity > 0.5; }, 10000, "the blur never appeared");
            const area = blur().source, drawn = pictures(area);
            for (const one of drawn)
                verify(one.implicitWidth <= 600 && one.implicitHeight <= 600,
                       "read at " + one.implicitWidth + " by " + one.implicitHeight);
            // The picture still covers the whole window and is cut about its middle.
            verify(drawn.some(function(one) {
                const at = one.mapToItem(area, (one.width - one.paintedWidth) / 2, (one.height - one.paintedHeight) / 2,
                                         one.paintedWidth, one.paintedHeight);
                return at.width >= area.width - 1 && at.height >= area.height - 1
                       && Math.abs(at.x + at.width / 2 - area.width / 2) < 1
                       && Math.abs(at.y + at.height / 2 - area.height / 2) < 1;
            }), "the blur no longer fills the window");
            wait(300);
        }
    }
}
"""

_OFFERED = "property bool largeDrawing" in (UI / "PlayerBackdrop.qml").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="qmltestrunner is not installed here; the gate on a Qt machine runs this")
@pytest.mark.parametrize(("path", "requests"), [
    ("/cover.png", 1),
    ("/wide.png", 1),  # not square: the blur must crop it as before
    ("/huge.png", 1),  # 2000 pixels a side, read inside the source size
    ("/small", 1),     # no extension: one read of the bytes serves both
    ("/large", 2),     # no extension and over 2 MB: the look at it, then the picture
    ("/logo.svg", 2),  # a drawing: a small copy for its shape, then the picture
    ("/large-svg", 3),
])
def test_the_blur_asks_for_nothing_the_cover_has(tmp_path, path, requests):
    harness = HARNESS.replace("WIRING", "largeDrawing: cover.largeDrawing" if _OFFERED else "")
    assert _fetches(tmp_path, False, path=path, harness=harness) == [path] * requests


def test_the_page_hands_the_blur_its_cover_as_it_was_read():
    face = " ".join((UI / "FullRepresentation.qml").read_text(encoding="utf-8").split())
    backdrop = face[face.index("PlayerBackdrop {"):]
    backdrop = backdrop[:backdrop.index("}")]
    assert "artImage.displaySource.toString()" in backdrop and "largeDrawing: artImage.largeDrawing" in backdrop

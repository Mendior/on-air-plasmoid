# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A new popup size leaves the open page open and in its place.

The pages sit in a SwipeView. Its list keeps the old offset when the width
changes, and after a swipe it reads the open page from that offset: restoring
a maximised window from 1200 to 312 px went from My Music to Stations.
"""

from pathlib import Path

import pytest
from qmlblocks import UI, run_qml

FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")

TESTS = """
import QtQuick
import QtTest
import org.kde.plasma.components as PlasmaComponents3
import "ui"

Item {
    id: root
    width: 378
    height: 576
    property int view: 0
    LayoutMirroring.enabled: MIRRORED
    LayoutMirroring.childrenInherit: true

PAGES
        Item { }
        Item { }
        Item { }
        Item { }
        Item { }
    }

    SignalSpy { id: turned; target: swipeView; signalName: "currentIndexChanged" }

    TestCase {
        name: "PageKeeper"
        when: windowShown

        readonly property var list: swipeView.contentItem
        function pageAt() { return swipeView.currentItem.mapToItem(swipeView, 0, 0).x }
        function resize(w, h) { root.width = w; root.height = h }

        // Checked with no turn of the event loop in between: a frame would fit in one.
        function inPlace(page, what) {
            compare(swipeView.width, root.width, what)
            compare(swipeView.height, root.height, what)
            compare(turned.count, 0, what + ": another page opened")
            compare(root.view, page, what)
            fuzzyCompare(pageAt(), 0, 0.5, what + ": the page hangs aside")
        }

        function settle(page) {
            tryVerify(() => !list.moving && Math.abs(pageAt()) < 0.5, 3000)
            compare(swipeView.currentIndex, page)
            // The system may have its animations off; the slide has to be there to be caught.
            list.highlightMoveDuration = 200
            turned.clear()
        }

        function click(from, page) {
            list.highlightMoveDuration = 0
            root.view = from
            waitForPolish(list)
            root.view = page
            settle(page)
        }

        function swipe(from, page) {
            const dir = (page > from ? -1 : 1) * (MIRRORED ? -1 : 1)
            const x = root.width * (0.5 - dir * 0.4)
            mousePress(root, x, 100)
            for (let i = 1; i <= 8; i++) mouseMove(root, x + dir * root.width * 0.7 * i / 8, 100, 5)
            mouseRelease(root, x + dir * root.width * 0.7, 100)
            settle(page)
        }

        function test_the_open_page_stays_data() {
            const rows = []
            for (const way of ["a click from the left", "a click from the right", "a swipe"])
                for (const page of [0, 1, 2])
                    for (const start of [[1200, 900], [312, 360]])
                        rows.push({ tag: way + " to page " + page + ", from " + start, way: way, page: page, start: start })
            return rows
        }
        function test_the_open_page_stays(row) {
            resize(row.start[0], row.start[1])
            if (row.way === "a swipe") {
                const from = row.page === 0 ? 1 : row.page - 1
                click(4, from)
                swipe(from, row.page)
            } else {
                click(row.way === "a click from the left" ? 0 : 4, row.page)
            }

            const other = row.start[0] === 1200 ? [312, 360] : [1200, 900]
            resize(other[0], other[1])
            inPlace(row.page, "one jump to " + other)
            wait(120)
            inPlace(row.page, "resting at " + other)
            resize(row.start[0], row.start[1])
            inPlace(row.page, "one jump back to " + row.start)
            // The same width again, only the height moves
            resize(row.start[0], 700)
            inPlace(row.page, "a new height alone")
            // Slowly, as a hand drags the edge
            for (let step = 1; step <= 12; step++) {
                resize(row.start[0] + (700 - row.start[0]) * step / 12, 700 - step * 10)
                inPlace(row.page, "dragging, " + root.width + " px wide")
                wait(8)
                inPlace(row.page, "a moment later, " + root.width + " px wide")
            }
        }

        function test_a_size_that_comes_during_the_slide() {
            for (const [from, to] of [[0, 1], [3, 2], [4, 0]]) {
                resize(1200, 900)
                click(from, from)
                root.view = to
                turned.clear()
                wait(60)
                resize(312, 360)
                inPlace(to, "from page " + from)
                wait(300)
                inPlace(to, "from page " + from + ", at rest")
            }
        }

        // As when the face moves between the popup and its own window
        function test_a_face_without_a_size_comes_back_on_its_page() {
            resize(1200, 900)
            click(4, 1)
            swipe(1, 2)
            resize(0, 0)
            resize(378, 576)
            inPlace(2, "open again")
        }

        function test_a_swipe_right_after_a_narrowing_turns_one_page() {
            for (const [from, to] of [[0, 1], [1, 0], [1, 2], [4, 3]]) {
                resize(1200, 900)
                click(from === 4 ? 0 : 4, from)
                wait(50)
                resize(312, 360)
                swipe(from, to)
            }
        }

        function test_a_click_still_slides() {
            resize(378, 576)
            click(0, 0)
            root.view = 1
            wait(40)
            verify(Math.abs(pageAt()) > 1, "the page jumped instead of sliding")
        }
    }
}
"""


def pages() -> str:
    """The container as the popup writes it, up to its first page."""
    lines = FACE.split("\n")
    at = next(i for i, line in enumerate(lines) if line.strip().startswith("id: swipeView"))
    first = next(i for i in range(at, len(lines)) if "PAGE 1" in lines[i])
    return "\n".join(lines[at - 1 : first])


@pytest.mark.parametrize(("mirrored", "scale"), [(False, "1"), (False, "1.75"), (True, "1")])
def test_a_new_size_leaves_the_open_page_in_place(tmp_path: Path, mirrored: bool, scale: str) -> None:
    run_qml(tmp_path, TESTS.replace("PAGES", pages()).replace("MIRRORED", str(mirrored).lower()),
            QT_SCALE_FACTOR=scale)

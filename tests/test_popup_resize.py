# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A width change leaves the current page where it is.

The pages sit in a SwipeView, and its list animates to the new position after
every width change: stretching the window by 122 px showed 122 px of the
neighbouring page until the animation caught up.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    function offset() { var s = swipe(); return s.currentItem.mapToItem(s, 0, 0).x }
    // As the next frame draws it.
    function inPlace(what) {
        waitForPolish(swipe().contentItem)
        verify(Math.abs(offset()) < 0.5, what + ": page " + swipe().currentIndex + " is " + offset() + " px off")
    }
    function show(view) {
        openPopup()
        root.view = view
        compare(swipe().currentIndex, view)
        tryVerify(() => Math.abs(offset()) < 0.5)
        wait(50)
    }

    function test_stretching_slowly_keeps_the_page_data() {
        return [0, 1, 2, 3, 4].map(view => ({ "tag": "page " + view, "view": view }))
    }
    function test_stretching_slowly_keeps_the_page(data) {
        stations(5)
        show(data.view)
        for (var w of [500, 340, 379, 600, 312]) {
            popup.width = w
            inPlace("as the width became " + w)
            wait(30)
            inPlace("30 ms after the width became " + w)
            wait(250)
            inPlace("after resting at " + w)
        }
    }

    function test_dragging_the_edge_keeps_the_page_data() {
        return [2, 4].map(view => ({ "tag": "page " + view, "view": view }))
    }
    function test_dragging_the_edge_keeps_the_page(data) {
        stations(5)
        show(data.view)
        for (var w = 312; w <= 700; w += 39) {
            popup.width = w
            inPlace("dragging wider at " + w)
        }
        for (w = 700; w >= 312; w -= 53) {
            popup.width = w
            inPlace("dragging narrower at " + w)
        }
        wait(250)
        inPlace("after the drag")
    }

    function test_a_hidden_tab_does_not_change_that() {
        stations(5)
        root.views = [true, true, false, true, true]
        show(3)
        for (var w of [600, 320, 450]) {
            popup.width = w
            inPlace("with My Music hidden at " + w)
            wait(250)
            inPlace("with My Music hidden, resting at " + w)
        }
        root.views = [true, true, true, true, true]
    }

    function test_a_tab_click_still_slides() {
        stations(5)
        openPopup()
        popup.width = 500
        wait(100)
        var tabs = need(face, v => v.tabDisplay !== undefined, "the tab bar")
        mouseClick(tabs.itemAt(2))
        compare(swipe().currentIndex, 2)
        wait(40)
        verify(Math.abs(offset()) > 1, "the page jumped instead of sliding")
        tryVerify(() => Math.abs(offset()) < 0.5)
    }

    function test_a_swipe_still_slides() {
        stations(5)
        root.view = 2
        openPopup()
        tryVerify(() => Math.abs(offset()) < 0.5)
        wait(50)
        var s = swipe()
        var from = s.width * 0.8
        mousePress(s, from, s.height / 2)
        for (var i = 1; i <= 12; i++) mouseMove(s, from - i * 15, s.height / 2, 20)
        mouseRelease(s, from - 180, s.height / 2)
        verify(Math.abs(offset()) > 1, "the page jumped instead of sliding")
        tryCompare(s, "currentIndex", 3)
        tryVerify(() => Math.abs(offset()) < 0.5)
    }
"""


def test_the_current_page_stays_put_while_the_width_changes(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)

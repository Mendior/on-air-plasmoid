/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */

import QtQuick

// Gives the pages their size and puts the open one back in place, both in one
// call. The pages sit in a list, and the list keeps its old offset when the
// width changes. After a tab click it slides back from there, so a window drag
// showed the page next door; after a swipe it reads the open page from that
// offset, and restoring a maximised window led from My Music to Stations. The
// rule that makes it read is off while the sizes change. With anchors the
// pages are sized after the last signal there is, too late to put them right.
// A tab click and a swipe still slide.
// Not an Item, or the SwipeView would take it for a page.
QtObject {
    id: keeper
    required property var pages
    Component.onCompleted: {
        // A swipe snaps by the highlight, which grows and shrinks at 400 px a
        // second: for that long after a narrowing it opened the wrong page.
        pages.contentItem.highlightResizeDuration = 0
        fit()
    }
    readonly property Connections room: Connections {
        target: keeper.pages.parent
        function onWidthChanged() { keeper.fit() }
        function onHeightChanged() { keeper.fit() }
    }
    function fit() {
        const list = pages.contentItem
        list.highlightRangeMode = ListView.NoHighlightRange
        pages.width = pages.parent.width
        pages.height = pages.parent.height
        list.forceLayout()
        list.positionViewAtIndex(list.currentIndex, ListView.Beginning)
        list.highlightRangeMode = ListView.StrictlyEnforceRange
    }
}

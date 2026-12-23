# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Arrows and Enter work as soon as the popup opens on the stations.

The keyboard opens on the header, where Space, M and typing already work, but
Down, Up and Enter did nothing until a click or a letter. The first arrow now
starts on the playing station, or on the first row, and no frame shows on the
list before a key is pressed.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    Keys.onEscapePressed: note("escape")    // what the face leaves to the popup

    // The popup as Plasma opens it: the seat is given the keyboard.
    function opened(playingRow, count) {
        stations(count === undefined ? 30 : count)
        if (playingRow >= 0) { tc.lastPlay = playingRow; tc.playing = true }
        openPopup()
        // Rows built ahead crash the runner inside KSvg when the list empties
        stationView().cacheBuffer = 0
        popup.forceActiveFocus()
        tryVerify(() => stationView().count === (count === undefined ? 30 : count))
        waitForPolish(stationView())
    }
    // Closed and opened again, as the popup does: the keyboard leaves, the face
    // is hidden, and on the next opening the seat is given the keyboard.
    function reopen() {
        tc.forceActiveFocus()
        root.faceShown = false
        root.faceShown = true
        popup.forceActiveFocus()
    }
    // The row wearing the keyboard's frame, -1 for none.
    function framed() {
        var v = stationView()
        return v.currentItem && v.currentItem.isKeyboardCurrent ? v.currentIndex : -1
    }
    function inSight(index) {
        var v = stationView()
        var row = v.itemAtIndex(index)
        if (!row) return false
        var top = row.mapToItem(v, 0, 0).y
        return top >= -0.5 && top + row.height <= v.height + 0.5
    }
    function field() { return need(face, v => v.jumpToList !== undefined, "the search field") }

    function test_down_starts_on_the_playing_station_and_return_plays_the_choice() {
        opened(12)
        compare(framed(), -1, "a frame before any key")
        compare(stationView().contentY, stationView().originY, "opening scrolled the list")
        keyClick(Qt.Key_Down)
        compare(framed(), 12)
        tryVerify(() => inSight(12), 2000, "the playing row is off screen")
        keyClick(Qt.Key_Down)
        compare(framed(), 13)
        keyClick(Qt.Key_Return)
        compare(tc.asked, ["station:13"])
    }

    function test_with_nothing_playing_the_first_row_is_first() {
        opened(-1)
        keyClick(Qt.Key_Down)
        compare(framed(), 0)
        keyClick(Qt.Key_Enter)
        compare(tc.asked, ["station:0"])
    }

    function test_up_starts_on_the_same_row() {
        opened(5)
        keyClick(Qt.Key_Up)
        compare(framed(), 5)
        keyClick(Qt.Key_Up)
        compare(framed(), 4)
    }

    function test_the_keys_beside_the_arrows_are_as_before() {
        opened(3)
        keyClick(Qt.Key_Return)
        compare(tc.asked, [], "Return with nothing chosen")
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_Space)
        compare(tc.asked, ["transport:PlayPause"], "Space with a row chosen")
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_Space)
        compare(tc.asked, ["transport:PlayPause", "transport:PlayPause"], "Space after moving on")
        keyClick(Qt.Key_J)
        compare(field().text, "j")
        verify(field().activeFocus)
    }

    function test_escape_still_reaches_the_popup() {
        opened(-1)
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_Escape)
        compare(tc.asked, ["escape"])
    }

    function test_no_frame_on_the_next_opening() {
        opened(-1)
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_Down)
        compare(framed(), 1)
        reopen()
        compare(framed(), -1, "the frame stayed over the reopening")
        keyClick(Qt.Key_Down)
        compare(framed(), 0, "the choice starts over")
    }

    function test_a_search_keeps_the_keyboard_over_reopening() {
        opened(-1)
        keyClick(Qt.Key_S)
        verify(field().activeFocus)
        reopen()
        verify(field().activeFocus, "the search field lost the keyboard")
    }

    // Elsewhere Space still presses the row: one reached with Tab, and the
    // first result a search's Down lands on.
    function test_space_presses_a_row_reached_with_tab() {
        opened(-1)
        keyClick(Qt.Key_Down)
        stationView().itemAtIndex(2).forceActiveFocus(Qt.TabFocusReason)
        keyClick(Qt.Key_Space)
        compare(tc.asked, ["station:2"])
    }

    function test_space_presses_the_first_result_of_a_search() {
        opened(-1)
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_S)
        tryVerify(() => stationView().count === 30)
        keyClick(Qt.Key_Down)
        keyClick(Qt.Key_Space)
        compare(tc.asked, ["station:0"])
    }

    // A row button reached with Tab keeps the focus inside the list, and
    // Return pressed it instead of playing the chosen row.
    function test_a_button_tabbed_to_before_does_not_take_the_keys_data() {
        return [{ "tag": "on the chosen row", "row": 0 }, { "tag": "on another row", "row": 2 }]
    }
    function test_a_button_tabbed_to_before_does_not_take_the_keys(data) {
        opened(-1)
        var star = need(stationView().itemAtIndex(data.row),
                        v => String(v.tooltipText || "") === "Add to favorites", "a star")
        star.forceActiveFocus()
        face.header.forceActiveFocus()    // a click up in the header
        keyClick(Qt.Key_Down)
        compare(framed(), 0)
        verify(stationView().activeFocus)
        keyClick(Qt.Key_Return)
        compare(tc.asked, ["station:0"])
        compare(root.favoriteNames, [])
    }

    function test_other_pages_keep_their_arrows() {
        opened(-1)
        root.view = 1
        tryVerify(() => swipe().currentItem.mapToItem(swipe(), 0, 0).x === 0)
        keyClick(Qt.Key_Down)
        verify(!stationView().activeFocus)
        keyClick(Qt.Key_Return)
        compare(tc.asked, [])
    }

    function test_web_results_alone_take_the_first_arrow() {
        opened(-1, 0)
        var web = stationView().webRows.model
        web.append({ "name": "Web One", "url": "http://127.0.0.1/1", "rawUrl": "", "favicon": "",
                     "rbUuid": "1", "codec": "", "bitrate": 0, "country": "", "cc": "", "tags": "",
                     "clicks": 0, "votes": 0 })
        tryVerify(() => stationView().webRows.count === 1)
        keyClick(Qt.Key_Down)
        verify(stationView().webRows.itemAt(0).activeFocus, "the web row has no keyboard")
    }
"""


def test_the_arrows_work_from_the_moment_the_popup_opens(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)

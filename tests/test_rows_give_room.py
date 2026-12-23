# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A row's text takes the room of the buttons it is not showing.

Every row kept room on its right for buttons that only appear under the
pointer: an episode's title showed about 18 letters, 4 to 6 in a narrow
window, its date cut in half, and a station's name 4 to 7 letters. Hidden
buttons now take no room, and the buttons shown all the time keep their place.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    readonly property string longName: "A station with a very long name that no row can hold in one line"
    readonly property string longTitle: "An episode with a very long title that no row can hold in one line"

    TextMetrics { id: cut; elide: Text.ElideRight }
    function pointerAway() { mouseMove(popup, 2, 2) }
    function hover(row) {
        mouseMove(row, row.width / 4, row.height / 2)    // over the text, clear of the buttons
        tryVerify(() => row.hovered, 2000, "no hover on the row")
        wait(250)     // the buttons fade in
    }
    function label(row, text) { return need(row, v => v.text === text && v.elide !== undefined, text) }
    function button(row, tip) {
        return find(row, v => v.tooltipText !== undefined && String(v.tooltipText).indexOf(tip) === 0
                              && v.iconName !== undefined)
    }
    function shown(row, tip) { var b = button(row, tip); return !!b && b.visible && b.opacity > 0 }
    // Where the layout put it, whatever a hover scales
    function xIn(row, item) { return Math.round(item.parent.mapToItem(row, item.x, 0).x) }
    function rightEdge(row, item) { return item.mapToItem(row, item.width, 0).x }

    // Station rows: a plain one, a favourite and the playing one.
    function stationRows(width) {
        stations(3)
        reload([longName, longName + " two", longName + " three"])
        root.favoriteNames = [longName + " two"]
        tc.lastPlay = 2
        tc.playing = true
        playMusic.mediaStatus = 5
        openPopup(width)
        stationView().cacheBuffer = 0
        tryVerify(() => stationView().itemAtIndex(2) !== null)
        pointerAway()
        wait(250)
        return [0, 1, 2].map(i => stationView().itemAtIndex(i))
    }

    function test_a_station_name_takes_the_room_of_hidden_buttons_data() {
        return [{ "tag": "narrow", "width": 288 }, { "tag": "default", "width": 378 }]
    }
    function test_a_station_name_takes_the_room_of_hidden_buttons(data) {
        var rows = stationRows(data.width)
        var plain = rows[0], name = label(plain, longName)
        var height = plain.height, atRest = name.width
        verify(!shown(plain, "Remove station"), "the trash is shown with no pointer")
        verify(!shown(plain, "Add to favorites"), "the star is shown with no pointer")
        // Only the faint drag handle stands to the right of the name
        verify(rightEdge(plain, name) > plain.width - Kirigami.Units.gridUnit * 2.5,
               "the name stops at " + rightEdge(plain, name) + " of " + plain.width)
        hover(plain)
        verify(shown(plain, "Remove station"), "no trash under the pointer")
        verify(shown(plain, "Add to favorites"), "no star under the pointer")
        // A long name passes whole under the pointer, so its window shrinks
        verify(name.parent.width < atRest, "the name did not give the buttons room")
        compare(plain.height, height, "the row changed height")
    }

    function test_the_buttons_shown_all_the_time_keep_their_place() {
        var rows = stationRows(288)
        var favourite = rows[1], playing = rows[2]
        verify(shown(favourite, "Remove from favorites"), "the favourite's star is gone")
        verify(shown(playing, "Find and download") || shown(playing, "Waiting for track info"),
               "the playing row's download button is gone")
        var star = xIn(favourite, button(favourite, "Remove from favorites"))
        var grab = xIn(playing, button(playing, "Waiting for track info"))
        var handle = need(favourite, v => v.source === "handle-sort", "the handle").parent
        var handleAt = xIn(favourite, handle)
        hover(favourite)
        compare(xIn(favourite, button(favourite, "Remove from favorites")), star, "the star moved")
        compare(xIn(favourite, handle), handleAt, "the drag handle moved")
        hover(playing)
        compare(xIn(playing, button(playing, "Waiting for track info")), grab, "the download button moved")
    }

    function test_a_tap_where_a_button_hides_plays_the_station() {
        var rows = stationRows(288)
        var plain = rows[0]
        hover(plain)
        var trash = button(plain, "Remove station")
        var at = trash.mapToItem(plain, trash.width / 2, trash.height / 2)
        pointerAway()
        wait(250)
        // A tap brings no pointer over the row, so the trash stays away
        var touch = touchEvent(plain)
        touch.press(0, plain, at.x, at.y)
        touch.commit()
        touch.release(0, plain, at.x, at.y)
        touch.commit()
        tryVerify(() => tc.asked.length > 0, 2000, "nothing happened")
        compare(tc.asked, ["station:0"])
        compare(stationsModel.count, 3)
    }

    // Tab from a row leaves the list for the search field, as before; between
    // a row's buttons it stays, and they stay shown.
    function test_the_keyboard_row_shows_its_buttons() {
        var rows = stationRows(288)
        popup.forceActiveFocus()
        keyClick(Qt.Key_Down)      // onto the playing row
        keyClick(Qt.Key_Up)
        keyClick(Qt.Key_Up)
        var row = stationView().itemAtIndex(0)
        tryVerify(() => shown(row, "Remove station") && shown(row, "Add to favorites"), 2000, "no buttons")
        wait(250)
        button(row, "Add to favorites").forceActiveFocus(Qt.TabFocusReason)
        keyClick(Qt.Key_Backtab, Qt.ShiftModifier)
        verify(button(row, "Remove station").activeFocus, "Shift+Tab did not go back to the trash")
        wait(250)
        verify(shown(row, "Remove station") && shown(row, "Add to favorites"), "the buttons left the keyboard")
        keyClick(Qt.Key_Tab)
        verify(button(row, "Add to favorites").activeFocus, "Tab did not reach the star")
    }

    function test_a_button_holding_the_keyboard_keeps_its_row_open() {
        var rows = stationRows(288)
        var other = rows[1]
        button(other, "Remove from favorites").forceActiveFocus(Qt.TabFocusReason)
        tryVerify(() => shown(other, "Remove station"), 2000, "no trash beside the focused star")
        wait(250)
        keyClick(Qt.Key_Backtab, Qt.ShiftModifier)
        verify(button(other, "Remove station").activeFocus, "Shift+Tab skipped the trash")
    }

    // Episode rows on the podcast page.
    function episodeRows(width) {
        tc.queuedKey = ""
        root.views = [true, true, true, true, true]
        podcastEpisodesModel.clear()
        var day = Date.UTC(2026, 10, 24, 12)
        for (var i = 0; i < 3; i++)
            podcastEpisodesModel.append({ "title": longTitle + " " + i, "url": "http://127.0.0.1/" + i + ".mp3",
                                          "guid": "g" + i, "pubMs": day, "durationSec": 3723,
                                          "sizeBytes": 61000000, "notes": "Notes", "image": "" })
        openPopup(width)
        root.view = 3
        root.podcastEpisodesFor = "http://127.0.0.1/feed"
        tryVerify(() => swipe().currentItem.mapToItem(swipe(), 0, 0).x === 0)
        var list = need(face, v => v.count === 3 && v.itemAtIndex !== undefined
                                   && v.itemAtIndex(0) && v.itemAtIndex(0).epKey !== undefined, "the episodes")
        pointerAway()
        wait(250)
        return [0, 1, 2].map(i => list.itemAtIndex(i))
    }

    function test_an_episode_title_takes_the_room_of_hidden_buttons_data() {
        return [{ "tag": "narrow", "width": 288 }, { "tag": "default", "width": 378 }]
    }
    function test_an_episode_title_takes_the_room_of_hidden_buttons(data) {
        var row = episodeRows(data.width)[0]
        var title = label(row, longTitle + " 0"), meta = label(row, row.metaLine)
        var height = row.height, atRest = title.width
        var action = button(row, "Download episode")
        for (var tip of ["Play next", "Mark as played", "Show episode notes"])
            verify(!shown(row, tip), tip + " is shown with no pointer")
        verify(action.visible, "the download button is gone")
        verify(rightEdge(row, title) > row.width - Kirigami.Units.gridUnit * 3,
               "the title stops at " + rightEdge(row, title) + " of " + row.width)
        // In the narrowest window the size may still be cut, never the date
        var dated = meta.text.split(" · ").slice(0, 2).join(" · ")
        cut.font = meta.font
        cut.text = meta.text
        cut.elideWidth = meta.width
        verify(cut.elidedText.indexOf(dated) === 0, "the date is cut: " + cut.elidedText)
        if (data.width > 288) verify(!meta.truncated, "the details are cut: " + cut.elidedText)
        var at = xIn(row, action)
        hover(row)
        for (var seen of ["Play next", "Mark as played", "Show episode notes"])
            verify(shown(row, seen), seen + " is not there under the pointer")
        verify(title.width < atRest && title.truncated, "the title did not give the buttons room")
        compare(xIn(row, action), at, "the download button moved")
        compare(row.height, height, "the row changed height")
    }

    function test_a_queued_and_an_opened_episode_keep_their_buttons_in_place() {
        tc.queuedKey = "set below"
        var rows = episodeRows(288)
        tc.queuedKey = rows[1].epKey
        root._podUpNextRev++
        var queued = rows[1]
        tryVerify(() => shown(queued, "Remove from Up next"), 2000, "the queue mark is gone")
        wait(250)
        var at = xIn(queued, button(queued, "Remove from Up next"))
        hover(queued)
        compare(xIn(queued, button(queued, "Remove from Up next")), at, "the queue button moved")
        var opened = rows[2]
        hover(opened)
        var notes = button(opened, "Show episode notes")
        mouseClick(notes)
        tryVerify(() => opened.expanded)
        var notesAt = xIn(opened, notes)
        pointerAway()
        wait(250)
        verify(shown(opened, "Hide episode notes"), "the open notes lost their button")
        compare(xIn(opened, notes), notesAt, "the notes button moved")
    }

    function test_an_episode_row_held_by_the_keyboard_shows_its_buttons() {
        var row = episodeRows(288)[0]
        row.forceActiveFocus(Qt.TabFocusReason)
        tryVerify(() => shown(row, "Mark as played") && shown(row, "Play next"), 2000, "no buttons")
        wait(250)
        button(row, "Mark as played").forceActiveFocus(Qt.TabFocusReason)
        keyClick(Qt.Key_Tab)
        wait(250)
        verify(button(row, "Show episode notes").activeFocus, "Tab did not stay in the row")
        verify(shown(row, "Mark as played") && shown(row, "Play next"), "the buttons left the keyboard")
        keyClick(Qt.Key_Backtab, Qt.ShiftModifier)
        verify(button(row, "Mark as played").activeFocus, "Shift+Tab did not go back")
    }
"""


def test_the_rows_give_their_text_the_room_of_hidden_buttons(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)

# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A change to the station list leaves the listener where they were.

The filtered list was emptied and filled again after every change, so it went
back to the top and another station's trash button came up under the pointer.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    function view() { return stationView() }
    function nameAt(i) { return view().model.get(i).name }
    function indexOf(name) {
        for (var i = 0; i < view().count; i++) if (nameAt(i) === name) return i
        return -1
    }
    // Where the row for this station is drawn, from the top of the list.
    function yOf(name) {
        view().forceLayout()
        var item = view().itemAtIndex(indexOf(name))
        return item ? item.mapToItem(view(), 0, 0).y : NaN
    }
    function onTop() {
        view().forceLayout()
        return nameAt(view().indexAt(1, view().contentY + view().spacing + 1))
    }
    function settle() { wait(150); waitForPolish(view()) }
    function change(names) { reload(names); settle() }
    function without(name) { return savedNames().filter(n => n !== name) }
    function number(i) { return "Station " + (10000 + i) }

    // Rows built ahead of the window are built a piece at a time, and removing
    // one half-built crashes KSvg (QObject::disconnect from QQmlIncubator).
    // Where the rows are drawn does not depend on it.
    function open(n, at) {
        stations(n)
        openPopup()
        view().cacheBuffer = 0
        tryCompare(view(), "count", n)
        if (at !== undefined) {
            view().positionViewAtIndex(at, ListView.Beginning)
            view().contentY += 7    // between two rows, as a wheel leaves it
            settle()
        }
    }
    function placesOf(from, to) {
        var out = {}
        for (var i = from; i <= to; i++) out[number(i)] = yOf(number(i))
        return out
    }

    function test_the_next_row_rises_into_a_deleted_rows_place() {
        open(200, 80)
        var was = placesOf(80, 86)
        change(without(number(82)))
        compare(yOf(number(80)), was[number(80)])
        compare(yOf(number(81)), was[number(81)])
        compare(yOf(number(83)), was[number(82)])
        compare(yOf(number(84)), was[number(83)])
    }

    function test_the_first_row_in_view_can_go_too() {
        open(200, 80)
        var was = placesOf(80, 84)
        change(without(number(80)))
        compare(yOf(number(81)), was[number(80)])
        compare(yOf(number(83)), was[number(82)])
    }

    function test_a_row_deleted_above_the_view_moves_nothing() {
        open(200, 80)
        var was = placesOf(80, 85)
        change(without(number(12)))
        for (var i = 80; i <= 85; i++) compare(yOf(number(i)), was[number(i)])
    }

    function test_the_end_of_the_list_shows_the_new_end() {
        open(60)
        view().positionViewAtEnd()
        settle()
        verify(view().atYEnd)
        var last = yOf(number(59))
        change(without(number(59)))
        verify(view().atYEnd, "the list did not stay at its end")
        compare(yOf(number(58)), last)
    }

    function test_an_unstarred_favourite_gives_its_place_to_the_next() {
        stations(120)
        var names = savedNames().slice(0, 100)
        root.favoriteNames = names
        root.favoritesOnly = true
        openPopup()
        view().cacheBuffer = 0
        tryCompare(view(), "count", 100)
        view().positionViewAtIndex(40, ListView.Beginning)
        settle()
        var was = placesOf(40, 45)
        root.favoriteNames = names.filter(n => n !== number(42))
        settle()
        compare(yOf(number(41)), was[number(41)])
        compare(yOf(number(43)), was[number(42)])
    }

    function test_a_changed_order_keeps_the_top_row_in_place() {
        open(200, 80)
        var was = yOf(onTop()), top = onTop()
        var names = savedNames()
        names.splice(10, 0, names.splice(150, 1)[0])   // one row moved from below to above
        names.splice(190, 0, names.splice(20, 1)[0])   // and one from above to below
        change(names)
        compare(onTop(), top)
        compare(yOf(top), was)
        compare(view().model.get(10).name, number(150))
    }

    function test_a_healed_address_keeps_the_row() {
        open(200, 80)
        var was = placesOf(80, 85)
        var item = view().itemAtIndex(indexOf(number(83)))
        var names = savedNames()
        var rows = names.map(n => station(n))
        rows[indexOf(number(83))].hostname = "http://127.0.0.1/moved"
        stationsModel.clear(); stationsModel.append(rows); settle()
        for (var i = 80; i <= 85; i++) compare(yOf(number(i)), was[number(i)])
        compare(view().model.get(indexOf(number(83))).hostname, "http://127.0.0.1/moved")
        compare(view().itemAtIndex(indexOf(number(83))), item, "the row was built again")
    }

    function test_the_keyboard_selection_stays_on_its_station() {
        open(200, 80)
        view().currentIndex = 84
        settle()
        wait(200)    // the list may be following the selection
        var top = onTop(), was = yOf(top)
        change(without(number(3)))
        compare(nameAt(view().currentIndex), number(84))
        compare(yOf(top), was)
        change(without(number(84)))
        compare(nameAt(view().currentIndex), number(85), "the selection left the neighbour")
        compare(yOf(top), was)
    }

    function test_an_off_screen_selection_does_not_pull_the_list() {
        open(200, 80)
        view().currentIndex = 2
        view().positionViewAtIndex(80, ListView.Beginning)
        settle()
        var was = placesOf(80, 85)
        var names = savedNames()
        names.splice(170, 0, names.splice(2, 1)[0])   // the selected station moves far away
        change(names)
        compare(nameAt(view().currentIndex), number(2))
        for (var i = 80; i <= 85; i++) compare(yOf(number(i)), was[number(i)])
    }

    function test_a_new_search_or_filter_starts_at_the_top() {
        open(200, 80)
        root.searchFilter = "Station 101"
        settle()
        compare(onTop(), nameAt(0))
        root.searchFilter = ""
        settle()
        view().positionViewAtIndex(60, ListView.Beginning)
        settle()
        root.favoriteNames = savedNames().slice(0, 150)
        root.favoritesOnly = true
        settle()
        compare(onTop(), nameAt(0))
    }

    // The trash button, pressed the way a listener presses it.
    function test_the_pointer_stays_on_the_row_that_rose() {
        open(200, 80)
        var row = view().itemAtIndex(83)
        var y = row.mapToItem(view(), 0, 0).y + row.height / 2
        mouseMove(view(), view().width / 2, y)
        var trash = need(row, v => v.armed !== undefined, "the trash button")
        tryCompare(trash, "enabledState", true)
        // It takes no room until the row is pointed at, so it is placed only then
        tryVerify(() => trash.mapToItem(row, 0, 0).x > row.width / 2)
        mouseClick(trash)
        verify(trash.armed, "not armed, the button at " + trash.mapToItem(row, 0, 0).x + " of " + row.width)
        wait(600)   // a double click only arms it
        mouseClick(trash)
        tryCompare(view(), "count", 199)
        settle()
        compare(nameAt(view().indexAt(1, view().contentY + y)), number(84))
    }

    // ── A row under the pointer ──────────────────────────────────────────
    // Takes the row by its handle and carries it `rows` places down.
    property real heldX: 0
    property real heldY: 0
    property real rowStep: 0
    function take(name, rows) {
        var row = view().itemAtIndex(indexOf(name))
        var handle = need(row, v => v.preventStealing === true && v.drag !== undefined, "the handle")
        var at = handle.mapToItem(tc, handle.width / 2, handle.height / 2)
        heldX = at.x
        heldY = at.y
        rowStep = row.height + view().spacing
        mouseMove(tc, heldX, heldY)
        mousePress(tc, heldX, heldY)
        carry(rows)
    }
    function carry(rows) {
        for (var i = 1; i <= 8; i++) {
            mouseMove(tc, heldX, heldY + rowStep * rows * i / 8)
            wait(10)
        }
        heldY += rowStep * rows
    }
    function drop() {
        mouseRelease(tc, heldX, heldY)
        settle()
    }
    function logoLands(name) {
        var rows = savedRows()
        rows.find(r => r.name === name).favicon = "http://127.0.0.1/logo.png"
        reloadRows(rows)
        settle()
    }

    // The popup looks for logos by itself and saves each one it finds. The
    // row went back where it came from, out of the listener's hand.
    function test_a_logo_leaves_a_dragged_row_in_hand() {
        open(20)
        wait(400)    // the rows slide in as the popup opens
        take(number(1), 1)
        compare(indexOf(number(1)), 2)
        logoLands(number(7))
        compare(indexOf(number(1)), 2, "the row left the pointer")
        carry(1)
        drop()
        verify(!view().dragActive)
        compare(savedNames().indexOf(number(1)), 3, "the new place was not saved")
        compare(savedNames().map((n, i) => nameAt(i)), savedNames())
        compare(view().model.get(indexOf(number(7))).favicon, "http://127.0.0.1/logo.png")
    }

    // Dropped where it was the row saves nothing, and no write follows.
    function test_what_came_mid_drag_shows_once_the_row_is_let_go() {
        open(20)
        wait(400)
        take(number(1), 1)
        logoLands(number(7))
        carry(-1)
        drop()
        compare(indexOf(number(1)), 1)
        compare(view().model.get(indexOf(number(7))).favicon, "http://127.0.0.1/logo.png")
    }

    // Space on the favorites button while a row is held: the list stands still
    // until the drop, and that is told in the places of the list on the screen.
    function test_a_drop_lands_in_the_list_the_row_was_taken_from_data() {
        return [{ tag: "favorites asked for meanwhile", from: false }, { tag: "all the stations asked for", from: true }]
    }
    function test_a_drop_lands_in_the_list_the_row_was_taken_from(data) {
        const favorites = [4, 1, 9, 12, 2].map(number)
        stations(20)
        root.favoriteNames = favorites
        root.favoritesOnly = data.from
        openPopup()
        view().cacheBuffer = 0
        tryCompare(view(), "count", data.from ? 5 : 20)
        wait(400)
        const saved = savedNames(), at = indexOf(number(1))
        const moved = list => { list = list.slice(); list.splice(at + 2, 0, list.splice(at, 1)[0]); return list }
        take(number(1), 2)
        root.favoritesOnly = !data.from
        settle()
        drop()
        compare(root.favoriteNames, data.from ? moved(favorites) : favorites)
        compare(savedNames(), data.from ? saved : moved(saved))
        tryCompare(view(), "count", data.from ? 20 : 5)
        compare(Array.from({ "length": view().count }, (_, i) => nameAt(i)), data.from ? saved : favorites)
    }

    // Letting go is what brings the list up to date again, so a row that
    // cannot be let go any more must not hold it back.
    function test_a_dragged_row_scrolled_away_lets_go_of_the_list() {
        open(200, 80)
        wait(400)
        take(number(83), 1)
        verify(view().dragActive)
        view().positionViewAtIndex(180, ListView.Beginning)
        settle()
        compare(view().itemAtIndex(indexOf(number(83))), null, "the row is still there")
        verify(!view().dragActive, "nobody can let go of the row")
        change(without(number(185)))
        compare(view().count, 199)
        mouseRelease(tc, heldX, heldY)
        settle()
        compare(savedNames().map((n, i) => nameAt(i)), savedNames())
    }

    function test_a_popup_closed_mid_drag_puts_the_row_back() {
        open(20)
        wait(400)
        take(number(1), 2)
        popup.visible = false
        settle()
        verify(!view().dragActive)
        compare(savedNames().map((n, i) => nameAt(i)), savedNames())
        change(without(number(4)))
        compare(view().count, 19)
        mouseRelease(tc, heldX, heldY)
    }

    function webModel() { return view().webRows.model }
    function webY(i) { return view().webRows.itemAt(i).mapToItem(view(), 0, 0).y }
    function webRows(n) {
        for (var i = 0; i < n; i++)
            webModel().append({ "name": "Web " + i, "url": "http://127.0.0.1/web" + i, "rawUrl": "",
                                "favicon": "", "rbUuid": "w" + i, "codec": "MP3", "bitrate": 128,
                                "country": "", "cc": "", "tags": "", "votes": 0 })
    }

    function openWithWebResults(saved) {
        stations(saved)
        openPopup()
        view().cacheBuffer = 0
        tryCompare(view(), "count", saved)
        webRows(20)
        settle()
    }
    // What the star on a web row does: it saves the station and takes the row away.
    function star(i) {
        var count = view().count
        view().webRows.itemAt(i).starThisRow()
        tryCompare(view(), "count", count + 1)
        settle()
    }

    // With saved rows in view above them, those stay, and so do the results
    // under the starred one.
    function test_starring_a_web_result_under_the_list_moves_nothing_in_view() {
        openWithWebResults(30)
        view().contentY = view().footerItem.y - view().height / 3
        view().returnToBounds()
        settle()
        var list = yOf(number(29)), below = webY(2)
        star(1)
        compare(yOf(number(29)), list)
        compare(webModel().get(1).name, "Web 2")
        compare(webY(1), below)
    }

    // With nothing but web results in view, the rows above the starred one
    // stay and the next one rises into its place.
    function test_starring_among_the_web_results_keeps_their_place_data() {
        return [{ "tag": "a long list above", "saved": 30, "show": 2 },
                { "tag": "a short list above", "saved": 4, "show": 12 }]
    }
    function test_starring_among_the_web_results_keeps_their_place(data) {
        openWithWebResults(data.saved)
        view().contentY = view().footerItem.y + view().webRows.itemAt(data.show).y - view().height / 3
        view().returnToBounds()
        settle()
        var above = webY(data.show - 1), there = webY(data.show)
        star(data.show)
        compare(webModel().get(data.show).name, "Web " + (data.show + 1))
        compare(webY(data.show - 1), above)
        compare(webY(data.show), there)
    }

    // The web results hang under the list as its footer, so they are there too.
    function test_five_thousand_stations_change_quickly() {
        open(5000, 2500)
        webRows(20)
        settle()
        var was = placesOf(2500, 2505)
        var names = without(number(2502))
        var rows = names.map(n => station(n))
        var from = Date.now()
        stationsModel.clear(); stationsModel.append(rows)
        tryCompare(view(), "count", 4999)
        view().forceLayout()
        var took = Date.now() - from
        console.log("a deletion among 5000 stations took", took, "ms")
        verify(took < 1500, "a deletion took " + took + " ms")
        settle()
        compare(yOf(number(2503)), was[number(2502)])
        names.reverse()
        from = Date.now()
        reload(names)
        wait(0)     // the rebuild is queued, not immediate
        view().forceLayout()
        took = Date.now() - from
        compare(nameAt(0), names[0])
        console.log("reversing 4999 stations took", took, "ms")
        verify(took < 1500, "a reversal took " + took + " ms")
    }
"""


def test_a_change_keeps_the_list_where_it_was(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)

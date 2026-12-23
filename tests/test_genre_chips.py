# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The genre chips never push a station row the listener already sees.

They came from the directory after the list was drawn, and on a slow
connection every row dropped about 30 px just as a click was on its way. The
last answer's chips now show from the first frame, and a new answer waits
until no row can move. The directory is a stand-in that answers when the test
says so.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    readonly property var fresh: ["rock", "pop", "jazz", "dance", "classical", "news", "80s", "oldies"]

    function settle() { wait(150); waitForPolish(stationView()) }
    function opened(saved, n) {
        Plasmoid.configuration.searchGenres = saved
        root.rbRequests = []
        root.faceShown = true
        stations(n === undefined ? 6 : n)
        openPopup()
        settle()
    }
    function answer(names, status) {
        var asked = root.rbRequests.filter(r => r.path.indexOf("/json/tags") === 0)
        verify(asked.length > 0, "the genres were never asked for")
        var tags = names.map(name => ({ "name": name, "stationcount": 500 }))
        asked[asked.length - 1].done({ "status": status || 200, "responseText": JSON.stringify(tags) })
        settle()
    }
    function chip(name) {
        return find(face, v => v.modelData === name && v.checkable !== undefined && onScreen(v))
    }
    function rowTops() {
        return [0, 1, 2].map(i => stationView().itemAtIndex(i).mapToItem(null, 0, 0).y)
    }
    function reopen() {
        root.faceShown = false
        settle()
        root.faceShown = true
        settle()
    }

    function test_the_first_answer_waits_for_the_next_opening() {
        opened("[]")
        var was = rowTops()
        answer(fresh)
        compare(rowTops(), was)
        reopen()
        verify(chip("rock"), "the chips never came")
    }

    function test_last_times_chips_are_there_from_the_start() {
        opened('["ambient", "blues", "country"]')
        verify(chip("blues"), "nothing from last time")
        var was = rowTops()
        answer(fresh)
        compare(rowTops(), was)
        verify(chip("blues") && !chip("rock"), "the chips changed under the pointer")
        reopen()
        verify(chip("rock") && !chip("blues"), "the new chips never came")
    }

    function test_a_silent_directory_moves_nothing() {
        opened('["ambient", "blues"]')
        var was = rowTops()
        answer([], 503)
        answer(["no such genre"])
        compare(rowTops(), was)
        verify(chip("blues"))
        reopen()
        verify(chip("blues"), "a failed answer threw the saved chips away")
    }

    // A desktop widget is never closed; a new search rebuilds the list anyway.
    function test_a_new_search_brings_the_new_chips() {
        opened("[]")
        answer(fresh)
        root.searchFilter = "station"
        settle()
        root.searchFilter = ""
        settle()
        verify(chip("rock"), "the chips never came")
    }

    function test_an_empty_list_has_no_row_to_push() {
        opened("[]", 0)
        answer(fresh)
        verify(chip("rock"), "the chips waited for nothing")
    }
"""


def test_genre_chips_never_push_a_row(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)

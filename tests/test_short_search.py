# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A word too short for the web says so, and Enter asks all the same.

"u2" and "東京" answered "No matching stations" although the directory was
never asked. A short word now says how to search the web, Enter asks it, and
two characters of Chinese, Japanese or Korean writing are a whole word that
goes out by itself. The directory is a stand-in that only takes the requests.
"""

from pathlib import Path

from popupface import run_face

TESTS = """
    readonly property string unasked: "Type three letters or press Enter to search the web"

    function opened(names) {
        root.rbRequests = []
        reload(names || ["Radio One", "Classic FM"])
        openPopup()
        popup.forceActiveFocus()
    }
    // What the directory was asked for stations.
    function searches() {
        return root.rbRequests.map(r => r.path).filter(p => p.indexOf("/json/stations/search") === 0)
    }
    function says(text) {
        return !!find(face, v => v.text === text && v.visible && onScreen(v))
    }
    function field() { return need(face, v => v.jumpToList !== undefined, "the search field") }
    function typed(word) {
        field().forceActiveFocus()
        field().text = word
        wait(900)    // past the typing delay
    }
    // Answer every waiting request with nothing, follow-ups included.
    function answerEmpty() {
        for (var i = 0; i < root.rbRequests.length; i++)
            root.rbRequests[i].done({ "status": 200, "responseText": "[]" })
    }

    function test_a_short_word_is_not_asked_and_says_how_to() {
        opened()
        keyClick(Qt.Key_U)
        keyClick(Qt.Key_2)
        wait(900)
        compare(root.searchFilter, "u2")
        compare(searches(), [])
        verify(says("Nothing in your list matches"), "no headline")
        verify(says(unasked), "no word on how to search the web")
        verify(!says("No matching stations"), "a search nobody made found nothing")
    }

    function test_enter_asks_for_a_short_word_data() {
        return [{ "tag": "Return", "key": Qt.Key_Return }, { "tag": "keypad Enter", "key": Qt.Key_Enter }]
    }
    function test_enter_asks_for_a_short_word(data) {
        opened()
        typed("u2")
        keyClick(data.key)
        var asked = searches()
        verify(asked.length > 0, "nothing was asked")
        verify(asked[0].indexOf("name=u2") > 0, asked[0])
        answerEmpty()
        tryVerify(() => says("No matching stations"), 2000, "no honest empty answer")
        verify(!says(unasked))
    }

    function test_enter_before_the_typing_delay_asks_once() {
        opened()
        keyClick(Qt.Key_U)
        keyClick(Qt.Key_2)
        keyClick(Qt.Key_Return)
        wait(900)
        compare(searches().length, 1, String(searches()))
    }

    function test_two_characters_of_east_asian_writing_are_asked_by_themselves_data() {
        return [{ "tag": "Chinese", "word": "東京" }, { "tag": "Japanese", "word": "らじ" },
                { "tag": "Korean", "word": "서울" }, { "tag": "rare Chinese", "word": "𠮷野" }]
    }
    function test_two_characters_of_east_asian_writing_are_asked_by_themselves(data) {
        opened()
        typed(data.word)
        var asked = searches()
        verify(asked.length > 0 && asked[0].indexOf("name=" + encodeURIComponent(data.word)) > 0, String(asked))
    }

    // An empty field looked like a word Enter had asked about: thirty of the
    // directory's most voted stations came in under the listener's own.
    function test_an_empty_field_asks_nothing_data() {
        return [{ "tag": "Escape", "clear": () => keyClick(Qt.Key_Escape) },
                { "tag": "the letters deleted",
                  "clear": () => { for (let i = 0; i < 4; i++) keyClick(Qt.Key_Backspace) } },
                { "tag": "the simple view switched on", "clear": () => { Plasmoid.configuration.simpleView = true } },
                { "tag": "other directories chosen",
                  "clear": () => { keyClick(Qt.Key_Escape); face.useDirectory(true) } }]
    }
    function test_an_empty_field_asks_nothing(data) {
        opened()
        typed("jazz")
        verify(searches().length > 0)
        root.rbRequests = []
        data.clear()
        wait(900)
        const asked = searches(), busy = face.webSearching
        Plasmoid.configuration.simpleView = false
        face.extraDirectories = false
        compare(root.searchFilter, "")
        compare(asked, [])
        verify(!busy, "a search for nothing is under way")
    }

    function test_one_such_character_waits_for_enter() {
        opened()
        typed("東")
        compare(searches(), [])
        verify(says(unasked))
        keyClick(Qt.Key_Return)
        verify(searches().length > 0, "Enter asked nothing")
    }

    function test_a_country_code_is_asked_as_before() {
        opened()
        typed("uk")
        verify(searches().length > 0 && searches()[0].indexOf("countrycode=GB") > 0, String(searches()))
    }

    function test_enter_goes_to_a_match_in_the_list() {
        opened(["U2 Tribute", "Classic FM"])
        typed("u2")
        compare(stationView().count, 1)
        keyClick(Qt.Key_Return)
        verify(stationView().activeFocus, "Return did not go to the list")
        compare(searches(), [])
    }

    function test_a_short_word_in_the_favourites_view_says_it_too() {
        opened()
        root.favoriteNames = ["Radio One"]
        root.favoritesOnly = true
        typed("u2")
        verify(says(unasked))
    }
"""


def test_a_short_word_says_how_to_search_the_web(tmp_path: Path) -> None:
    run_face(tmp_path, TESTS)

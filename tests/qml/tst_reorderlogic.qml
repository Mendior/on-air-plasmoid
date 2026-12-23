// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The popup list's reorder decisions: what the filtered model shows, when
// a rebuild may be skipped for an in-place patch, and how a live drag's
// final index translates into the engine's insert-before slot. Every one
// of these has an off-by-one waiting — they live under tests.
import QtQuick
import QtTest

import "../../package/contents/ui/ReorderLogic.js" as RL

TestCase {
    name: "ReorderLogic"

    function _st(name, host, favicon) {
        return { name: name, hostname: host || ("http://" + name + ".example/s"),
                 favicon: favicon || "", active: true }
    }
    function _fakeModel(rows) {
        return {
            rows: rows,
            patches: [],
            count: rows.length,
            get: function(i) { return this.rows[i] },
            setProperty: function(i, k, v) {
                this.rows[i][k] = v
                this.patches.push(i + ":" + k)
            }
        }
    }

    // ── buildFilteredRows ────────────────────────────────────────────────

    function test_main_list_rows_carry_their_positions() {
        var rows = RL.buildFilteredRows([_st("A"), _st("B"), _st("C")], [], "", false)
        compare(rows.length, 3)
        compare(rows[0].name, "A")
        compare(rows[2].originalIndex, 2)
        compare(rows[1].active, true)
    }

    function test_personal_stations_match_separate_words_without_the_directory() {
        var stations = [_st("Rádio Nova 2"), _st("Radio Nova 24"), _st("Nova")]
        var favs = ["Rádio Nova 2", "Radio Nova 24"]
        for (var favOnly of [false, true]) {
            compare(_names(RL.buildFilteredRows(stations, favs, "nova 2 radio", favOnly)), ["Rádio Nova 2"])
            compare(_names(RL.buildFilteredRows(stations, favs, "nova 2", favOnly)), ["Rádio Nova 2", "Radio Nova 24"])
            compare(_names(RL.buildFilteredRows(stations, favs, "nova missing", favOnly)), [])
        }
    }

    function test_saved_stations_match_the_audio_format_and_rate() {
        const radio = [
            {name: "Folk", hostname:"https://folk.example", bitrate:320000, codec:"MP3"},
            {name: "Folk low", hostname:"https://low.example", bitrate:64, codec:"MP3"},
            {name: "Folk 320 kb/s", hostname:"https://unknown.example", bitrate:0, codec:"AAC"},
            {name: "Club 80 Trance FLAC", hostname:"https://trance.example", bitrate:6144, codec:"OGG"}
        ]
        compare(_names(RL.buildFilteredRows(radio, [], "320 kb/s", false)), ["Folk"])
        compare(_names(RL.buildFilteredRows(radio, [], "Folk 320 kb/s MP3", false)), ["Folk"])
        compare(_names(RL.buildFilteredRows(radio, [], "6000+ kb/s", false)), ["Club 80 Trance FLAC"])
        compare(_names(RL.buildFilteredRows(radio, ["Folk low", "Folk"], "MP3", true)), ["Folk low", "Folk"])
    }

    // "Opus", "MP3" and "FLAC" are words stations are named with. The saved
    // list shows a row for what it is called before asking what it sends.
    readonly property var _namedAfterSound: [
        {name: "Opus 94 Klassik", hostname: "https://klassik.example", bitrate: 128, codec: "MP3"},
        {name: "Opus 94", hostname: "https://opus94.example", bitrate: 128, codec: "MP3"},
        {name: "Radio Opus", hostname: "https://radioopus.example", bitrate: 192, codec: "AAC"},
        {name: "MP3 Hits", hostname: "https://hits.example", bitrate: 96, codec: "AAC+"},
        {name: "Jazz FM", hostname: "https://jazz.example", bitrate: 128, codec: "MP3"},
        {name: "Jazz Lossless", hostname: "https://lossless.example", bitrate: 900, codec: "FLAC"},
        {name: "Talk 94", hostname: "https://talk.example", bitrate: 64, codec: "OPUS"},
        {name: "Folk 320 kb/s", hostname: "https://folk.example", bitrate: 0, codec: "AAC"},
        {name: "Folk", hostname: "https://folk320.example", bitrate: 320, codec: "MP3"}
    ]
    function test_a_codec_word_in_a_saved_name_does_not_hide_the_station_data() {
        return [
            {tag: "the name in full", typed: "opus 94", shown: ["Opus 94", "Opus 94 Klassik", "Talk 94"]},
            {tag: "in capitals and spaces", typed: "  OPUS  94 ", shown: ["Opus 94", "Opus 94 Klassik", "Talk 94"]},
            {tag: "the word last", typed: "radio opus", shown: ["Radio Opus"]},
            {tag: "the word first", typed: "mp3 hits", shown: ["MP3 Hits"]},
            {tag: "the word alone", typed: "opus", shown: ["Opus 94 Klassik", "Opus 94", "Radio Opus", "Talk 94"]}
        ]
    }
    function test_a_codec_word_in_a_saved_name_does_not_hide_the_station(data) {
        compare(_names(RL.buildFilteredRows(_namedAfterSound, [], data.typed, false)), data.shown)
    }
    function test_a_name_typed_in_full_is_found_among_the_favourites_too() {
        const favs = ["Talk 94", "Opus 94", "Jazz FM"]
        compare(_names(RL.buildFilteredRows(_namedAfterSound, favs, "opus 94", true)), ["Opus 94", "Talk 94"])
    }
    function test_sound_words_outside_the_name_still_filter_by_sound_data() {
        return [
            {tag: "a codec after a genre", typed: "jazz FLAC", shown: ["Jazz Lossless"]},
            {tag: "a codec no name holds", typed: "aac", shown: ["Radio Opus", "Folk 320 kb/s"]},
            {tag: "a rate alone", typed: "320 kb/s", shown: ["Folk"]},
            {tag: "a rate after a name", typed: "folk 320 kb/s", shown: ["Folk"]},
            {tag: "a rate and a codec", typed: "Folk 320 kb/s MP3", shown: ["Folk"]}
        ]
    }
    function test_sound_words_outside_the_name_still_filter_by_sound(data) {
        compare(_names(RL.buildFilteredRows(_namedAfterSound, [], data.typed, false)), data.shown)
    }

    function test_filter_is_fold_blind_like_the_search() {
        var rows = RL.buildFilteredRows(
            [_st("Sõbra Raadio"), _st("Radio Nova")], [], "sobra", false)
        compare(rows.length, 1)
        compare(rows[0].name, "Sõbra Raadio")
        compare(rows[0].originalIndex, 0)
    }

    function test_favorites_follow_their_own_order_and_skip_hidden() {
        // "Gone" is a favorite whose station was deactivated — it keeps its
        // favorite status but cannot be shown; the rows skip it silently.
        var rows = RL.buildFilteredRows(
            [_st("A"), _st("B"), _st("C")], ["C", "Gone", "A"], "", true)
        compare(rows.length, 2)
        compare(rows[0].name, "C")
        compare(rows[0].originalIndex, 2)
        compare(rows[1].name, "A")
        compare(rows[1].originalIndex, 0)
    }

    function test_duplicate_names_resolve_to_the_first_station() {
        var rows = RL.buildFilteredRows(
            [_st("Twin", "http://one/"), _st("Twin", "http://two/")],
            ["Twin"], "", true)
        compare(rows.length, 1)
        compare(rows[0].hostname, "http://one/")
        compare(rows[0].originalIndex, 0)
    }

    function test_a_station_named_constructor_is_not_an_object_property() {
        var rows = RL.buildFilteredRows(
            [_st("constructor")], ["constructor"], "", true)
        compare(rows.length, 1)
        compare(rows[0].name, "constructor")
        // ...and a favorite by a prototype name with NO such station stays out.
        compare(RL.buildFilteredRows([_st("A")], ["toString"], "", true).length, 0)
    }

    function test_filter_applies_inside_the_favorites_view_too() {
        var rows = RL.buildFilteredRows(
            [_st("Jazz FM"), _st("Rock FM")], ["Rock FM", "Jazz FM"], "jazz", true)
        compare(rows.length, 1)
        compare(rows[0].name, "Jazz FM")
    }

    function test_exact_station_name_leads_filtered_stations_and_favorites() {
        const list = [_st("Hitmix Estonia"), _st("HitMix"), _st("HitMix Brasil")]
        const fav = ["HitMix Brasil", "Hitmix Estonia", "HitMix"]
        for (const only of [false, true]) {
            const rows = RL.buildFilteredRows(list, fav, "  hItMix ", only)
            compare(_names(rows), only ? ["HitMix", "HitMix Brasil", "Hitmix Estonia"]
                                       : ["HitMix", "Hitmix Estonia", "HitMix Brasil"])
            compare(rows[0].originalIndex, 1)
            compare(_names(RL.buildFilteredRows(list, fav, "", only)), only ? fav : _names(list))
            compare(_names(RL.buildFilteredRows(list, fav, "hitm", only)), only ? fav : _names(list))
        }
        compare(_names(RL.buildFilteredRows([_st("Võmba FM Gold"), _st("Võmba FM")], [], "vomba fm", false)),
                ["Võmba FM", "Võmba FM Gold"])
    }

    function test_one_swapped_letter_pair_recalls_a_whole_saved_name() {
        const list = [_st("Hitmix Estonia"), _st("HitMix")]
        const directory = list.map(s => ({url: s.hostname}))
        compare(_names(RL.buildFilteredRows(list, [], "hitmxi", false)), ["HitMix"])
        compare(_names(RL.buildFilteredRows(list, [], "hitmxi", false, directory)), ["HitMix", "Hitmix Estonia"])
        compare(_names(RL.buildFilteredRows(list, ["Hitmix Estonia"], "hitmxi", true)), [])
        compare(_names(RL.buildFilteredRows(list, ["Hitmix Estonia", "HitMix"], "hitmxi", true)), ["HitMix"])
        const literal = [_st("HitMix"), _st("Hitmxi Gold"), _st("Hitmxi")]
        compare(_names(RL.buildFilteredRows(literal, [], "hitmxi", false)), ["Hitmxi", "Hitmxi Gold"])
        compare(_names(RL.buildFilteredRows(literal.slice(0, 2), [], "hitmxi", false)), ["Hitmxi Gold"])
        const shortNames = [_st("IQ"), _st("QI"), _st("NRJ"), _st("NJR"), _st("Gold"), _st("Glod")]
        for (const item of shortNames)
            compare(_names(RL.buildFilteredRows(shortNames, [], item.name, false)), [item.name])
        compare(_names(RL.buildFilteredRows([_st("Radio 12")], [], "Radio 21", false)), [])
        compare(_names(RL.buildFilteredRows(list, [], "htimxi", false)), [])
        compare(_names(RL.buildFilteredRows([_st("Abced"), _st("Acbde")], [], "abcde", false)), [])
    }

    // ── buildFilteredRows: stations the directory's answer named ─────────
    // "Example FM" is saved; the directory files it under Estonia and jazz.
    function _example() {
        return { name: "Example FM", hostname: "https://example.fm/live", favicon: "", active: true, uuid: "ex-1", prev: "" }
    }
    readonly property var _exampleNamed: ({ url_resolved: "https://example.fm/live", url: "", stationuuid: "ex-1" })
    function _names(rows) { return rows.map(function(r) { return r.name }) }

    function test_a_saved_station_the_directory_named_shows_whatever_its_name_says() {
        var list = [_st("Alpha"), _example(), _st("Jazz FM")]
        // By its country, its language and its genre the text is not in the name.
        compare(_names(RL.buildFilteredRows(list, [], "estonia", false, [_exampleNamed])), ["Example FM"])
        compare(_names(RL.buildFilteredRows(list, [], "estonian", false, [_exampleNamed])), ["Example FM"])
        // The saved order stands, and the row knows its place in the list.
        var rows = RL.buildFilteredRows(list, [], "jazz", false, [_exampleNamed])
        compare(_names(rows), ["Example FM", "Jazz FM"])
        compare(rows[0].originalIndex, 1)
        compare(rows[0].hostname, "https://example.fm/live")
        compare(rows[1].originalIndex, 2)
    }

    function test_a_station_nothing_named_is_still_found_by_its_name_alone() {
        var list = [_st("Alpha"), _example(), _st("Jazz FM")]
        compare(_names(RL.buildFilteredRows(list, [], "jazz", false, [])), ["Jazz FM"])
        compare(_names(RL.buildFilteredRows(list, [], "example", false, [])), ["Example FM"])
        // Named and matching by name is one row, not two.
        compare(_names(RL.buildFilteredRows(list, [], "example", false, [_exampleNamed, _exampleNamed])), ["Example FM"])
        // What the answer named and the list does not hold changes nothing.
        compare(_names(RL.buildFilteredRows(list, [], "jazz", false,
                    [{ url_resolved: "https://gone.example/x", url: "", stationuuid: "gone" }])), ["Jazz FM"])
    }

    function test_a_named_station_is_found_under_another_address() {
        // The directory moved the record to another server under the same uuid.
        var moved = { url_resolved: "https://cdn2.example.fm/live", url: "", stationuuid: "ex-1" }
        compare(_names(RL.buildFilteredRows([_example()], [], "jazz", false, [moved])), ["Example FM"])
        // A heal moved the saved row, and the answer names where it was.
        var healed = { name: "Example FM", hostname: "https://new.example.fm/live", favicon: "", active: true,
                       uuid: "", prev: "http://example.fm/live/" }
        compare(_names(RL.buildFilteredRows([healed], [], "jazz", false,
                    [{ url_resolved: "https://example.fm/live", url: "", stationuuid: "" }])), ["Example FM"])
        // The row a star has just added: known by the address it was starred at.
        compare(_names(RL.buildFilteredRows([_st("Alpha"), _st("Fresh", "https://fresh.example/s")], [], "jazz", false,
                    [{ url_resolved: "http://fresh.example/s/", url: "", stationuuid: "" }])), ["Fresh"])
        // The same uuid twice in the list: the first row is the one shown.
        var twin = _example(); twin.name = "Example FM 2"; twin.hostname = "https://other.example/live"
        compare(_names(RL.buildFilteredRows([_example(), twin], [], "jazz", false, [_exampleNamed])), ["Example FM"])
    }

    function test_named_stations_do_not_break_into_the_favourites_view() {
        var list = [_st("Jazz FM"), _st("Alpha"), _example()]
        // A favourite the answer named shows there, in the favourites' order
        // and not the list's.
        compare(_names(RL.buildFilteredRows(list, ["Example FM", "Jazz FM"], "jazz", true, [_exampleNamed])),
                ["Example FM", "Jazz FM"])
        // The star taken away again: saved, named, and no favourite.
        compare(_names(RL.buildFilteredRows(list, ["Jazz FM"], "jazz", true, [_exampleNamed])), ["Jazz FM"])
        // Out of the favourites view the star makes no difference to it.
        compare(_names(RL.buildFilteredRows(list, ["Jazz FM"], "jazz", false, [_exampleNamed])), ["Jazz FM", "Example FM"])
    }

    function test_without_text_every_station_shows_named_or_not() {
        var list = [_st("Alpha"), _example(), _st("Jazz FM")]
        compare(_names(RL.buildFilteredRows(list, [], "", false, [_exampleNamed])), ["Alpha", "Example FM", "Jazz FM"])
        compare(_names(RL.buildFilteredRows(list, [], "   ", false, [_exampleNamed])), ["Alpha", "Example FM", "Jazz FM"])
        compare(_names(RL.buildFilteredRows(list, ["Alpha"], "", true, [_exampleNamed])), ["Alpha"])
    }

    function test_a_list_of_named_stations_that_is_none_names_nothing() {
        var list = [_st("Alpha"), _example(), _st("Jazz FM")]
        var none = [undefined, null, "", "https://example.fm/live", 7, {}, { length: 1, 0: _exampleNamed }]
        for (var i = 0; i < none.length; i++)
            compare(_names(RL.buildFilteredRows(list, [], "jazz", false, none[i])), ["Jazz FM"])
        compare(_names(RL.buildFilteredRows(list, [], "jazz", false)), ["Jazz FM"])
        // Entries that are no rows are stepped over and the good one counts.
        compare(_names(RL.buildFilteredRows(list, [], "jazz", false,
                    [null, 7, "ex-1", {}, { url_resolved: 5, url: [], stationuuid: {} }, _exampleNamed])),
                ["Example FM", "Jazz FM"])
        // An empty address and an empty uuid name no station, a station without them neither.
        compare(_names(RL.buildFilteredRows([{ name: "Bare", hostname: "", active: true }, _st("Jazz FM")], [], "jazz", false,
                    [{ url_resolved: "", url: "", stationuuid: "" }])), ["Jazz FM"])
    }

    function test_many_named_stations_in_a_long_list_keep_the_list_order() {
        var list = [], named = [], want = []
        for (var i = 0; i < 400; i++) {
            list.push({ name: "Station " + i, hostname: "https://s" + i + ".example/live", favicon: "", active: true,
                        uuid: "u-" + i, prev: "" })
            if (i % 3 === 0) {
                // Named back to front, twice over: the order on screen is the list's.
                named.unshift({ url_resolved: "", url: "http://S" + i + ".example:80/live/", stationuuid: "" })
                named.push({ url_resolved: "https://elsewhere.example/" + i, url: "", stationuuid: "u-" + i })
                want.push("Station " + i)
            }
        }
        var rows = RL.buildFilteredRows(list, [], "zzz", false, named)
        compare(rows.length, 134)
        compare(_names(rows), want)
        compare(rows[133].originalIndex, 399)
    }

    // ── syncModelToRows ──────────────────────────────────────────────────

    function test_identical_sequence_patches_nothing_and_skips_rebuild() {
        var m = _fakeModel([
            { name: "A", hostname: "h1", favicon: "f1", active: true, originalIndex: 0 },
            { name: "B", hostname: "h2", favicon: "f2", active: true, originalIndex: 1 }])
        verify(RL.syncModelToRows(m, [
            { name: "A", hostname: "h1", favicon: "f1", active: true, originalIndex: 0 },
            { name: "B", hostname: "h2", favicon: "f2", active: true, originalIndex: 1 }]))
        compare(m.patches.length, 0)
    }

    function test_same_stations_new_numbers_are_patched_in_place() {
        // The view moved a row live; the rebuilt rows carry the same
        // stations in the same (already-moved) order but fresh
        // originalIndex values — the model must be patched, NOT rebuilt.
        var m = _fakeModel([
            { name: "B", hostname: "h2", favicon: "", active: true, originalIndex: 1 },
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 0 }])
        verify(RL.syncModelToRows(m, [
            { name: "B", hostname: "h2", favicon: "", active: true, originalIndex: 0 },
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 1 }]))
        compare(m.rows[0].originalIndex, 0)
        compare(m.rows[1].originalIndex, 1)
        compare(m.patches.length, 2)
    }

    function test_a_backfilled_logo_lands_without_a_rebuild() {
        var m = _fakeModel([
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 0 }])
        verify(RL.syncModelToRows(m, [
            { name: "A", hostname: "h1", favicon: "http://x/l.png", active: true, originalIndex: 0 }]))
        compare(m.rows[0].favicon, "http://x/l.png")
    }

    // The settings pages keep more of a station than the popup's list shows.
    function test_every_role_a_row_brings_is_written_in_place() {
        var m = _fakeModel([
            { name: "A", hostname: "h1", favicon: "", active: true, prev: "", country: "", bitrate: 0 }])
        var row = { name: "A", hostname: "h1", favicon: "", active: false, prev: "h0", country: "Estonia", bitrate: 128 }
        verify(RL.syncModelToRows(m, [row]))
        compare(m.rows[0], row)
        compare(m.patches.length, 4)
    }

    function test_a_different_sequence_demands_a_rebuild() {
        var m = _fakeModel([
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 0 },
            { name: "B", hostname: "h2", favicon: "", active: true, originalIndex: 1 }])
        // Different order without fresh numbers, a rename, a length change,
        // and a same-name different-station swap all refuse the patch road.
        verify(!RL.syncModelToRows(m, [
            { name: "B", hostname: "h2", favicon: "", active: true, originalIndex: 1 },
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 0 }]))
        verify(!RL.syncModelToRows(m, [
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 0 }]))
        verify(!RL.syncModelToRows(m, [
            { name: "A", hostname: "h1", favicon: "", active: true, originalIndex: 0 },
            { name: "B", hostname: "OTHER", favicon: "", active: true, originalIndex: 1 }]))
    }

    // ── reconcileModel ───────────────────────────────────────────────────

    ListModel { id: shown }
    SignalSpy { id: taken; target: shown; signalName: "rowsRemoved" }
    SignalSpy { id: put; target: shown; signalName: "rowsInserted" }

    function _shown(names) {
        return names.map((n, i) => ({ name: n, hostname: "http://" + n, favicon: "", active: true, originalIndex: i }))
    }
    function _fill(names) {
        shown.clear()
        shown.append(_shown(names))
        taken.clear()
        put.clear()
    }
    // How many rows went out and came in.
    function _moved() {
        var out = [0, 0]
        for (var i = 0; i < taken.count; i++) out[0] += taken.signalArguments[i][2] - taken.signalArguments[i][1] + 1
        for (i = 0; i < put.count; i++) out[1] += put.signalArguments[i][2] - put.signalArguments[i][1] + 1
        return out
    }
    function _list() {
        var out = []
        for (var i = 0; i < shown.count; i++) out.push(shown.get(i).name)
        return out
    }

    function test_a_deleted_station_is_the_only_row_that_goes() {
        _fill(["a", "b", "c", "d", "e"])
        compare(RL.reconcileModel(shown, _shown(["a", "b", "d", "e"]), 1, 3), 2)
        compare(_list(), ["a", "b", "d", "e"])
        compare(_moved(), [1, 0])
        compare(shown.get(3).originalIndex, 3)
    }

    function test_the_current_station_going_is_said() {
        _fill(["a", "b", "c"])
        compare(RL.reconcileModel(shown, _shown(["a", "c"]), 0, 1), -1)
    }

    function test_an_added_station_is_the_only_row_that_comes() {
        _fill(["a", "b", "c"])
        compare(RL.reconcileModel(shown, _shown(["a", "new", "b", "c", "last"]), 0, 2), 3)
        compare(_list(), ["a", "new", "b", "c", "last"])
        compare(_moved(), [0, 2])
    }

    function test_a_healed_address_stays_the_same_row() {
        _fill(["a", "b", "c"])
        var rows = _shown(["a", "b", "c"])
        rows[1].hostname = "http://moved"
        rows[1].favicon = "logo.png"
        compare(RL.reconcileModel(shown, rows, 0, 1), 1)
        compare(_moved(), [0, 0])
        compare(shown.get(1).hostname, "http://moved")
        compare(shown.get(1).favicon, "logo.png")
    }

    // The rows the listener looks at stay, and the fewest others move.
    function test_a_changed_order_moves_the_fewest_rows_data() {
        return [
            { "tag": "one row from the bottom to the top", "names": ["f", "a", "b", "c", "d", "e"], "top": 0, "current": 2, "moved": [1, 1] },
            { "tag": "one row from the top to the bottom", "names": ["b", "c", "d", "e", "f", "a"], "top": 2, "current": 3, "moved": [1, 1] },
            { "tag": "the whole list reversed", "names": ["f", "e", "d", "c", "b", "a"], "top": 2, "current": 2, "moved": [5, 5] },
        ]
    }
    function test_a_changed_order_moves_the_fewest_rows(data) {
        _fill(["a", "b", "c", "d", "e", "f"])
        var names = ["a", "b", "c", "d", "e", "f"]
        compare(RL.reconcileModel(shown, _shown(data.names), data.top, data.current), data.names.indexOf(names[data.current]))
        compare(_list(), data.names)
        compare(_moved(), data.moved)
    }

    function test_the_top_row_outranks_the_current_one() {
        // "a" and "e" change places: only one of them can stand still.
        _fill(["a", "b", "c", "d", "e"])
        compare(RL.reconcileModel(shown, _shown(["e", "b", "c", "d", "a"]), 4, 0), 4)
        compare(_list(), ["e", "b", "c", "d", "a"])
        // "e" was the top row in view, so "a" is the one that went and came.
        compare(_moved()[0], 4)
    }

    // A list written by hand can hold a station's name as a number: with the
    // row above it deleted, a click on it played the station below.
    function test_a_number_for_a_name_still_points_at_its_station() {
        const saved = [{ name: "First", hostname: "http://1" }, { name: 123, hostname: "http://2" },
                       { name: "Last", hostname: 3 }]
        const rows = () => RL.buildFilteredRows(saved, [], "", false, [])
        shown.clear()
        shown.append(rows())
        saved.shift()
        RL.reconcileModel(shown, rows(), 0, -1)
        compare(_list(), ["123", "Last"])
        compare([shown.get(0).originalIndex, shown.get(1).originalIndex], [0, 1])
    }

    function test_rows_sharing_a_name_and_address_keep_their_count() {
        _fill(["a", "b", "a", "c"])
        RL.reconcileModel(shown, _shown(["a", "a", "a"]), 0, 0)
        compare(_list(), ["a", "a", "a"])
    }

    // ── savedRows ────────────────────────────────────────────────────────

    // dynamicRoles like StationsModel.qml: those rows are QObjects, and
    // their objectName is what came along into the saved JSON.
    ListModel { id: savedModel; dynamicRoles: true }

    function test_a_saved_row_is_its_roles_and_nothing_else() {
        savedModel.clear()
        savedModel.append({ name: "Alpha", hostname: "http://a.example/s", favicon: "", active: true })
        savedModel.append({ name: "Beta", hostname: "http://b.example/s", favicon: "x.png", active: false })
        var rows = RL.savedRows(savedModel)
        compare(rows.length, 2)
        for (var i = 0; i < rows.length; i++)
            compare(Object.keys(rows[i]).sort().join(","), "active,favicon,hostname,name", "row " + i)
        compare(rows[1].name, "Beta")
        compare(rows[1].hostname, "http://b.example/s")
        compare(rows[1].favicon, "x.png")
        compare(rows[1].active, false)
    }

    function test_an_empty_prev_is_not_written_down() {
        // Every model row carries prev (DoorLogic.normalize gives it, so a
        // role's shape is set by the first row); the stored list keeps only
        // the ones that say something.
        savedModel.clear()
        savedModel.append({ name: "Alpha", hostname: "http://a.example/s", favicon: "", active: true, prev: "" })
        savedModel.append({ name: "Beta", hostname: "http://b.example/s", favicon: "", active: true,
                            prev: "http://old.example/b" })
        var rows = RL.savedRows(savedModel)
        compare(Object.keys(rows[0]).sort().join(","), "active,favicon,hostname,name")
        compare(rows[1].prev, "http://old.example/b")
    }

    // ── mergeExternal ────────────────────────────────────────────────────

    function _norm(o) {
        var keys = Object.keys(o).filter(function(k) { return o[k] !== undefined }).sort()
        var flat = {}
        for (var i = 0; i < keys.length; i++) flat[keys[i]] = o[keys[i]]
        return JSON.stringify(flat)
    }
    function _row(name, host, extra) {
        var r = { name: name, hostname: host }
        for (var k in (extra || {})) r[k] = extra[k]
        return r
    }
    function _hosts(rows) { return rows.map(function(r) { return r.name + "@" + r.hostname }).join(",") }

    function test_merge_keeps_a_row_removed_here_removed() {
        var base = [_row("A", "a"), _row("B", "b"), _row("G", "g")]
        var cur = [_row("A", "a"), _row("G", "g")]
        var ext = [_row("A", "a", { favicon: "l" }), _row("B", "b"), _row("G", "g")]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "A@a,G@g")
        compare(m.rows[0].favicon, "l", "the popup's change to a row untouched here still lands")
        verify(m.changed)
    }

    function test_merge_follows_a_move_in_place() {
        var base = [_row("A", "a"), _row("B", "b1"), _row("G", "g")]
        var cur = [_row("A", "a"), _row("B", "b1"), _row("G", "g", { active: false })]
        var ext = [_row("A", "a"), _row("B", "b2", { prev: "b1" }), _row("G", "g")]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "A@a,B@b2,G@g")
        compare(m.rows[2].active, false, "the local edit stays")
        verify(m.changed)
    }

    function test_merge_carries_a_move_onto_a_row_renamed_here() {
        // A rename here and a heal there used to leave the renamed row on the
        // dead address, and the popup's next load then lost its favorite: the
        // name it knew sat nowhere, and its old address held nothing.
        var base = [_row("A", "a"), _row("B", "b1", { uuid: "u" })]
        var cur = [_row("A", "a"), _row("B mine", "b1", { uuid: "u" })]
        var ext = [_row("A", "a"), _row("B", "b2", { prev: "b1", uuid: "u" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "A@a,B mine@b2")
        compare(m.rows[1].prev, "b1")
        compare(m.rows[1].uuid, "u")
        verify(m.changed)
    }

    function test_merge_takes_what_the_popup_found_for_a_row_edited_here() {
        var base = [_row("A", "a", { favicon: "" })]
        var cur = [_row("A mine", "a", { favicon: "" })]
        var ext = [_row("A", "a", { favicon: "l" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(m.rows[0].name, "A mine", "the edit here")
        compare(m.rows[0].favicon, "l", "the logo the popup found")
        // A field changed on both sides is this page's.
        cur = [_row("A", "a", { favicon: "mine" })]
        compare(RL.mergeExternal(base, cur, ext, _norm).rows[0].favicon, "mine")
    }

    function test_merge_does_not_take_one_rows_old_address_for_another_row() {
        // R was healed off a shoutcast port long ago and still says so in
        // prev; a new station S lives there now. The popup moves S, with an
        // edit pending here: S used to vanish and R came twice.
        var ip = "http://1.2.3.4:8000/stream"
        var base = [_row("S", ip), _row("R", "http://r.example/live", { prev: ip }), _row("Z", "z")]
        var cur = [_row("S", ip), _row("R", "http://r.example/live", { prev: ip }), _row("Z", "z", { active: false })]
        var ext = [_row("S", "http://s.example/new", { prev: ip }), _row("R", "http://r.example/live", { prev: ip }), _row("Z", "z")]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows),
                "S@http://s.example/new,R@http://r.example/live,Z@z")
        // The popup removed S: R once, in its own place.
        ext = [_row("R", "http://r.example/live", { prev: ip }), _row("Z", "z")]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows), "R@http://r.example/live,Z@z")
    }

    function test_merge_follows_a_heal_onto_an_address_another_row_holds() {
        // Kadi was also saved at its new address. The popup healed the old row
        // onto it with an edit pending here: the page dropped a station.
        var base = [_row("Kadi", "old", { uuid: "u1" }), _row("Zed", "z"), _row("Kadi new", "new")]
        var cur = [_row("Kadi", "old", { uuid: "u1" }), _row("Zed", "z", { active: false }), _row("Kadi new", "new")]
        var ext = [_row("Kadi", "new", { uuid: "u1", prev: "old" }), _row("Zed", "z"), _row("Kadi new", "new")]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows), "Kadi@new,Zed@z,Kadi new@new")
        // The second row removed here: the healed one still stays.
        cur = [_row("Kadi", "old", { uuid: "u1" }), _row("Zed", "z", { active: false })]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows), "Kadi@new,Zed@z")
    }

    function test_merge_follows_the_twin_the_popup_healed_not_the_other() {
        var base = [_row("T1", "h", { uuid: "u1" }), _row("T2", "h", { uuid: "u2", favicon: "l2" })]
        var cur = [_row("T1 mine", "h", { uuid: "u1" }), _row("T2", "h", { uuid: "u2", favicon: "l2" })]
        var ext = [_row("T1", "b", { uuid: "u1", prev: "h" }), _row("T2", "h", { uuid: "u2", favicon: "l2" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "T1 mine@b,T2@h")
        compare(m.rows[0].uuid, "u1")
        compare(m.rows[1].favicon, "l2")
    }

    function test_merge_drops_the_twin_the_popup_removed_not_the_other() {
        var base = [_row("T", "h"), _row("X", "x"), _row("T two", "h")]
        var cur = [_row("T", "h"), _row("X", "x"), _row("T two", "h", { active: false })]
        var ext = [_row("X", "x"), _row("T two", "h")]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "X@x,T two@h")
        compare(m.rows[1].active, false)
        // The first twin removed here: the second keeps its own changes.
        cur = [_row("X", "x"), _row("T two", "h")]
        ext = [_row("T", "h", { favicon: "lt" }), _row("X", "x"), _row("T two", "h", { favicon: "l2" })]
        m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "X@x,T two@h")
        compare(m.rows[1].favicon, "l2")
    }

    function test_merge_takes_another_station_the_popup_added_at_a_held_address() {
        var base = [_row("A", "h")]
        var cur = [_row("A", "h", { active: false })]
        var ext = [_row("A", "h"), _row("B", "h")]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows), "A@h,B@h")
    }

    function test_merge_tells_a_healed_twin_from_the_one_it_landed_on() {
        // The same station starred twice: the heal moves the first onto the
        // second's address while the page removes the second.
        var base = [_row("R", "x1", { uuid: "u", favicon: "mine" }), _row("R", "x2", { uuid: "u", active: false, favicon: "f2" })]
        var cur = [_row("R", "x1", { uuid: "u", favicon: "mine" })]
        var ext = [_row("R", "x2", { uuid: "u", prev: "x1", favicon: "mine" }), _row("R", "x2", { uuid: "u", active: false, favicon: "f2" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "R@x2")
        compare(m.rows[0].favicon, "mine")
        compare(m.rows[0].prev, "x1")
        compare(m.rows[0].active, undefined)
    }

    function test_merge_leaves_a_row_moved_here_onto_another_rows_address_alone() {
        var base = [_row("Alpha", "a"), _row("Beta", "b", { uuid: "ub" })]
        var cur = [_row("Alpha", "b"), _row("Beta", "b", { uuid: "ub" })]
        var ext = [_row("Alpha", "a"), _row("Beta", "bnew", { uuid: "ub", prev: "b" })]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows), "Alpha@b,Beta@bnew")
        // Renamed and dragged above its twin, then the other twin trashed in the popup.
        base = [_row("Kadi", "x"), _row("Kadi AAC", "x")]
        cur = [_row("Kadi AAC mine", "x"), _row("Kadi", "x")]
        ext = [_row("Kadi AAC", "x", { favicon: "l" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "Kadi AAC mine@x")
        compare(m.rows[0].favicon, "l")
    }

    function test_merge_gives_a_row_added_here_nothing_of_one_moved_away_here() {
        // B moved to y on this page, and a new Z took its old address: the
        // popup's logo for B is B's, not Z's.
        var base = [_row("B", "x")]
        var cur = [_row("B", "y"), _row("Z", "x")]
        var ext = [_row("B", "x", { favicon: "lb" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "B@y,Z@x")
        compare(m.rows[1].favicon, undefined, "the new row took the moved one's logo")
    }

    function test_merge_reads_an_empty_field_and_a_missing_one_alike() {
        // A starred row is saved with "prev": "", the page keeps none: the
        // heal's prev used to be taken for a change made here and dropped.
        var base = [_row("Beta", "edge", { prev: "" })]
        var cur = [_row("Beta mine", "edge")]
        var ext = [_row("Beta", "router", { prev: "edge" })]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "Beta mine@router")
        compare(m.rows[0].prev, "edge")
    }

    function test_merge_pairs_two_rows_on_one_address_in_their_order() {
        // One station saved twice: the popup's change to the first lands on
        // the first, and neither row goes.
        var base = [_row("T", "h"), _row("T two", "h")]
        var cur = [_row("T", "h"), _row("T two", "h", { active: false })]
        var ext = [_row("T", "h", { favicon: "l" }), _row("T two", "h")]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "T@h,T two@h")
        compare(m.rows[0].favicon, "l")
        compare(m.rows[1].active, false)
    }

    function test_merge_does_not_bring_back_a_moved_row_removed_here() {
        var base = [_row("A", "a"), _row("B", "b1")]
        var cur = [_row("A", "a")]
        var ext = [_row("A", "a"), _row("B", "b2", { prev: "b1" })]
        compare(_hosts(RL.mergeExternal(base, cur, ext, _norm).rows), "A@a")
    }

    function test_merge_takes_rows_added_on_either_side_once() {
        var base = [_row("A", "a")]
        var cur = [_row("A", "a"), _row("N", "n")]
        var ext = [_row("A", "a"), _row("P", "p"), _row("N", "n")]
        var m = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(m.rows), "A@a,N@n,P@p")
        verify(m.changed)
    }

    function test_the_popups_reorder_keeps_a_local_add_in_its_slot() {
        const base = [_row("A", "a"), _row("B", "b"), _row("C", "c")]
        const cur = [base[0], _row("New", "n"), base[1], base[2]]
        const ext = [base[2], base[0], base[1]]
        const merged = RL.mergeExternal(base, cur, ext, _norm)
        compare(_hosts(merged.rows), "C@c,New@n,A@a,B@b")
        verify(merged.changed)
    }

    function test_merge_follows_a_deletion_outside_and_reports_nothing_when_nothing_moved() {
        var base = [_row("A", "a"), _row("B", "b")]
        var cur = [_row("A", "a", { active: false }), _row("B", "b")]
        compare(_hosts(RL.mergeExternal(base, cur, [_row("A", "a")], _norm).rows), "A@a")
        var same = RL.mergeExternal(base, cur, base, _norm)
        compare(_hosts(same.rows), "A@a,B@b")
        verify(!same.changed)
    }

    function test_saved_rows_are_copies_the_model_does_not_follow() {
        savedModel.clear()
        savedModel.append({ name: "Alpha", hostname: "http://a.example/s", favicon: "", active: true })
        var rows = RL.savedRows(savedModel)
        rows[0].name = "changed"
        compare(savedModel.get(0).name, "Alpha")
        compare(RL.savedRows({ count: 0 }).length, 0)
    }

    // ── commitSlot ───────────────────────────────────────────────────────

    function test_commit_slot_translates_final_index_to_insert_before() {
        compare(RL.commitSlot(2, 5), 6)   // moved down: removal shift eats one
        compare(RL.commitSlot(5, 2), 2)   // moved up: they coincide
        compare(RL.commitSlot(3, 3), 3)   // no move (caller skips anyway)
        compare(RL.commitSlot(0, 1), 2)   // one step down from the top
        compare(RL.commitSlot(1, 0), 0)   // one step up to the top
    }

    // ── dragTarget ───────────────────────────────────────────────────────

    function test_drag_target_trusts_a_real_hit() {
        compare(RL.dragTarget(4, 300, 1000, 48, 2, 10), 4)
    }

    function test_drag_target_clamps_only_the_real_misses() {
        compare(RL.dragTarget(-1, -30, 1000, 48, 2, 10), 0)      // above the list
        compare(RL.dragTarget(-1, 995, 1000, 48, 2, 10), 9)      // below the list
        compare(RL.dragTarget(-1, 500, 1000, 48, 2, 10), 2)      // spacing gap: stay
    }
}

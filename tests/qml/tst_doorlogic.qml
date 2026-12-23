// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The field every saved row carries besides its address, prev, and the
// address cleaner it goes through. The settings pages' merge trusts prev to
// follow a moved station, so junk must never reach it.
import QtQuick
import QtTest

import "../../package/contents/ui/DoorLogic.js" as DL
import "../../package/contents/ui/PodcastLogic.js" as PodcastLogic

TestCase {
    name: "DoorLogic"

    function test_correct_the_retired_directory_record_on_its_original_mount_only() {
        const old = "b7da048a-bc9b-4493-afd8-172ff13c80e1"
        const live = "6675d9a2-382f-46c3-a894-ada62e688ddc"
        const saved = {name:"My holiday music", hostname:"https://icecast.walmradio.com:8443/christmas",
                       uuid:old, active:false, favicon:"https://art.example/my.png"}
        const other = Object.assign({}, saved, {hostname:saved.hostname + "2"})
        const own = Object.assign({}, saved, {uuid:"custom"})
        const rows = [other, saved, own]
        const text = JSON.stringify(rows)
        const result = DL.updatedDirectoryRecords(text)
        compare(JSON.parse(result), [other, Object.assign({}, saved, {uuid:live}), own])
        compare(DL.updatedDirectoryRecords(result), result)
        for (const raw of [" {", "null", "[]", "[null]", '[ {"active":false} ]'])
            compare(DL.updatedDirectoryRecords(raw), raw)
    }

    function test_entered_stream_addresses_keep_their_spelling() {
        const signed = "https://radio.example/live?key=a%2Bbc%3D&format=OGG"
        compare(DL.stationAddress("  " + signed + "  "), signed)
        compare(DL.stationAddress("http://localhost:8000/live"), "http://localhost:8000/live")
        compare(DL.stationAddress("https://bad host/live"), "")
        compare(DL.stationAddress("https://?name=FM"), "")
        compare(DL.stationAddress("file:///"), "")
        compare(DL.stationAddress(null), "")
    }

    // An address pasted without its scheme. Up to 2026.44 the dialog took
    // any text at all; a host still gets in, as the plain http most stream
    // servers speak.
    function test_a_host_pasted_without_its_scheme_is_taken_as_http_data() {
        return [
            {tag: "host, port and mount", typed: "radio.example.org:8000/live", kept: "http://radio.example.org:8000/live"},
            {tag: "host and file", typed: "stream.example.org/radio.mp3?key=a%2Bb", kept: "http://stream.example.org/radio.mp3?key=a%2Bb"},
            {tag: "host alone", typed: "radio.example.org", kept: "http://radio.example.org"},
            {tag: "spaces around it", typed: "  radio.example.org/live  ", kept: "http://radio.example.org/live"},
            {tag: "this machine", typed: "localhost:8000/live", kept: "http://localhost:8000/live"},
            {tag: "a machine at home", typed: "192.168.1.20:8000/stream", kept: "http://192.168.1.20:8000/stream"},
            {tag: "capitals as typed", typed: "Radio.Example.ORG/Live.AAC", kept: "http://Radio.Example.ORG/Live.AAC"},
            {tag: "an address inside the path", typed: "radio.example.org/go?to=https://other.example/x",
             kept: "http://radio.example.org/go?to=https://other.example/x"}
        ]
    }
    function test_a_host_pasted_without_its_scheme_is_taken_as_http(data) {
        compare(DL.stationAddress(data.typed), data.kept)
    }
    function test_text_that_is_no_address_is_still_refused_data() {
        return [
            {tag: "a word", typed: "radio"},
            {tag: "words", typed: "my radio"},
            {tag: "a space in the host", typed: "bad host.example/live"},
            {tag: "a space in the path", typed: "radio.example.org/my live"},
            {tag: "a port out of range", typed: "radio.example.org:99999/live"},
            {tag: "the same port with a scheme", typed: "http://radio.example.org:99999/live"},
            {tag: "a port that is no number", typed: "radio.example.org:port/live"},
            {tag: "the shape of another scheme", typed: "mailto:someone@example.org"},
            {tag: "a name and a password", typed: "user:secret@radio.example.org/live"},
            {tag: "a scheme with one slash", typed: "http:/radio.example.org/live"},
            {tag: "a scheme without its colon", typed: "https//radio.example.org/live"},
            {tag: "a scheme typed on another layout", typed: "https\u00d6--ogg.theradio.cc-live.ogg"},
            {tag: "a path on this machine", typed: "/home/listener/radio.m3u"},
            {tag: "a path on another system", typed: "C:\\Music\\radio.m3u"},
            {tag: "dots alone", typed: "..."},
            {tag: "an empty label", typed: "radio..example.org/live"},
            {tag: "blank", typed: "   "},
            {tag: "nothing", typed: ""}
        ]
    }
    function test_text_that_is_no_address_is_still_refused(data) {
        compare(DL.stationAddress(data.typed), "")
    }

    readonly property string edge: "https://le06.euddn.net/06c6e9fec40c/elmar.aac"
    readonly property string u1: "1ee96040-bfb6-4209-9ab8-14a26ff73ad0"

    function test_clean_addr_keeps_web_addresses_only() {
        compare(DL.cleanAddr("  https://a.example/x  "), "https://a.example/x");
        compare(DL.cleanAddr("HTTP://A.example/x"), "HTTP://A.example/x");
        compare(DL.cleanAddr("ftp://a.example/x"), "");
        compare(DL.cleanAddr("file:///home/me/song.mp3"), "");
        compare(DL.cleanAddr("javascript:alert(1)"), "");
        compare(DL.cleanAddr(""), "");
        compare(DL.cleanAddr(null), "");
        compare(DL.cleanAddr(undefined), "");
        compare(DL.cleanAddr(42), "");
        compare(DL.cleanAddr({}), "");
    }

    function test_clean_addr_draws_the_line_at_2048() {
        var head = "https://a.example/";
        var exact = head + new Array(2048 - head.length + 1).join("x");
        compare(exact.length, 2048);
        compare(DL.cleanAddr(exact), exact);
        compare(DL.cleanAddr(exact + "x"), "");
    }

    function test_normalize_fills_prev_and_keeps_the_rest() {
        var row = { "name": "Raadio Elmar", "hostname": edge, "uuid": u1, "active": true };
        var out = DL.normalize(row);
        compare(out.prev, "");
        compare(out.name, "Raadio Elmar");
        compare(out.uuid, u1);
        compare(out.active, true);
        verify(row.prev === undefined, "the row handed in was changed");
    }

    function test_normalize_drops_a_prev_that_is_the_saved_address() {
        var out = DL.normalize({ "hostname": edge, "prev": edge.replace("https://le06.euddn.net", "HTTP://LE06.EUDDN.NET") + "/" });
        compare(out.prev, "");
        const otherMount = edge.replace("elmar.aac", "ELMAR.AAC");
        compare(DL.normalize({ hostname: edge, prev: otherMount }).prev, otherMount);
        out = DL.normalize({ "hostname": edge, "prev": "https://le03.euddn.net/aa/elmar.aac" });
        compare(out.prev, "https://le03.euddn.net/aa/elmar.aac");
    }

    // ── the Edit dialog, against a list the popup wrote meanwhile ────────
    readonly property string router: "https://router.euddn.net/8103046e16/elmar.aac"

    function _r(name, host, extra) {
        var o = { "name": name, "hostname": host, "favicon": "", "active": true };
        for (var k in (extra || {})) o[k] = extra[k];
        return o;
    }

    function test_the_dialog_finds_its_row_where_it_was_opened() {
        var rows = [_r("A", "http://a.example/s"), _r("Elmar", edge), _r("C", "http://c.example/s")];
        compare(DL.editRowIndex(rows, 1, { "hostname": edge, "name": "Elmar" }), 1);
    }

    function test_the_dialog_follows_its_row_through_a_heal_and_a_removal() {
        // The heal moved it: its old address is prev now.
        var moved = [_r("A", "http://a.example/s"), _r("Elmar", router, { "prev": edge })];
        compare(DL.editRowIndex(moved, 1, { "hostname": edge, "name": "Elmar" }), 1);
        // A row above it went: it is one up.
        compare(DL.editRowIndex([_r("Elmar", edge), _r("C", "http://c.example/s")], 1, { "hostname": edge, "name": "Elmar" }), 0);
        // Both at once.
        compare(DL.editRowIndex([_r("Elmar", router, { "prev": edge })], 1, { "hostname": edge, "name": "Elmar" }), 0);
    }

    function test_the_dialog_prefers_its_own_row_and_an_address_over_a_history() {
        // The same station saved twice: the one the dialog was opened on.
        var twins = [_r("Elmar", edge), _r("B", "http://b.example/s"), _r("Elmar", edge)];
        compare(DL.editRowIndex(twins, 2, { "hostname": edge, "name": "Elmar" }), 2);
        compare(DL.editRowIndex(twins, 0, { "hostname": edge, "name": "Elmar" }), 0);
        // Another row that left this address behind is not this row.
        var other = [_r("X", router, { "prev": edge }), _r("Elmar", edge)];
        compare(DL.editRowIndex(other, 0, { "hostname": edge, "name": "Elmar" }), 1);
    }

    function test_the_dialog_finds_a_row_whatever_address_was_typed() {
        // The Add dialog takes any address, and such a row used to come back
        // twice from every Edit: the old one kept, the edited one appended.
        var rows = [_r("Kadi", "kadi.example/stream"), _r("Cam", "rtsp://cam.example/live")];
        compare(DL.editRowIndex(rows, 0, { "hostname": "kadi.example/stream", "name": "Kadi" }), 0);
        compare(DL.editRowIndex(rows, 1, { "hostname": "rtsp://cam.example/live", "name": "Cam" }), 1);
    }

    function test_the_dialog_knows_its_twin_by_the_name_it_opened_with() {
        // Two rows on one address and the heal moved the one being edited:
        // the other one, still at the address, is not it.
        var healed = [_r("T", "http://b.example/s", { "prev": "http://h.example/s" }), _r("T two", "http://h.example/s")];
        compare(DL.editRowIndex(healed, 0, { "hostname": "http://h.example/s", "name": "T" }), 0);
        // A row above went: the second twin is one up, not the first.
        var shifted = [_r("T", "http://h.example/s"), _r("T two", "http://h.example/s")];
        compare(DL.editRowIndex(shifted, 2, { "hostname": "http://h.example/s", "name": "T two" }), 1);
    }

    function test_the_dialog_never_lands_on_another_station_at_its_address() {
        // The row being edited was removed in the popup; another station on
        // the same address is not it, and the edit comes back as a row of its own.
        var rows = [_r("Other", "http://h.example/s"), _r("C", "http://c.example/s")];
        compare(DL.editRowIndex(rows, 0, { "hostname": "http://h.example/s", "name": "Mine" }), -1);
        compare(DL.editRowIndex([_r("Other", "http://b.example/s", { "prev": "http://h.example/s" })], 0,
                                { "hostname": "http://h.example/s", "name": "Mine" }), -1);
    }

    function test_the_dialog_finds_nothing_where_its_row_is_gone() {
        compare(DL.editRowIndex([_r("A", "http://a.example/s")], 1, { "hostname": edge, "name": "Elmar" }), -1);
        compare(DL.editRowIndex([], 0, { "hostname": edge, "name": "Elmar" }), -1);
        compare(DL.editRowIndex(null, 0, { "hostname": edge, "name": "Elmar" }), -1);
        compare(DL.editRowIndex([_r("A", "")], 0, { "hostname": "", "name": "A" }), -1);
        compare(DL.editRowIndex([_r("A", "x")], 0, null), -1);
    }

    function test_a_rename_after_a_heal_keeps_what_the_popup_wrote() {
        // Measured on the page on 2026-11-02: the OK of a rename put the
        // station back on the edge the heal had moved it off, dropped prev
        // and the uuid, and lost the logo the popup had found meanwhile.
        var live = _r("Elmar", router, { "prev": edge, "uuid": u1, "favicon": "https://e.example/l.png" });
        var opened = { "name": "Elmar", "hostname": edge, "favicon": "", "active": true };
        var shown = { "name": "Raadio Elmar", "hostname": edge, "favicon": "", "active": true };
        var out = DL.editedRow(live, opened, shown, shown);
        compare(out.name, "Raadio Elmar");
        compare(out.hostname, router);
        compare(out.prev, edge);
        compare(out.uuid, u1);
        compare(out.favicon, "https://e.example/l.png");
        compare(out.active, true);
        compare(live.name, "Elmar", "the live row was changed");
    }

    function test_an_address_the_listener_changed_starts_without_history() {
        var live = _r("Elmar", router, { "prev": edge, "uuid": u1 });
        var opened = { "name": "Elmar", "hostname": edge, "favicon": "", "active": true };
        // Another station on another domain: the uuid goes with the history.
        var shown = { "name": "Elmar", "hostname": "http://other.example/live ", "favicon": "", "active": true };
        var clean = { "name": "Elmar", "hostname": "http://other.example/live", "favicon": "", "active": true };
        var out = DL.editedRow(live, opened, shown, clean);
        compare(out.hostname, "http://other.example/live");
        compare(out.prev, "");
        compare(out.uuid, "");
        // Another mount of the station's own domain, same name: the uuid stays.
        shown = { "name": "Elmar", "hostname": "https://le03.euddn.net/aa/elmar.aac", "favicon": "", "active": true };
        out = DL.editedRow(live, opened, shown, shown);
        compare(out.hostname, "https://le03.euddn.net/aa/elmar.aac");
        compare(out.prev, "");
        compare(out.uuid, u1);
    }

    function test_editing_a_case_sensitive_channel_drops_its_old_directory_record() {
        const base = "https://stream.zeno.fm/"
        for (const [before, after] of [["Live", "live"], ["play?id=A", "play?id=a"]]) {
            const old = _r("Channel A", base + before, {uuid: u1, prev: edge})
            const changed = _r("Channel B", base + after)
            const result = DL.editedRow(old, old, changed, changed)
            compare(result.uuid, "", before)
            compare(result.prev, "", before)
            compare(result.hostname, base + after)
        }
    }

    function test_each_field_the_listener_touched_is_theirs() {
        var live = _r("Elmar", edge, { "favicon": "https://e.example/l.png" });
        var opened = { "name": "Elmar", "hostname": edge, "favicon": "https://e.example/l.png", "active": true };
        var shown = { "name": "Elmar", "hostname": edge, "favicon": "e.example/new.png", "active": false };
        var clean = { "name": "Elmar", "hostname": edge, "favicon": "https://e.example/new.png", "active": false };
        var out = DL.editedRow(live, opened, shown, clean);
        compare(out.favicon, "https://e.example/new.png");
        compare(out.active, false);
        // A name field emptied takes what the page makes of it.
        shown = { "name": "", "hostname": edge, "favicon": "https://e.example/l.png", "active": true };
        clean = { "name": edge, "hostname": edge, "favicon": "https://e.example/l.png", "active": true };
        compare(DL.editedRow(live, opened, shown, clean).name, edge);
    }

    function test_editing_an_ip_port_ends_the_old_directory_identity() {
        for (const host of ["1.2.3.4", "[2001:db8::1]"]) {
            var old = _r("Radio", "http://" + host + ":8000/live", {uuid: u1});
            var changed = _r("Radio", "http://" + host + ":9000/live");
            compare(DL.editedRow(old, old, changed, changed).uuid, "");
            changed.hostname = "http://" + host + ":8000/new";
            compare(DL.editedRow(old, old, changed, changed).uuid, u1);
        }
    }

    function test_normalize_refuses_what_is_not_a_web_address() {
        var out = DL.normalize({ "hostname": edge, "prev": "javascript:alert(1)" });
        compare(out.prev, "");
        out = DL.normalize({ "hostname": edge, "prev": ["x"] });
        compare(out.prev, "");
        compare(DL.normalize(null), null);
        compare(DL.normalize("x"), "x");
    }

    // ── a station file picked in the Import dialog ───────────────────────
    // The Stations page used to empty its list before it had looked at the
    // file, so a wrong pick cost the listener every station.
    readonly property var exported: [
        { "active": true, "country": "Estonia", "favicon": "https://e.example/l.png",
          "hostname": router, "name": "Raadio Elmar" },
        { "active": false, "favicon": "", "hostname": "http://b.example/s", "name": "Beta", "uuid": u1 },
        { "active": true, "bitrate": 900, "codec": "flac", "favicon": "",
          "hostname": "https://f.example/flac", "name": "Mast FLAC", "uuid": "",
          "prev": "https://old.example/flac" }
    ]

    // One row as text with its keys in order, so a failure names the field.
    function _flat(row) {
        if (row === null || typeof row !== "object") return String(row);
        var keys = Object.keys(row).sort(), out = [];
        for (var i = 0; i < keys.length; i++) out.push(keys[i] + "=" + JSON.stringify(row[keys[i]]));
        return out.join(" ");
    }
    function _names(rows) {
        if (!Array.isArray(rows)) return String(rows);
        return rows.map(function(r) { return r.name; }).join(",");
    }

    function test_a_file_that_is_no_list_gives_no_rows() {
        compare(DL.importedRows({}), null, "an object root");
        compare(DL.importedRows({ "stations": exported }), null, "a list wrapped in an object");
        compare(DL.importedRows([]), null, "an empty array");
        compare(DL.importedRows("http://a.example/s"), null, "a JSON string");
        compare(DL.importedRows(42), null);
        compare(DL.importedRows(true), null);
        compare(DL.importedRows(null), null);
        compare(DL.importedRows(undefined), null);
    }

    function test_another_programs_array_gives_no_rows() {
        compare(DL.importedRows([{ "title": "Jazz", "url": "http://a.example/s" }, { "id": 1 }]), null,
                "objects with no hostname");
        compare(DL.importedRows([1, 2, 3]), null);
        compare(DL.importedRows(["http://a.example/s"]), null, "bare strings");
        compare(DL.importedRows([[{ "name": "A", "hostname": "http://a.example/s" }]]), null,
                "a list inside a list");
        compare(DL.importedRows([null, null]), null);
    }

    function test_rows_that_are_no_station_are_left_out() {
        var a = { "name": "A", "hostname": "http://a.example/s" };
        var b = { "name": "B", "hostname": "http://b.example/s" };
        var c = { "name": "C", "hostname": "http://c.example/s" };
        var rows = DL.importedRows([a, null, b, 7, "x", ["y"], { "name": "no address" },
                                    { "name": "empty", "hostname": "" }, { "name": "blank", "hostname": "   " },
                                    { "name": "number", "hostname": 42 }, { "name": "object", "hostname": {} },
                                    { "name": "null", "hostname": null }, c]);
        compare(_names(rows), "A,B,C");
    }

    function test_the_import_can_say_how_many_rows_it_left_out() {
        var a = { "name": "A", "hostname": "http://a.example/s" };
        var whole = [a, a, a];
        compare(DL.importLeftOut(whole, DL.importedRows(whole)), 0);
        var holed = [a, null, { "name": "no address" }, a, 7];
        compare(DL.importLeftOut(holed, DL.importedRows(holed)), 3);
        // Past the cap the rows are stations too, and they are still not in the list.
        var many = [];
        for (var i = 0; i < DL.IMPORT_ROWS + 4; i++) many.push(a);
        compare(DL.importLeftOut(many, DL.importedRows(many)), 4);
        // A file that was refused has nothing to count.
        compare(DL.importLeftOut([null], DL.importedRows([null])), 0);
        compare(DL.importLeftOut({}, null), 0);
        compare(DL.importLeftOut(undefined, undefined), 0);
        compare(DL.importLeftOut([a], [a, a]), 0);
    }

    function test_the_widgets_own_export_comes_back_whole() {
        var file = JSON.parse(JSON.stringify(exported));
        var rows = DL.importedRows(file);
        verify(Array.isArray(rows), "the widget's own export was refused");
        compare(rows.length, exported.length);
        for (var i = 0; i < exported.length; i++)
            compare(_flat(rows[i]), _flat(exported[i]), "row " + i);
        compare(rows[2].codec, "flac");
        compare(rows[2].bitrate, 900);
        compare(JSON.stringify(file), JSON.stringify(exported), "the parsed file was changed");
        verify(rows[0] !== file[0], "a row of the file was handed back as it was");
    }

    function test_a_plain_row_gets_its_four_fields_and_no_more() {
        var rows = DL.importedRows([{ "hostname": "http://a.example/s", "junk": 1, "objectName": "x",
                                      "homepage": "http://a.example/" }]);
        compare(_flat(rows[0]), _flat({ "name": "http://a.example/s", "hostname": "http://a.example/s",
                                        "favicon": "", "active": true }));
        // A name that is no text is no name.
        rows = DL.importedRows([{ "hostname": "http://a.example/s", "name": { "en": "A" } }]);
        compare(_names(rows), "http://a.example/s");
        rows = DL.importedRows([{ "hostname": "http://a.example/s", "name": 1337 }]);
        compare(_names(rows), "1337");
    }

    function test_every_field_arrives_as_the_list_keeps_it() {
        var host = "http://a.example/s";
        function one(extra) {
            var o = { "name": "A", "hostname": host };
            for (var k in extra) o[k] = extra[k];
            var rows = DL.importedRows([o]);
            return (rows && rows[0]) || {};
        }
        compare(one({}).active, true, "a row that does not say is shown");
        compare(one({ "active": false }).active, false);
        compare(one({ "active": "false" }).active, false);
        compare(one({ "active": 0 }).active, false);
        compare(one({ "active": true }).active, true);
        compare(one({ "favicon": "https://a.example/l.png" }).favicon, "https://a.example/l.png");
        compare(one({ "favicon": "file:///etc/passwd" }).favicon, "");
        compare(one({ "favicon": "http://192.168.1.1/l.png" }).favicon, "", "a logo on the listener's own network");
        compare(one({ "favicon": null }).favicon, "");
        compare(one({ "codec": "FLAC" }).codec, "flac");
        compare(one({ "codec": null }).codec, "");
        compare(one({ "bitrate": "128" }).bitrate, 128);
        compare(one({ "bitrate": 128.9 }).bitrate, 128);
        compare(one({ "bitrate": -5 }).bitrate, 0);
        compare(one({ "bitrate": "fast" }).bitrate, 0);
        compare(one({ "bitrate": null }).bitrate, 0);
        compare(one({ "country": 372 }).country, "372");
        compare(one({ "uuid": u1 }).uuid, u1);
        compare(one({ "prev": "https://old.example/s" }).prev, "https://old.example/s");
        verify(one({ "prev": "javascript:alert(1)" }).prev === undefined, "junk reached prev");
        verify(one({ "prev": host + "/" }).prev === undefined, "prev names the row's own address");
        verify(one({}).codec === undefined && one({}).bitrate === undefined && one({}).country === undefined
               && one({}).uuid === undefined, "a field the file never had was made up");
    }

    function test_five_hundred_rows_are_the_most_a_file_gives() {
        var file = [];
        for (var i = 0; i < 500; i++) file.push({ "name": "S" + i, "hostname": "http://s.example/" + i });
        var rows = DL.importedRows(file);
        compare(rows.length, 500);
        compare(rows[0].name, "S0");
        compare(rows[499].name, "S499");
        file.push({ "name": "S500", "hostname": "http://s.example/500" });
        rows = DL.importedRows(file);
        compare(rows.length, 500);
        compare(rows[499].name, "S499", "the file's order was not kept");
    }

    function test_descriptive_fields_are_cut_at_five_hundred_characters() {
        var big = new Array(10001).join("n");
        var rows = DL.importedRows([{ "name": big, "hostname": "http://a.example/s",
                                      "country": big, "uuid": big, "codec": big.toUpperCase(),
                                      "favicon": "https://a.example/" + big }]);
        compare(_names(rows).length, 500);
        compare(rows[0].hostname, "http://a.example/s");
        compare(rows[0].country.length, 500);
        compare(rows[0].uuid.length, 500);
        compare(rows[0].codec, new Array(17).join("n"));
        compare(rows[0].favicon.length, 500);
        var exact = new Array(501).join("n");
        compare(_names(DL.importedRows([{ "name": exact, "hostname": "http://a.example/s" }])), exact);
    }

    function test_removal_tracks_the_ordered_row_among_shared_streams() {
        var rows = [{name: "Hidden", hostname: "s", active: false},
                    {name: "A", hostname: "s", active: true},
                    {name: "B", hostname: "s", active: true}];
        compare(DL.removal(rows, 0, "A", "s", 1, "s"), {index: 1, survivor: 0, ordered: false});
        compare(DL.removal(rows, 1, "B", "s", 1, "s"), {index: 2, survivor: -1, ordered: true});
        compare(DL.removal(rows, 0, "B", "s", 0, "s"), {index: 2, survivor: 0, ordered: false});
        compare(DL.removal(rows, 1, "Missing", "s", 0, "s"), null);
        rows[2].name = "A";
        compare(DL.removal(rows, 9, "A", "s", 1, "s"), null);
        compare(DL.removal(rows, 0, "A", "s", 1, "s"), {index: 1, survivor: 0, ordered: false});
    }

    // A row button's text carries the station's name for a screen reader, and
    // Qt takes "&x" in such a text for Alt+X.
    function test_a_name_goes_into_an_action_without_a_shortcut() {
        compare(DL.inActionText("R&B Hits"), "R&\u200BB Hits")
        compare(DL.inActionText("A && B"), "A &\u200B&\u200B B")
        compare(DL.inActionText("Jazz"), "Jazz")
    }

    function test_why_the_dialog_does_not_offer_ok_data() {
        const rows = [{name: "Alpha", hostname: "http://a.example/s"},
                      {name: "Moved", hostname: "http://m.example/new", prev: "http://m.example/old"}]
        const twins = [{name: "One", hostname: "http://a.example/s"}, {name: "Two", hostname: "http://a.example/s"}]
        const add = (tag, name, typed, why) => ({tag: tag, name: name, typed: typed, rows: rows,
                                                 editing: -1, opened: "", why: why})
        const edit = (tag, typed, editing, opened, why, list) => ({tag: tag, name: "Alpha", typed: typed,
                                                                 rows: list || rows, editing: editing,
                                                                 opened: opened, why: why})
        return [
            add("nothing typed yet", "", "", "name"),
            add("no address yet", "Jazz", "  ", "noaddress"),
            add("a wrong address comes before the missing name", "", "radio", "badaddress"),
            add("already listed", "Jazz", "http://a.example/s", "listed"),
            add("the same stream spelled another way", "Jazz", "HTTPS://A.EXAMPLE/s/", "listed"),
            add("where a moved station used to be", "Jazz", "http://m.example/old", "listed"),
            add("a new one", "Jazz", "radio.example:8000/live", ""),
            add("a new one without a name", "  ", "http://n.example/s", "name"),
            edit("an edit keeps its own address", "http://a.example/s", 0, "http://a.example/s", ""),
            edit("an edit onto another row", "http://m.example/new", 0, "http://a.example/s", "listed"),
            edit("a row keeps an address it shares", "http://a.example/s", 1, "http://a.example/s", "", twins),
            edit("the edited row was removed meanwhile", "http://a.example/s", -1, "http://a.example/s", "")
        ]
    }
    function test_why_the_dialog_does_not_offer_ok(data) {
        compare(DL.formProblem(data.name, data.typed, data.rows, data.editing, data.opened), data.why)
    }

    // The words of a command as the shell takes them apart: '...' and \'.
    function words(shell) {
        const out = []
        const word = /((?:'[^']*'|\\')+)/g
        let m
        while ((m = word.exec(shell)) !== null)
            out.push(m[1].replace(/'([^']*)'|\\'/g, (all, quoted) => quoted === undefined ? "'" : quoted))
        return out
    }
    function bytes(text) {
        let total = 0
        for (const c of text) {
            const code = c.codePointAt(0)
            total += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4
        }
        return total
    }

    // One command reaches the shell as one argument, which holds 128 KiB.
    function test_a_long_export_is_cut_into_commands_the_shell_takes() {
        const text = "[\"Радио Sam's \\\\ Ω\\n\"]".repeat(9000) + "x" + "🎵".repeat(70000)
        const commands = DL.exportCommands(text, "/home/me/Sam's.arp", PodcastLogic.shQuote, 7)
        const tmp = PodcastLogic.shQuote("/home/me/Sam's.arp.tmp")
        const file = PodcastLogic.shQuote("/home/me/Sam's.arp")
        verify(commands.length > 4, "one command only")
        compare(commands[0], ": EXPORT 7.0; : > " + tmp)
        compare(commands[commands.length - 1], ": EXPORT 7." + (commands.length - 1)
                + "; mv " + tmp + " " + file + " && cat " + file)
        let written = ""
        for (let i = 1; i < commands.length - 1; i++) {
            const cmd = commands[i]
            // Numbered, because the shell runs one command once while it is connected.
            const head = ": EXPORT 7." + i + "; printf %s "
            verify(cmd.startsWith(head) && cmd.endsWith(" >> " + tmp), cmd.slice(0, 40))
            verify(bytes(cmd) < 131072, "a command of " + bytes(cmd) + " bytes")
            for (const word of words(cmd.slice(head.length, cmd.length - tmp.length - 4))) {
                verify(!/^[\uDC00-\uDFFF]|[\uD800-\uDBFF]$/.test(word), "a character cut in two")
                written += word
            }
        }
        compare(written.length, text.length)
        verify(written === text, "the file would differ from the list")
    }
}

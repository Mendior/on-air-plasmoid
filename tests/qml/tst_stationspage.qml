// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The Stations settings page against a stand-in plasmoid, watched the way the
// settings dialog watches it. plasmoidviewer's dialog (plasma-sdk 6.7) lights
// Apply on every cfg_*Changed signal and on configurationChanged, whatever the
// value, and copies the cfg_ keys back before it calls the page's saveConfig();
// the Plasma 6.7 desktop dialog compares values first and copies the keys back
// after saveConfig(). The page must look unchanged to both when the popup
// changes the list underneath it, and a save through either must still write
// what the page holds and nothing stale.
import QtQuick
import QtTest
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami
import Qt.labs.platform as Labs

import "../../package/contents/ui/PathLogic.js" as PathLogic
import "../../package/contents/ui/PodcastLogic.js" as PodcastLogic

TestCase {
    id: tc
    name: "StationsPage"
    when: windowShown
    width: 800
    height: 600
    visible: true

    readonly property string two: JSON.stringify([
        { name: "Alpha", hostname: "http://a.example/s", favicon: "", active: true },
        { name: "Beta", hostname: "http://b.example/s", favicon: "", active: true }])

    readonly property string three: JSON.stringify([
        { name: "Alpha", hostname: "http://a.example/s", favicon: "", active: true },
        { name: "Beta", hostname: "http://b.example/edge", favicon: "", active: true,
          uuid: "1ee96040-bfb6-4209-9ab8-14a26ff73ad0" },
        { name: "Gamma", hostname: "http://g.example/s", favicon: "", active: true }])

    // What the popup writes when a heal moves a station: new hostname, the
    // old one kept as prev.
    function moved(json, from, to) {
        var list = JSON.parse(json)
        for (var i = 0; i < list.length; i++)
            if (list[i].hostname === from) { list[i].hostname = to; list[i].prev = from }
        return JSON.stringify(list)
    }
    function hosts(page) {
        return page.getServersArray().map(function(s) { return s.name + "@" + s.hostname }).join(",")
    }

    // What the popup writes while the page is open: its logo backfill.
    function withLogo(json, host, logo) {
        var list = JSON.parse(json)
        for (var i = 0; i < list.length; i++)
            if (list[i].hostname === host) list[i].favicon = logo
        return JSON.stringify(list)
    }

    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: ""
            property real speedfactor: 1
            property int writes: 0
            function writeConfig() { writes++ }
        }
    }
    // The page's labels call i18n(); qmltestrunner has no KLocalizedContext.
    function i18n(s) {
        var out = s
        for (var i = 1; i < arguments.length; i++)
            out = out.replace("%" + i, arguments[i])
        return out
    }
    function i18np(one, many, n) {
        return (n === 1 ? one : many).replace("%1", n)
    }

    // The dialog's side of the contract, as far as a page can see it.
    property int dirty: 0
    function watch(page) {
        tc.dirty = 0
        var sig = page["cfg_serversChanged"]
        if (sig) sig.connect(function() { tc.dirty++ })
        if (page.configurationChanged) page.configurationChanged.connect(function() { tc.dirty++ })
    }
    // plasmoidviewer: cfg_ keys first, then the page's own save.
    function saveCfgFirst(page) {
        if ("cfg_servers" in page) plasmoid.configuration.servers = page.cfg_servers
        plasmoid.configuration.writeConfig()
        if (page.hasOwnProperty("saveConfig")) page.saveConfig()
    }
    // The Plasma 6.7 desktop: the page's own save first, then the cfg_ keys.
    function savePageFirst(page) {
        if (page.saveConfig) page.saveConfig()
        if ("cfg_servers" in page) plasmoid.configuration.servers = page.cfg_servers
        plasmoid.configuration.writeConfig()
    }

    function open(json) {
        plasmoid.configuration.servers = json
        var c = Qt.createComponent(Qt.resolvedUrl("../../package/contents/ui/config/configGeneral.qml"))
        compare(c.status, Component.Ready, c.errorString())
        // Like the dialog: every stored key offered as a cfg_ property, which
        // the page may or may not declare (an undeclared one only warns).
        var page = c.createObject(tc, { cfg_servers: json })
        verify(page !== null)
        watch(page)
        return page
    }

    function names(page) {
        return page.getServersArray().map(function(s) { return s.name + (s.favicon ? "+logo" : "") }).join(",")
    }

    function test_save_after_popup_reorder_data() {
        return [{ tag: "rename only", ownOrder: false }, { tag: "own reorder", ownOrder: true }]
    }

    function test_save_after_popup_reorder(data) {
        var page = open(three)
        page.view.model.setProperty(0, "name", "Renamed")
        if (data.ownOrder) page.view.model.move(1, 0, 1)
        page._edited()
        var rows = JSON.parse(three)
        plasmoid.configuration.servers = JSON.stringify([rows[0], rows[2], rows[1]])
        savePageFirst(page)
        var saved = JSON.parse(plasmoid.configuration.servers).map(row => row.name).join(",")
        page.destroy()
        compare(saved, data.ownOrder ? "Beta,Renamed,Gamma" : "Renamed,Gamma,Beta")
    }

    // The list holds an entry that is no station, and the popup saves a logo
    // while the page is open, with and without edits of the page's own.
    function test_a_logo_lands_beside_an_entry_that_is_no_station_data() {
        // The text comes last: without the filter that one takes this test's process down too.
        return [{ tag: "null", entry: null }, { tag: "null, page edited", entry: null, edited: true },
                { tag: "a text, page edited", entry: "x", edited: true }, { tag: "a text", entry: "x" }]
    }
    function test_a_logo_lands_beside_an_entry_that_is_no_station(data) {
        const odd = json => JSON.stringify(JSON.parse(json).concat([data.entry]))
        var page = open(two)
        if (data.edited) { page.view.model.setProperty(1, "name", "Renamed"); page._edited() }
        plasmoid.configuration.servers = odd(withLogo(two, "http://a.example/s", "logo.png"))
        var shown = names(page)
        page.destroy()
        compare(shown, data.edited ? "Alpha+logo,Renamed" : "Alpha+logo,Beta")
    }

    function test_station_address_data() {
        return [
            { tag: "mistyped Vorbis", url: "httpsÖ--ogg.theradio.cc-", ok: false },
            { tag: "missing host", url: "https:///stream", ok: false },
            { tag: "bad port", url: "https://radio.example:99999/live", ok: false },
            { tag: "web", url: "https://ogg.theradio.cc/", ok: true },
            { tag: "host pasted without its scheme", url: "radio.example:8000/live", ok: true,
              kept: "http://radio.example:8000/live" },
            { tag: "IP and port", url: "http://[::1]:8000/live", ok: true },
            { tag: "other transport", url: "rtsp://radio.example/live", ok: true },
            { tag: "local file", url: "file:///tmp/saved-radio.ogg", ok: true }
        ]
    }

    function test_station_address(data) {
        var page = open(three)
        page.addServer()
        var dialog = Array.from(page.contentData).find(o => o && o.updateOkEnabled !== undefined)
        tryVerify(() => dialog.opened)
        var queue = [dialog.contentItem], address
        while (queue.length && !address) {
            var item = queue.shift()
            if (item.selectAll !== undefined && item.Kirigami.FormData.label === "URL:") address = item
            else queue.push(...Array.from(item.children))
        }
        verify(address !== undefined)
        field(dialog, "Name:").text = "Some station"
        address.text = data.url
        var allowed = dialog.standardButton(Controls.Dialog.Ok).enabled
        // A programmatic acceptance must obey the same rule as the button.
        dialog.accept()
        savePageFirst(page)
        var kept = data.kept || data.url
        var saved = JSON.parse(plasmoid.configuration.servers).some(row => row.hostname === kept)
        page.destroy()
        compare(allowed, data.ok)
        compare(saved, data.ok)
    }

    function test_adding_a_hidden_search_result_restores_the_saved_station_data() {
        return [{ tag: "hidden", active: false }, { tag: "already active", active: true }]
    }

    function openSearch(rows) {
        plasmoid.configuration.servers = JSON.stringify(rows)
        var c = Qt.createComponent(Qt.resolvedUrl("../../package/contents/ui/config/configSearch.qml"))
        compare(c.status, Component.Ready, c.errorString())
        const silent = function() {
            return { open: function() {}, setRequestHeader: function() {}, send: function() {}, abort: function() {} }
        }
        var page = createTemporaryObject(c, tc, { width: tc.width, height: tc.height,
            makeRequest: silent, makeCheckRequest: silent
        })
        verify(page)
        watch(page)
        failOnWarning(/configSearch\.qml.*(?:TypeError|Unable to assign)/)
        return page
    }

    function test_search_result_audio_labels_data() {
        return [
            { tag: "MP3", codec: "MP3", rate: 128, width: 580 },
            { tag: "high bitrate FLAC", codec: "FLAC", rate: 6776, width: 960 },
            { tag: "only codec", codec: "AAC+", rate: 0, width: 580 },
            { tag: "only bitrate", codec: "UNKNOWN", rate: 320, width: 580 },
            { tag: "no audio details", codec: "", rate: undefined, width: 580 }
        ]
    }

    function test_search_result_audio_labels(data) {
        const page = openSearch([])
        page.parent = tc.Window.window.contentItem
        page.width = data.width
        page._appendRow({name: "Example FM", stationuuid: "example", codec: data.codec,
                         bitrate: data.rate, url_resolved: "https://example.org/fm"})
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        const row = page.view.itemAtIndex(0)
        const items = [row], chips = []
        while (items.length) {
            const item = items.pop()
            if (item instanceof Kirigami.Chip) chips.push(item)
            else items.push(...Array.from(item.children))
        }
        compare(chips.length, 2)
        const displayed = chips.filter(chip => chip.visible)
        const expected = []
        if (data.codec && data.codec !== "UNKNOWN") expected.push(data.codec)
        if (data.rate) expected.push(data.rate + " kBit/s")
        compare(displayed.length, expected.length)
        compare(displayed.map(chip => chip.text).sort(), expected.sort())
        for (const chip of displayed)
            tryVerify(() => chip.labelItem.width > 0 && !chip.labelItem.truncated,
                      1000, "The full " + chip.text + " should be readable in the station row")
    }

    function test_search_and_add_keep_the_channel_logo_data() {
        return [
            {tag: "Kuld", name: "Elmari Kuld", mount: "elmarikuld.aac",
             old: "https://elmar.pleier.ee/favicons/elmar/apple-touch-icon.png",
             logo: "https://assets.radioplayer.org/233/233134/600/600/mbklfmyd.png"},
            {tag: "Ballaadid", name: "Elmari ballaadid", mount: "EB_elmariballaadid.aac", old: "",
             logo: "https://assets.radioplayer.org/233/233208/600/600/mdhdt9u3.png"}
        ]
    }

    function test_search_and_add_keep_the_channel_logo(data) {
        const page = openSearch([])
        const url = "https://le11.euddn.net/" + "a".repeat(352) + "/" + data.mount
        page._appendRow({name: data.name, stationuuid: data.tag, url_resolved: url, favicon: data.old})
        compare(page.view.model.get(0).favicon, data.logo)
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        findChild(page.view.itemAtIndex(0), "addStationButton").clicked()
        page.saveConfig()
        compare(JSON.parse(plasmoid.configuration.servers)[0].favicon, data.logo)
    }

    function test_adding_a_hidden_search_result_restores_the_saved_station(data) {
        var src = { name: "My station", hostname: "https://saved.example/stream",
                    favicon: "", uuid: "radio-id", active: data.active }
        var other = { name: "Another station", hostname: "https://other.example/live",
                      favicon: "", uuid: "other-id", active: false }
        var page = openSearch([other, src])
        page._appendRow({ name: "Directory name", stationuuid: "radio-id", country: "FI",
                          url_resolved: "https://other.example/live", codec: "MP3", bitrate: 128, lastcheckok: 1 })
        tryVerify(function() { return page.view.itemAtIndex(0) !== null })
        var button = findChild(page.view.itemAtIndex(0), "addStationButton")
        verify(button && button.enabled)
        button.clicked()
        compare(page.getServersArray().length, 2)
        compare(page.getServersArray()[0].active, false)
        compare(page.getServersArray()[1].active, true)
        compare(dirty, data.active ? 0 : 1)
        page.saveConfig()
        var saved = JSON.parse(plasmoid.configuration.servers)[1]
        compare(saved.active, true)
        compare(saved.hostname, src.hostname)
        compare(saved.name, src.name)
    }

    function test_a_list_taken_over_from_the_popup_leaves_the_page_unchanged() {
        // Seen on the bench: the popup gave three stations their logos while
        // the page was open, Apply lit up, and leaving the page asked "Apply
        // Settings?" with nothing changed here.
        var page = open(two)
        plasmoid.configuration.servers = withLogo(two, "http://a.example/s", "https://a.example/l.png")
        compare(names(page), "Alpha+logo,Beta", "the page shows what the popup wrote")
        compare(dirty, 0, "a list taken over from the popup reads as an edit")
        page.destroy()
    }

    // The reason the page follows the popup at all: OK with nothing edited
    // must not write the page's older copy over what the popup just saved.
    function test_ok_without_an_edit_leaves_the_popups_list_alone() {
        var saves = [saveCfgFirst, savePageFirst]
        for (var k = 0; k < saves.length; k++) {
            var page = open(two)
            var popup = withLogo(two, "http://b.example/s", "https://b.example/l.png")
            plasmoid.configuration.servers = popup
            saves[k](page)
            compare(plasmoid.configuration.servers, popup, "shell " + k + " saved an older list")
            compare(dirty, 0)
            page.destroy()
        }
    }

    function test_an_edit_lights_apply_and_is_what_gets_saved() {
        var saves = [saveCfgFirst, savePageFirst]
        for (var k = 0; k < saves.length; k++) {
            var page = open(two)
            // What the row's Hide action does.
            page.view.model.setProperty(1, "active", false)
            page._edited()
            verify(dirty > 0, "shell " + k + ": an edit went unannounced")
            saves[k](page)
            var saved = JSON.parse(plasmoid.configuration.servers)
            compare(saved.length, 2)
            compare(saved[1].active, false, "shell " + k + " lost the edit")
            page.destroy()
        }
    }

    // Read in appletsrc on the bench (2026-09-23): one Hide and Apply wrote
    // "objectName":"" into all twenty stations. get() hands back the row's
    // QObject wrapper, and JSON.stringify took its objectName along.
    function test_a_saved_station_carries_its_own_fields_and_nothing_else() {
        var saves = [saveCfgFirst, savePageFirst]
        for (var k = 0; k < saves.length; k++) {
            var page = open(two)
            page.view.model.setProperty(1, "active", false)
            page._edited()
            saves[k](page)
            var saved = JSON.parse(plasmoid.configuration.servers)
            for (var i = 0; i < saved.length; i++)
                compare(Object.keys(saved[i]).sort().join(","), "active,favicon,hostname,name",
                        "shell " + k + ", row " + i)
            page.destroy()
        }
    }

    function test_a_station_removed_here_stays_removed_when_the_popup_writes() {
        // Measured on the page (2026-11-02): with Beta removed here and Apply
        // not yet pressed, any write from the popup (a logo, a door, an
        // identity) brought Beta back, and Apply saved it.
        var page = open(three)
        page.view.model.remove(1)
        page._edited()
        plasmoid.configuration.servers = withLogo(three, "http://a.example/s", "https://a.example/l.png")
        compare(names(page), "Alpha+logo,Gamma")
        page.destroy()
    }

    function test_a_station_the_popup_moved_keeps_its_place() {
        var page = open(three)
        page.view.model.setProperty(2, "active", false)
        page._edited()
        plasmoid.configuration.servers = moved(three, "http://b.example/edge", "http://b.example/router")
        compare(hosts(page), "Alpha@http://a.example/s,Beta@http://b.example/router,Gamma@http://g.example/s")
        page.destroy()
    }

    function test_a_move_of_a_station_edited_here_is_no_second_row() {
        var page = open(three)
        page.view.model.setProperty(1, "name", "Beta Mine")
        page._edited()
        plasmoid.configuration.servers = moved(three, "http://b.example/edge", "http://b.example/router")
        // The rename stays and the heal's move lands on it: kept on the old
        // address, the popup's next load lost the station's favorite.
        compare(hosts(page), "Alpha@http://a.example/s,Beta Mine@http://b.example/router,Gamma@http://g.example/s")
        compare(page.getServersArray()[1].prev, "http://b.example/edge")
        page.destroy()
    }

    function test_a_move_of_a_station_removed_here_does_not_bring_it_back() {
        var page = open(three)
        page.view.model.remove(1)
        page._edited()
        plasmoid.configuration.servers = moved(three, "http://b.example/edge", "http://b.example/router")
        compare(hosts(page), "Alpha@http://a.example/s,Gamma@http://g.example/s")
        page.destroy()
    }

    function test_an_edit_and_a_popup_change_are_both_kept() {
        // Local edits keep the three-way merge they always had: the popup's
        // logo lands on the row this page did not touch, the hidden row stays
        // hidden, and Apply still writes both.
        var page = open(two)
        page.view.model.setProperty(1, "active", false)
        page._edited()
        var marked = dirty
        plasmoid.configuration.servers = withLogo(two, "http://a.example/s", "https://a.example/l.png")
        compare(names(page), "Alpha+logo,Beta")
        savePageFirst(page)
        var saved = JSON.parse(plasmoid.configuration.servers)
        compare(saved[0].favicon, "https://a.example/l.png")
        compare(saved[1].active, false)
        verify(marked > 0)
        page.destroy()
    }

    function test_after_a_save_the_page_follows_the_popup_quietly_again() {
        var page = open(two)
        page.view.model.setProperty(0, "active", false)
        page._edited()
        saveCfgFirst(page)
        tc.dirty = 0                         // what Apply does to the button
        var after = withLogo(plasmoid.configuration.servers, "http://b.example/s", "https://b.example/l.png")
        plasmoid.configuration.servers = after
        compare(names(page), "Alpha,Beta+logo")
        compare(dirty, 0, "the page's own save left it marked as edited")
        saveCfgFirst(page)
        compare(plasmoid.configuration.servers, after)
        page.destroy()
    }

    function test_an_edit_that_changes_nothing_is_not_an_edit() {
        var page = open(two)
        page.view.model.setProperty(0, "active", true)   // it already was
        page._edited()
        page._edited()
        verify(dirty <= 1, "the same list announced itself twice")
        page.destroy()
    }

    // ── Import ───────────────────────────────────────────────────────────
    // The page reads the picked file through its shell and takes the answer
    // from the shell's exited signal; the test gives that answer itself.
    function shell(page) {
        var kids = page.contentData
        for (var i = 0; i < kids.length; i++)
            if (kids[i] && kids[i].exited !== undefined && kids[i].exec !== undefined) return kids[i]
        return null
    }
    function importFile(page, text) {
        var sh = shell(page)
        verify(sh !== null, "the page has no shell to read a file through")
        sh.exited("head -c 2097152 '/home/me/stations.arp'", 0, 0, text, "")
    }
    // The timed line that says how the import went.
    function notice(page) {
        var todo = [page.view, page.footer]
        while (todo.length) {
            var it = todo.shift()
            if (it.positive !== undefined && it.showCloseButton !== undefined) return it
            var kids = it.children || []
            for (var i = 0; i < kids.length; i++) todo.push(kids[i])
        }
        return null
    }

    function test_a_file_with_no_station_in_it_leaves_the_list_as_it_was() {
        // Seen on the page with Alpha, Beta and Gamma in the list: each of
        // these emptied it or left half of it, three of them said the
        // configuration had been loaded, and the next Apply saved the loss.
        var files = [
            ["{}", "an object"],
            [JSON.stringify({ "stations": JSON.parse(three) }), "a list wrapped in an object"],
            ["[]", "an empty list"],
            ["\"http://a.example/s\"", "a JSON string"],
            [JSON.stringify([{ "title": "Jazz", "url": "http://j.example/s" }, { "id": 7 }]),
             "another program's list"],
            ["[null, null]", "a list of nothing"],
            ["#EXTM3U\nhttp://a.example/s\n", "a playlist"],
            ["", "an empty file"]
        ]
        var saves = [saveCfgFirst, savePageFirst]
        for (var f = 0; f < files.length; f++) {
            var page = open(three)
            importFile(page, files[f][0])
            compare(hosts(page), "Alpha@http://a.example/s,Beta@http://b.example/edge,Gamma@http://g.example/s",
                    files[f][1] + " changed the list")
            compare(dirty, 0, files[f][1] + " read as an edit")
            var said = notice(page)
            verify(said !== null, "the page has no line to say how the import went")
            compare(said.positive, false, files[f][1] + " was reported as loaded")
            compare(said.text, "Error loading configuration. Try choosing a different file.")
            // And the next edit saves the whole list, not what was left of it.
            page.view.model.setProperty(0, "active", false)
            page._edited()
            saves[f % 2](page)
            compare(JSON.parse(plasmoid.configuration.servers).length, 3, files[f][1] + ": the save lost stations")
            page.destroy()
        }
    }

    function test_a_file_with_a_broken_row_brings_in_the_rest() {
        var page = open(two)
        importFile(page, JSON.stringify([
            { name: "Delta", hostname: "http://d.example/s", favicon: "", active: true },
            null,
            { name: "No address" },
            { name: "Epsilon", hostname: "http://e.example/s", favicon: "", active: false }]))
        compare(hosts(page), "Delta@http://d.example/s,Epsilon@http://e.example/s")
        compare(notice(page).positive, true)
        // A backup that is partly broken looks whole in a list of hundreds.
        // The line says how many rows did not make it.
        compare(notice(page).text,
                "Configuration has been loaded, but 2 rows of the file were left out. Click 'Apply' to save changes.")
        verify(dirty > 0, "an import went unannounced")
        page.destroy()
    }

    function test_the_import_line_counts_one_row_as_one_and_none_as_none() {
        var page = open(two)
        importFile(page, JSON.stringify([
            { name: "Delta", hostname: "http://d.example/s", favicon: "", active: true },
            { name: "Too long", hostname: "https://x/" + "a".repeat(2039) }]))
        compare(notice(page).text,
                "Configuration has been loaded, but one row of the file was left out. Click 'Apply' to save changes.")
        importFile(page, JSON.stringify([
            { name: "Delta", hostname: "http://d.example/s", favicon: "", active: true }]))
        compare(notice(page).text, "Configuration has been loaded. Click 'Apply' to save changes.")
        page.destroy()
    }

    function test_the_pages_own_export_comes_back_as_it_left() {
        // Read on the page: {"codec":"flac","bitrate":900} was gone after an
        // export and an import, and with the codec the relay an Ogg stream
        // needs to play past its first second.
        var list = JSON.stringify([
            { name: "Alpha", hostname: "http://a.example/s", favicon: "https://a.example/l.png", active: true,
              country: "Estonia" },
            { name: "Mast FLAC", hostname: "https://f.example/flac", favicon: "", active: false,
              codec: "flac", bitrate: 900, uuid: "1ee96040-bfb6-4209-9ab8-14a26ff73ad0",
              prev: "https://old.example/flac" },
            { name: "Gamma", hostname: "https://x/" + "a".repeat(2031) + "?id=end", favicon: "", active: true }])
        var saves = [saveCfgFirst, savePageFirst]
        for (var k = 0; k < saves.length; k++) {
            var page = open(list)
            // What Export writes is the list the page holds.
            var exported = JSON.stringify(page.getServersArray())
            page.destroy()
            page = open(two)
            importFile(page, exported)
            compare(JSON.stringify(page.getServersArray()), exported, "shell " + k)
            compare(notice(page).positive, true)
            verify(dirty > 0, "shell " + k + ": an import went unannounced")
            saves[k](page)
            var saved = JSON.parse(plasmoid.configuration.servers)
            compare(saved.length, 3)
            compare(saved[1].codec, "flac", "shell " + k + " lost the codec")
            compare(saved[1].bitrate, 900, "shell " + k + " lost the bitrate")
            page.destroy()
        }
    }

    // ── Fetch missing logos ──────────────────────────────────────────────
    // What the run does with each picture it finds, without the network:
    // _saveLogo is where a find lands on the page.
    function found(page, row, logo) {
        return page._saveLogo(page._logoJob(page.view.model.get(row), false), logo)
    }

    function test_delayed_logo_data() {
        return [{tag: "reordered"}, {tag: "edited address"}, {tag: "different directory station"},
                {tag: "hand picked image"}, {tag: "removed"}]
    }

    function test_delayed_logo(data) {
        const page = open(three)
        const m = page.view.model, before = JSON.parse(three)[1]
        const job = {index: 1, name: before.name, hostname: before.hostname,
                     uuid: before.uuid, oldFavicon: before.favicon}
        const fresh = "https://b.example/fetched.png", manual = "https://b.example/manual.png"
        if (data.tag === "reordered") m.move(1, 0, 1)
        if (data.tag === "edited address") m.setProperty(1, "hostname", "https://new.example/stream")
        if (data.tag === "different directory station") m.setProperty(1, "uuid", "new-id")
        if (data.tag === "hand picked image") m.setProperty(1, "favicon", manual)
        if (data.tag === "removed") m.remove(1)
        const updated = page._saveLogo(job, fresh)
        const saved = page.getServersArray().map(row => row.favicon)
        page.destroy()
        compare(updated, data.tag === "reordered")
        compare(saved[0], data.tag === "reordered" ? fresh : "")
        compare(saved[1], data.tag === "hand picked image" ? manual : "")
    }

    function test_a_logo_found_here_outlives_what_the_popup_writes_meanwhile() {
        // Seen on the page: a run gave Alpha its logo, the popup wrote the
        // list before the run ended, and Alpha's logo was gone while the
        // run's last line still counted it as updated. The find was on the
        // page but not in what the page calls its own edits, so the popup's
        // list was taken over whole.
        var popupWrites = [
            [withLogo(three, "http://g.example/s", "https://g.example/l.png"), "Alpha+logo,Beta,Gamma+logo",
             "the popup found Gamma's logo"],
            [moved(three, "http://b.example/edge", "http://b.example/new"), "Alpha+logo,Beta,Gamma",
             "a heal moved Beta"],
            [JSON.stringify(JSON.parse(three).concat([{ name: "Delta", hostname: "http://d.example/s",
                                                        favicon: "", active: true }])),
             "Alpha+logo,Beta,Gamma,Delta", "a station was added from a search"]
        ]
        var saves = [saveCfgFirst, savePageFirst]
        for (var w = 0; w < popupWrites.length; w++) {
            var page = open(three)
            verify(found(page, 0, "https://a.example/l.png"), "the page refused a logo for its own row")
            plasmoid.configuration.servers = popupWrites[w][0]
            compare(names(page), popupWrites[w][1], popupWrites[w][2])
            compare(page._logoFound, 1)
            // And Apply saves what the page shows.
            saves[w % 2](page)
            var saved = JSON.parse(plasmoid.configuration.servers)
            compare(saved[0].favicon, "https://a.example/l.png", popupWrites[w][2] + ": the save lost the logo")
            compare(saved.length, JSON.parse(popupWrites[w][0]).length, popupWrites[w][2])
            page.destroy()
        }
    }

    function test_a_move_the_popup_made_during_a_run_is_kept_with_the_logo() {
        var page = open(three)
        verify(found(page, 1, "https://b.example/l.png"))
        plasmoid.configuration.servers = moved(three, "http://b.example/edge", "http://b.example/new")
        var rows = page.getServersArray()
        compare(rows[1].hostname, "http://b.example/new", "the page kept the address the heal left")
        compare(rows[1].favicon, "https://b.example/l.png")
        compare(rows[1].prev, "http://b.example/edge")
        page.destroy()
    }

    function test_a_logo_found_lights_apply_at_once() {
        var page = open(three)
        compare(dirty, 0)
        verify(found(page, 0, "https://a.example/l.png"))
        verify(dirty > 0, "a found logo is an edit, and the page did not say so")
        var after = dirty
        verify(found(page, 2, "https://g.example/l.png"))
        verify(dirty > after, "the second find went unannounced")
        compare(names(page), "Alpha+logo,Beta,Gamma+logo")
        page.destroy()
    }

    function test_a_find_the_page_refuses_is_no_edit() {
        var page = open(three)
        const job = page._logoJob(page.view.model.get(0), false)
        compare(page._saveLogo(job, ""), false, "no address")
        compare(page._saveLogo(job, "http://192.168.1.1/l.png"), false,
                "a logo on the listener's own network")
        job.name = "Beta"
        compare(page._saveLogo(job, "https://b.example/l.png"), false, "another station's address")
        compare(names(page), "Alpha,Beta,Gamma")
        compare(dirty, 0, "a refused find read as an edit")
        compare(page._logoFound, 0)
        // So the page still follows the popup quietly.
        var popup = withLogo(three, "http://g.example/s", "https://g.example/l.png")
        plasmoid.configuration.servers = popup
        compare(names(page), "Alpha,Beta,Gamma+logo")
        compare(dirty, 0)
        page.destroy()
    }

    // ── Row buttons ──────────────────────────────────────────────────────
    // A screen reader heard "Edit", "Hide" and "Remove" on every row alike,
    // and a visible station's "Hide" was read as pressed, as if it were the
    // one already hidden.
    function rowButtons(page, index) {
        page.width = tc.width
        page.height = tc.height
        tryVerify(function() { return page.view.itemAtIndex(index) !== null })
        var found = [], todo = [page.view.itemAtIndex(index)]
        while (todo.length) {
            var it = todo.shift()
            if (it.action && it.display !== undefined) found.push(it)
            var kids = it.children || []
            for (var i = 0; i < kids.length; i++) todo.push(kids[i])
        }
        return found
    }
    // What is read out: the button's text, and "pressed" when it is a toggle.
    function spoken(button) {
        return button.text.replace(/\u200B/g, "") + (button.checkable && button.checked ? ", pressed" : "")
    }
    function row(page, index) { return rowButtons(page, index).map(spoken).join(" | ") }

    function test_the_row_buttons_name_their_station_and_its_state() {
        var page = open(JSON.stringify([
            { name: "Alpha", hostname: "http://a.example/s", favicon: "", active: true },
            { name: "Beta", hostname: "http://b.example/s", favicon: "", active: false }]))
        compare(row(page, 0), "Edit Alpha | Hide Alpha | Remove Alpha")
        compare(row(page, 1), "Edit Beta | Show Beta | Remove Beta")
        mouseClick(rowButtons(page, 0)[1])
        compare(page.view.model.get(0).active, false)
        compare(row(page, 0), "Edit Alpha | Show Alpha | Remove Alpha")
        mouseClick(rowButtons(page, 0)[1])
        compare(page.view.model.get(0).active, true)
        compare(row(page, 0), "Edit Alpha | Hide Alpha | Remove Alpha")
        verify(dirty > 0)
        page.destroy()
    }

    // A single "&" in an action's text is an Alt shortcut: with the name taken
    // as it is, Alt+B pressed Edit, Hide or Remove of "R&B Hits".
    function test_an_ampersand_in_a_station_name_is_no_shortcut() {
        var page = open(JSON.stringify([
            { name: "R&B Hits", hostname: "http://r.example/s", favicon: "", active: true }]))
        compare(row(page, 0), "Edit R&B Hits | Hide R&B Hits | Remove R&B Hits")
        keyClick(Qt.Key_B, Qt.AltModifier)
        wait(50)
        // Which of the three answers varies, and Edit changes nothing by itself.
        verify(!dialogOf(page).visible, "Alt+B opened the station for editing")
        compare(hosts(page), "R&B Hits@http://r.example/s")
        compare(page.view.model.get(0).active, true)
        compare(dirty, 0)
        page.destroy()
    }

    // ── Adding and editing ───────────────────────────────────────────────
    // Enter did nothing in the dialog, a greyed OK said nothing about why,
    // and a station added at the bottom of a long list stayed out of sight
    // under a line counting "0 / 1" logos.

    // The network stood in for: the directory answers a name search with
    // `listing`, one logo exists, and everything else is not found.
    property var listing: []
    function png(w, h) {
        function be32(n) { return [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255] }
        return [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]
            .concat(be32(w), be32(h), [8, 6, 0, 0, 0, 0, 0, 0, 0])
    }
    function answering() {
        return {
            HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4, readyState: 0, status: 0,
            responseText: "", responseURL: "", response: null, onreadystatechange: null,
            open: function(method, url) { this.url = String(url) },
            setRequestHeader: function() {},
            abort: function() {},
            send: function() {
                var x = this
                Qt.callLater(function() {
                    var found = x.url === "https://logos.invalid/jazz.png"
                    var search = x.url.indexOf("/json/stations/search") >= 0
                    x.readyState = 4
                    x.status = found || search ? 200 : 404
                    x.responseText = search ? JSON.stringify(tc.listing) : ""
                    x.response = found ? new Uint8Array(tc.png(180, 180)).buffer : null
                    x.responseURL = x.url
                    if (x.onreadystatechange) x.onreadystatechange()
                })
            }
        }
    }
    function openOffline(json) {
        plasmoid.configuration.servers = json
        var c = Qt.createComponent(Qt.resolvedUrl("../../package/contents/ui/config/configGeneral.qml"))
        compare(c.status, Component.Ready, c.errorString())
        var page = createTemporaryObject(c, tc, { width: tc.width, height: tc.height, makeRequest: answering })
        verify(page)
        verify(page.hasOwnProperty("makeRequest"), "no stand-in for the directory")
        var hunt = Array.from(page.contentData).find(o => o && o.readPage !== undefined)
        verify(hunt, "the page has no logo hunt")
        hunt.headers = null
        hunt.makeRequest = answering
        watch(page)
        return page
    }
    function dialogOf(page) {
        var dialog = Array.from(page.contentData).find(o => o && o.updateOkEnabled !== undefined)
        verify(dialog, "the page has no station dialog")
        return dialog
    }
    function field(dialog, label) {
        var queue = [dialog.contentItem]
        while (queue.length) {
            var item = queue.shift()
            if (item.selectAll !== undefined && item.Kirigami.FormData.label === label) return item
            queue.push(...Array.from(item.children))
        }
        return null
    }
    // The sentences the dialog shows under its fields.
    readonly property var reasons: ["Enter a name for the station.", "Enter the stream's address.",
                                    "This is not a valid stream address.", "Station is already in the list."]
    function said(dialog) {
        var found = [], queue = [dialog.contentItem]
        while (queue.length) {
            var item = queue.shift()
            if (item.visible && reasons.indexOf(item.text) >= 0) found.push(item.text)
            queue.push(...Array.from(item.children))
        }
        return found.join(" ")
    }
    function openAdd(page, name, url) {
        page.addServer()
        var dialog = dialogOf(page)
        tryVerify(() => dialog.opened)
        field(dialog, "Name:").text = name
        field(dialog, "URL:").text = url
        return dialog
    }
    function addByHand(page, name, url) {
        var dialog = openAdd(page, name, url)
        field(dialog, "URL:").forceActiveFocus()
        keyClick(Qt.Key_Return)
        tryVerify(() => !dialog.visible, 5000, "Enter did not confirm the dialog")
    }
    function forty() {
        var rows = []
        for (var i = 1; i <= 40; i++)
            rows.push({ name: "Station " + i, hostname: "http://s" + i + ".invalid/s", favicon: "x", active: true })
        return JSON.stringify(rows)
    }

    function test_enter_confirms_from_any_field_data() {
        return ["Name:", "URL:", "Logo URL:", "Active"].map(label => ({ tag: label, label: label }))
    }
    function test_enter_confirms_from_any_field(data) {
        const page = openOffline(two)
        const dialog = openAdd(page, "Gamma", "http://g.example/s")
        let target = field(dialog, data.label)
        const todo = [dialog.contentItem]
        while (!target && todo.length) {
            const item = todo.shift()
            if (item.text === data.label && item.checked !== undefined) target = item
            todo.push(...Array.from(item.children))
        }
        verify(target, "no " + data.label + " in the dialog")
        target.forceActiveFocus()
        keyClick(Qt.Key_Return)
        tryVerify(() => !dialog.visible, 5000, "Enter did not confirm the dialog")
        compare(page.getServersArray().length, 3)
    }

    function test_enter_adds_the_station_and_keeps_it_in_view_and_selected() {
        listing = []
        var page = openOffline(forty())
        var view = page.view
        tryVerify(() => view.itemAtIndex(0) !== null)
        wait(50)
        compare(view.currentIndex, -1, "a row was marked before anything was chosen")
        addByHand(page, "Jazz", "http://jazz.invalid/live")
        compare(view.model.count, 41)
        compare(view.currentIndex, 40)
        tryVerify(function() {
            var item = view.itemAtIndex(40)
            return item !== null && item.y >= view.contentY - 1
                   && item.y + item.height <= view.contentY + view.height + 1
        }, 5000, "the new row is not in view")
        verify(view.itemAtIndex(40).children[0].highlighted, "the new row is not shown selected")
        // The logo nobody asked for was not found, and nothing is said.
        tryVerify(() => !page._logoFetching, 5000)
        verify(!notice(page).visible, "reported: " + notice(page).text)
    }

    function test_a_logo_found_for_a_new_station_is_said() {
        listing = [{ name: "Jazz", favicon: "https://logos.invalid/jazz.png", homepage: "" }]
        var page = openOffline(three)
        addByHand(page, "Jazz", "http://jazz.invalid/live")
        tryVerify(() => notice(page).visible, 10000, "a logo was found and nothing said so")
        compare(notice(page).text, "Found a logo for the station. Click Apply to save.")
        compare(page.view.model.get(3).favicon, "https://logos.invalid/jazz.png")
    }

    function test_the_logo_button_still_counts_what_it_did_not_find() {
        listing = []
        var page = openOffline(two)
        page.fetchMissingLogos()
        tryVerify(() => notice(page).visible, 10000)
        compare(notice(page).text, "Logo fetch complete: 0 / 2 stations updated"
                + " (2 could not be found automatically). Click Apply to save.")
    }

    // ── Three stations at a time ──────────────────────────────────────────
    // A directory and station servers that answer only when the test does.
    property var out: []
    function holding() {
        return {
            HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4, readyState: 0, status: 0, url: "",
            responseText: "", responseURL: "", response: null, onreadystatechange: null,
            open: function(method, url) { this.url = String(url) },
            setRequestHeader: function() {},
            abort: function() {},
            send: function() { tc.out.push(this) }
        }
    }
    // status 0: nobody answered, as after the timer's abort.
    function reply(x, status, text) {
        tc.out.splice(tc.out.indexOf(x), 1)
        x.readyState = 4
        x.status = status
        x.responseText = text || ""
        x.responseURL = status ? x.url : ""
        x.onreadystatechange()
    }
    function openHeld(json) {
        var page = openOffline(json)
        tc.out = []
        page.makeRequest = holding
        Array.from(page.contentData).find(o => o && o.readPage !== undefined).makeRequest = holding
        return page
    }
    function directory() { return tc.out.filter(x => x.url.indexOf("api.radio-browser.info") >= 0) }
    // Everything still asked is answered with "nothing there".
    function drain(page) {
        tryVerify(function() {
            while (tc.out.length) {
                var x = tc.out[0]
                if (x.url.indexOf("api.radio-browser.info") >= 0) reply(x, 200, "[]")
                else reply(x, 404, "")
            }
            return !page._logoFetching
        }, 10000)
    }
    function rowsNamed(count) {
        var rows = []
        for (var i = 1; i <= count; i++)
            rows.push({ name: "Station " + i, hostname: "http://s" + i + ".invalid/s", favicon: "", active: true })
        return JSON.stringify(rows)
    }

    function test_the_logo_button_asks_about_three_stations_at_a_time() {
        var page = openHeld(rowsNamed(7))
        page.fetchMissingLogos()
        tryVerify(() => directory().length === 3, 5000, "asked: " + directory().length)
        wait(50)
        compare(directory().length, 3, "more than three at once")
        drain(page)
        compare(notice(page).text, "Logo fetch complete: 0 / 7 stations updated"
                + " (7 could not be found automatically). Click Apply to save.")
    }

    function test_the_result_waits_for_the_last_station() {
        var page = openHeld(rowsNamed(4))
        page.fetchMissingLogos()
        tryVerify(() => directory().length === 3, 5000)
        var slow = directory()[0]
        tryVerify(function() {
            for (var i = tc.out.length - 1; i >= 0; i--) {
                var x = tc.out[i]
                if (x === slow) continue
                reply(x, x.url.indexOf("api.radio-browser.info") >= 0 ? 200 : 404, "[]")
            }
            return page._logoDone === 3
        }, 10000)
        verify(page._logoFetching, "over while a station was still asked about")
        verify(!notice(page).visible)
        drain(page)
        compare(page._logoDone, 4)
        tryVerify(() => notice(page).visible)
    }

    // Three that fail together must not each move on a mirror: the third
    // would land on the one that had just failed.
    function test_searches_that_fail_together_move_on_one_mirror() {
        var page = openHeld(rowsNamed(3))
        page.fetchMissingLogos()
        tryVerify(() => directory().length === 3, 5000)
        var first = directory().map(x => x.url.split("/")[2])
        compare(first, ["all.api.radio-browser.info", "all.api.radio-browser.info",
                        "all.api.radio-browser.info"])
        directory().forEach(x => reply(x, 0))
        tryVerify(() => directory().length === 3, 5000)
        compare(directory().map(x => x.url.split("/")[2]),
                ["de1.api.radio-browser.info", "de1.api.radio-browser.info", "de1.api.radio-browser.info"])
        drain(page)
    }

    function test_a_homepage_nobody_answers_is_not_asked_for_icons_data() {
        return [
            { tag: "stream elsewhere", stream: "http://a.example/s", streamAsked: true },
            { tag: "stream on the same server", stream: "http://home.example:8000/s", streamAsked: false }
        ]
    }
    function test_a_homepage_nobody_answers_is_not_asked_for_icons(data) {
        var page = openHeld(JSON.stringify([{ name: "Alpha", hostname: data.stream, favicon: "", active: true }]))
        var asked = []
        page.fetchMissingLogos()
        tryVerify(() => directory().length === 1, 5000)
        reply(directory()[0], 200, JSON.stringify([{ name: "Alpha", url: data.stream, favicon: "",
                                                     homepage: "https://home.example/" }]))
        tryVerify(() => tc.out.some(x => x.url === "https://home.example/"), 5000)
        reply(tc.out.find(x => x.url === "https://home.example/"), 0)
        tryVerify(function() {
            while (tc.out.length) {
                asked.push(tc.out[0].url)
                reply(tc.out[0], 404, "")
            }
            return !page._logoFetching
        }, 10000)
        compare(asked.filter(u => u.indexOf("https://home.example") === 0
                                  || u.indexOf("http://home.example") === 0), [],
                "the server that answered nothing was asked again")
        compare(asked.some(u => u.indexOf("http://a.example/") === 0), data.streamAsked)
    }

    function test_a_greyed_ok_says_why_data() {
        return [
            { tag: "nothing yet", name: "", url: "", why: "Enter a name for the station." },
            { tag: "no address", name: "Jazz", url: "", why: "Enter the stream's address." },
            { tag: "not an address", name: "Jazz", url: "httpsÖ--ogg.theradio.cc-",
              why: "This is not a valid stream address." },
            { tag: "already there", name: "Jazz", url: "HTTP://A.EXAMPLE/s/",
              why: "Station is already in the list." },
            { tag: "all filled", name: "Jazz", url: "http://jazz.invalid/live", why: "" }
        ]
    }
    function test_a_greyed_ok_says_why(data) {
        var page = openOffline(three)
        var dialog = openAdd(page, data.name, data.url)
        compare(dialog.standardButton(Controls.Dialog.Ok).enabled, data.why === "")
        compare(said(dialog), data.why)
        if (data.why !== "") {
            field(dialog, "URL:").forceActiveFocus()
            keyClick(Qt.Key_Return)
            wait(50)
            verify(dialog.opened, "Enter confirmed a greyed OK")
            compare(page.view.model.count, 3)
        }
        dialog.close()
    }

    function test_an_edit_may_keep_its_address_but_not_take_another_rows() {
        var page = openOffline(three)
        page.view.currentIndex = 0
        page.editServer()
        var dialog = dialogOf(page)
        tryVerify(() => dialog.opened)
        compare(said(dialog), "")
        verify(dialog.standardButton(Controls.Dialog.Ok).enabled, "the row clashed with itself")
        field(dialog, "URL:").text = "http://g.example/s"
        compare(said(dialog), "Station is already in the list.")
        verify(!dialog.standardButton(Controls.Dialog.Ok).enabled)
        dialog.close()
    }

    function test_a_station_the_popup_adds_meanwhile_is_seen() {
        var page = openOffline(three)
        var dialog = openAdd(page, "Jazz", "http://jazz.invalid/live")
        verify(dialog.standardButton(Controls.Dialog.Ok).enabled)
        var list = JSON.parse(three)
        list.push({ name: "Jazz FM", hostname: "http://jazz.invalid/live", favicon: "", active: true })
        plasmoid.configuration.servers = JSON.stringify(list)
        compare(said(dialog), "Station is already in the list.")
        verify(!dialog.standardButton(Controls.Dialog.Ok).enabled)
        dialog.close()
    }

    function test_the_selection_stays_on_its_station_when_the_popup_writes() {
        listing = []
        var page = openOffline(three)
        addByHand(page, "Jazz", "http://jazz.invalid/live")
        var rows = JSON.parse(three)
        plasmoid.configuration.servers = JSON.stringify([rows[2], rows[0]])
        wait(50)
        compare(page.view.model.get(page.view.currentIndex).name, "Jazz")
    }

    function test_a_popup_write_marks_no_row_nobody_chose() {
        var page = openOffline(three)
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        wait(50)
        plasmoid.configuration.servers = two
        wait(50)
        compare(page.view.currentIndex, -1)
    }

    // ── The popup writes the list ────────────────────────────────────────
    // It does so by itself, once for every logo it finds. This page emptied
    // its list and filled it again each time: the list went back to the top
    // and a click on Remove took a station the listener had not aimed at.
    function scrolledForty() {
        const page = openOffline(forty())
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        page.view.positionViewAtIndex(20, ListView.Beginning)
        page.view.contentY += 7    // between two rows, as a wheel leaves it
        wait(50)
        return page
    }
    function indexOf(page, name) { return page.getServersArray().findIndex(s => s.name === name) }
    // Where the station's row is drawn, or NaN while it is out of sight.
    function placeOf(page, name) {
        page.view.forceLayout()
        const item = page.view.itemAtIndex(indexOf(page, name))
        return item ? item.mapToItem(page, 0, 0).y : NaN
    }

    function test_a_logo_the_popup_found_takes_no_click_to_another_station_data() {
        return [{ tag: "nothing edited here", edited: false }, { tag: "an edit not applied yet", edited: true }]
    }
    function test_a_logo_the_popup_found_takes_no_click_to_another_station(data) {
        const page = scrolledForty()
        if (data.edited) {
            page.view.model.setProperty(39, "active", false)
            page._edited()
        }
        const row = page.view.itemAtIndex(22)
        mouseMove(row, row.width / 2, row.height / 2)
        wait(300)
        const remove = rowButtons(page, 22)[2]
        const at = remove.mapToItem(page, remove.width / 2, remove.height / 2)
        plasmoid.configuration.servers = withLogo(forty(), "http://s1.invalid/s", "https://logos.invalid/1.png")
        wait(50)
        mouseClick(page, at.x, at.y)
        const left = page.getServersArray()
        compare(JSON.parse(forty()).map(s => s.name).filter(name => indexOf(page, name) < 0), ["Station 23"])
        compare(left[0].favicon, "https://logos.invalid/1.png", "the logo did not reach the page")
        compare(left[left.length - 1].active, !data.edited)
    }

    function test_the_popups_own_edits_move_no_row_in_view_data() {
        const all = JSON.parse(forty())
        const jazz = { name: "Jazz", hostname: "http://jazz.invalid/live", favicon: "x", active: true }
        return [{ tag: "a station removed above", list: all.filter((s, i) => i !== 3) },
                { tag: "a station added at the end", list: all.concat([jazz]) },
                { tag: "a station moved to the top", list: all.slice(39).concat(all.slice(0, 39)) }]
    }
    function test_the_popups_own_edits_move_no_row_in_view(data) {
        const page = scrolledForty()
        const was = placeOf(page, "Station 23")
        plasmoid.configuration.servers = JSON.stringify(data.list)
        wait(50)
        compare(placeOf(page, "Station 23"), was)
        compare(page.getServersArray().map(s => s.name), data.list.map(s => s.name))
    }

    function test_a_logo_the_popup_found_leaves_a_dragged_station_in_hand() {
        const page = scrolledForty()
        const row = page.view.itemAtIndex(22)
        const handle = within(row, it => it.moveRequested !== undefined && it.dragActive !== undefined)
        verify(handle, "the row has no handle")
        const at = handle.mapToItem(page, handle.width / 2, handle.height / 2)
        const step = row.height / 4
        const dragTo = (from, to) => {
            for (let i = from; i <= to; i++) { mouseMove(page, at.x, at.y + i * step); wait(20) }
        }
        mousePress(page, at.x, at.y)
        dragTo(1, 6)
        compare(indexOf(page, "Station 23"), 23, "the row did not follow the pointer")
        plasmoid.configuration.servers = withLogo(forty(), "http://s1.invalid/s", "https://logos.invalid/1.png")
        wait(50)
        dragTo(7, 14)
        mouseRelease(page, at.x, at.y + 14 * step)
        wait(50)
        compare(indexOf(page, "Station 23"), 25)
        compare(page.getServersArray()[0].favicon, "https://logos.invalid/1.png")
    }

    function test_a_station_moved_to_the_address_being_typed_is_seen() {
        const page = openOffline(three)
        const dialog = openAdd(page, "Jazz", "http://jazz.invalid/live")
        compare(said(dialog), "")
        plasmoid.configuration.servers = moved(three, "http://b.example/edge", "http://jazz.invalid/live")
        compare(said(dialog), "Station is already in the list.")
        verify(!dialog.standardButton(Controls.Dialog.Ok).enabled)
        dialog.close()
    }

    // ── The timed line ───────────────────────────────────────────────────
    // It stood in the page's footer: the list shrank when it came and grew
    // when it went, and at the end of a long list every row moved under the
    // pointer, so a click meant for one station landed on the next.
    function rowTop(page, index) {
        return page.view.itemAtIndex(index).mapToItem(page, 0, 0).y
    }
    function lineComesAndGoes(page, last) {
        var view = page.view
        var line = notice(page)
        verify(line !== null, "the page has no timed line")
        view.positionViewAtIndex(20, ListView.Beginning)
        wait(50)
        var mid = rowTop(page, 22), height = view.height
        line.text = "Saved."
        line.visible = true
        tryVerify(() => line.height > 0)
        wait(500)
        compare(rowTop(page, 22), mid, "a row moved as the line came")
        // The listener scrolls to the end while the line shows.
        view.positionViewAtEnd()
        wait(50)
        var end = rowTop(page, last)
        verify(end + view.itemAtIndex(last).height <= line.mapToItem(page, 0, 0).y + 1,
               "the line covers the last row")
        line.visible = false
        wait(500)
        compare(rowTop(page, last), end, "a row moved as the line went")
        compare(view.height, height, "the list changed size")
    }

    function test_the_timed_line_moves_no_station_row() {
        var page = openOffline(forty())
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        wait(50)
        lineComesAndGoes(page, 39)
    }

    function test_the_timed_line_moves_no_search_result() {
        var page = openSearch([])
        for (var i = 0; i < 40; i++)
            page._appendRow({ name: "Result " + i, stationuuid: "r" + i, codec: "MP3", bitrate: 128,
                              url_resolved: "http://r" + i + ".invalid/s" })
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        wait(50)
        lineComesAndGoes(page, 39)
    }

    // The room kept under the last row is not a reason to scroll: while the
    // results themselves fit, "Show more results" stays in reach.
    function test_the_room_for_the_line_keeps_show_more_results_in_reach() {
        var page = openSearch([])
        var view = page.view
        page._audioQuery = { codec: "MP3" }
        page._audioMore = true
        var button = findChild(page.footer, "moreAudioResults")
        verify(button !== null, "the Show more results button was not found")
        var i = 0
        do {
            page._appendRow({ name: "Result " + i, stationuuid: "r" + i, codec: "MP3", bitrate: 128,
                              url_resolved: "http://r" + i + ".invalid/s" })
            i++
            view.forceLayout()
        } while (view.contentHeight <= view.height && i < 100)
        verify(view.contentHeight - view.footerItem.height <= view.height, "the rows alone overflow")
        verify(button.visible, "the way to more results went")
    }

    // A message lets a press through to what is under it: one meant for the
    // line hid a station or opened it, and on the Search page added one.
    function shownLine(page) {
        var line = notice(page)
        line.text = "Saved."
        line.visible = true
        tryVerify(() => line.height > 0)
        wait(300)
        return line
    }
    // The first descendant of `item`, itself included, that `wanted` takes.
    function within(item, wanted) {
        var todo = [item]
        while (todo.length) {
            var it = todo.shift()
            if (wanted(it)) return it
            todo.push(...Array.from(it.children || []))
        }
        return null
    }
    // Where each x of `xs` meets a row the line covers: inside the line, and
    // still on the row's button (28 px, in the middle of the row). The line's
    // own close button is left out.
    function underTheLine(page, line, xs) {
        var close = within(line, it => it.icon !== undefined && it.icon.name === "dialog-close")
        verify(close, "the line has no close button")
        var top = line.mapToItem(page, 0, 0).y
        var found = []
        var rows = page.view.contentItem.children
        for (var i = 0; i < rows.length; i++) {
            var middle = rows[i].mapToItem(page, 0, rows[i].height / 2).y
            var y = Math.max(top + 6, Math.min(middle, top + line.height - 6))
            if (Math.abs(y - middle) > 10) continue
            for (const x of xs)
                if (!close.contains(close.mapFromItem(page, x, y))) found.push(Qt.point(x, y))
        }
        return found
    }
    function middleAcross(page, item) { return item.mapToItem(page, item.width / 2, 0).x }

    function test_a_press_on_the_timed_line_reaches_no_station_row() {
        var page = openOffline(forty())
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        wait(50)
        // A row's buttons show under the pointer: read where they stand.
        var first = page.view.itemAtIndex(0)
        mouseMove(first, first.width / 2, first.height / 2)
        wait(300)
        var xs = rowButtons(page, 0).map(button => middleAcross(page, button))
        compare(xs.length, 3)
        var line = shownLine(page)
        var spots = underTheLine(page, line, xs)
        verify(spots.length >= 2, "no row button lies under the line")
        for (const spot of spots) {
            mouseClick(page, spot.x, spot.y)
            wait(100)
            verify(!dialogOf(page).visible, "a press on the line opened a station")
        }
        verify(page.getServersArray().every(row => row.active), "a press on the line hid a station")
        compare(page.getServersArray().length, 40)
        compare(dirty, 0)
        verify(line.visible)
    }

    function test_a_press_on_the_timed_line_adds_no_search_result() {
        var page = openSearch([])
        for (var i = 0; i < 40; i++)
            page._appendRow({ name: "Result " + i, stationuuid: "r" + i, codec: "MP3", bitrate: 128,
                              url_resolved: "http://r" + i + ".invalid/s" })
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        wait(50)
        var add = findChild(page.view.itemAtIndex(0), "addStationButton")
        var x = middleAcross(page, add)
        var line = shownLine(page)
        var spots = underTheLine(page, line, [x])
        verify(spots.length > 0, "no add button lies under the line")
        for (const spot of spots) mouseClick(page, spot.x, spot.y)
        wait(50)
        compare(page.getServersArray().length, 0, "a press on the line added a station")
        compare(dirty, 0)
    }

    // ── A long list ──────────────────────────────────────────────────────
    function thousand() {
        const rows = []
        for (let i = 0; i < 1000; i++)
            rows.push({ name: "S" + i, hostname: "http://s.example/" + i, favicon: "", active: true })
        return JSON.stringify(rows)
    }
    function added(json, name) {
        const rows = JSON.parse(json)
        rows.push({ name: name, hostname: "http://p.example/s", favicon: "", active: true })
        return JSON.stringify(rows)
    }
    function filling(page) {
        return Array.from(page.contentData).find(o => o && o.finish !== undefined && o.fill !== undefined)
    }

    // One row at a time, 5000 rows held the settings window for a quarter of
    // a second, so the page opens with the first of them.
    function test_a_long_list_opens_before_every_row_is_in() {
        const page = open(thousand())
        verify(page.view.count < 1000, "the page waited for every row")
        verify(page.view.count > 0)
        tryCompare(page.view, "count", 1000)
        compare(page.view.model.get(999).name, "S999")
        page.destroy()
    }

    function test_an_edit_while_the_list_fills_saves_every_station() {
        const page = open(thousand())
        page.view.model.setProperty(0, "name", "Renamed")
        page._edited()
        savePageFirst(page)
        const saved = JSON.parse(plasmoid.configuration.servers)
        compare(saved.length, 1000)
        compare(saved[0].name, "Renamed")
        compare(saved[999].name, "S999")
        page.destroy()
    }

    function test_a_popup_write_while_the_list_fills_brings_no_row_twice() {
        const page = open(thousand())
        plasmoid.configuration.servers = added(thousand(), "From the popup")
        wait(100)
        compare(page.view.count, 1001, "rows of the old list came in after the new one")
        compare(page.getServersArray()[1000].name, "From the popup")
        page.destroy()
    }

    function test_a_backup_loaded_while_the_list_fills_replaces_all_of_it() {
        const page = open(thousand())
        shell(page).exited("head -c 2097152 '/home/me/stations.arp'", 0, 0, two, "")
        wait(100)
        compare(page.view.count, 2, "rows of the old list came in after the backup")
        page.destroy()
    }

    function test_every_station_gets_a_logo_looked_up_while_the_list_fills() {
        const page = openOffline(thousand())
        page.fetchMissingLogos()
        compare(page._logoTotal, 1000)
    }

    function test_every_logo_is_refetched_while_the_list_fills() {
        const page = openOffline(thousand())
        page.refetchAllLogos()
        compare(page._logoTotal, 1000)
    }

    function test_an_address_far_down_the_list_is_known_while_it_fills() {
        const page = openOffline(thousand())
        page.addServer()
        const dialog = dialogOf(page)
        field(dialog, "Name:").text = "Twin"
        field(dialog, "URL:").text = "http://s.example/900"
        compare(dialog.problem, "listed")
        dialog.close()
    }

    function test_the_search_page_opens_before_every_row_is_in() {
        const page = openSearch(JSON.parse(thousand()))
        verify(filling(page) && filling(page).running, "the page waited for every row")
        compare(page.getServersArray().length, 1000)
        verify(!filling(page).running)
    }

    function test_a_popup_write_while_the_search_page_fills_brings_no_row_twice() {
        const page = openSearch(JSON.parse(thousand()))
        plasmoid.configuration.servers = added(thousand(), "From the popup")
        wait(100)
        compare(page.getServersArray().length, 1001)
        compare(page.getServersArray()[1000].name, "From the popup")
    }

    function test_a_station_far_down_the_list_is_not_added_twice_from_search() {
        const page = openSearch(JSON.parse(thousand()))
        page._appendRow({ name: "S900", url: "http://s.example/900", url_resolved: "http://s.example/900" })
        page.view.forceLayout()
        const item = page.view.itemAtIndex(0)
        verify(item, "no search result row")
        findChild(item, "addStationButton").clicked()
        compare(page.getServersArray().length, 1000)
        compare(dirty, 0, "nothing was added")
    }

    // ── Export ───────────────────────────────────────────────────────────
    // No logos: the page would try to fetch every one of them.
    function fiveThousand() {
        const rows = []
        for (let i = 0; i < 5000; i++)
            rows.push({ name: "Station " + i + " Ω' of the long list", favicon: "", active: i % 3 > 0,
                        hostname: "https://stream.example/listen/mount-" + i + "?format=ogg-vorbis-high" })
        return JSON.stringify(rows)
    }
    function exportButton(page) {
        const todo = [page.footer]
        while (todo.length) {
            const item = todo.shift()
            if (item.text === "Export…") return item
            for (const child of item.children || []) todo.push(child)
        }
        return null
    }

    function test_a_list_of_five_thousand_is_exported_whole() {
        const list = fiveThousand()
        verify(list.length > 500000)
        const page = open(list)
        const sh = shell(page)
        const temp = Labs.StandardPaths.writableLocation(Labs.StandardPaths.TempLocation).toString()
        const file = PathLogic.localPath(temp) + "/onair export's " + Date.now() + ".arp"
        let read = null
        const answers = (cmd, code, status, out) => { if (cmd.startsWith("cat ")) read = out }
        sh.exited.connect(answers)
        page.fileUtils("file://" + file, page._servers, 1)
        tryVerify(() => notice(page).visible, 20000, "the export said nothing")
        compare(notice(page).text, "Your configuration was saved successfully.")
        sh.exec("cat " + PodcastLogic.shQuote(file))
        tryVerify(() => read !== null, 5000)
        compare(read.length, list.length)
        verify(read === list, "the file differs from the list")
        sh.exec("rm -f -- " + PodcastLogic.shQuote(file))
        sh.exited.disconnect(answers)
        page.destroy()
    }

    function test_an_export_that_cannot_be_written_says_so() {
        const page = open(two)
        page.fileUtils("file:///dev/null/stations.arp", page._servers, 1)
        tryVerify(() => notice(page).visible, 5000)
        compare(notice(page).positive, false)
        compare(notice(page).text, "Error, make sure the selected directory is writable!")
        page.destroy()
    }

    // The test answers for the shell, the way it does for an import.
    function test_a_failed_piece_stops_the_export() {
        const page = open(fiveThousand())
        const sent = []
        page.exportSend = cmd => sent.push(cmd)
        const sh = shell(page)
        page.fileUtils("file:///home/me/stations.arp", page._servers, 1)
        verify(!exportButton(page).enabled, "a second export could start over the first")
        sh.exited(sent[0], 0, 0, "", "")
        compare(sent.length, 2)
        sh.exited(sent[1], 1, 0, "", "printf: write error: No space left on device")
        compare(sent.length, 3)
        verify(sent[2].startsWith(": EXPORT_CLEAN") && sent[2].includes("/home/me/stations.arp.tmp"), sent[2])
        verify(!sent.some(cmd => cmd.includes("mv ")), "a part of the list would replace the backup")
        compare(notice(page).positive, false)
        compare(notice(page).text, "Error, make sure the selected directory is writable!")
        verify(exportButton(page).enabled)
        page.destroy()
    }

    function test_a_file_that_reads_back_differently_is_not_called_saved() {
        const page = open(two)
        const sent = []
        page.exportSend = cmd => sent.push(cmd)
        const sh = shell(page)
        page.fileUtils("file:///home/me/stations.arp", page._servers, 1)
        for (let i = 0; i < sent.length && i < 10; i++)
            sh.exited(sent[i], 0, 0, sent[i].includes(" && cat ") ? page._servers + "]" : "", "")
        compare(notice(page).positive, false)
        page.destroy()
    }
}

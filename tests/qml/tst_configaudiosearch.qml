// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtMultimedia
import QtQuick
import QtQuick.Templates as T
import QtTest
import org.kde.kirigami as Kirigami

TestCase {
    id: tc
    name: "ConfigAudioSearch"
    when: windowShown
    width: 760
    height: 580

    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: "[]"
            property bool showExtraDirectories: true
            property real speedfactor: 1
            function writeConfig() {}
        }
        function internalAction(name) { return name === "onair-audition" ? tc.widget : null }
    }
    // PreviewGate.qml as a settings page meets it: an action on the applet.
    property QtObject widget: QtObject {
        property bool sounding: false
        property var heard: []
        property var player: null
        function trigger() { heard.push(player.playbackState) }
    }
    function i18n(s, arg) { return arg === undefined ? s : s.replace("%1", arg) }
    function i18np(one, many, n) { return i18n(n === 1 ? one : many, n) }

    property var requests: []
    function openPage(streamStatuses) {
        requests = []
        plasmoid.configuration.showExtraDirectories = true
        plasmoid.configuration.servers = "[]"
        const c = Qt.createComponent(Qt.resolvedUrl("../../package/contents/ui/config/configSearch.qml"))
        compare(c.status, Component.Ready, c.errorString())
        const request = function() {
            return { DONE: 4, open: function(method, url) { this.url = url },
                setRequestHeader: function() {}, getResponseHeader: function() { return "audio/mpeg" }, send: function() {
                    if (!this.url.startsWith("https://example.org/")) {
                        tc.requests.push(this)
                        return
                    }
                    const request = this
                    Qt.callLater(function() {
                        if (request.onreadystatechange && streamStatuses && request.url in streamStatuses)
                            request.answer([], streamStatuses[request.url])
                    })
                },
                abort: function() {}, answer: function(rows, status) {
                    this.status = status === undefined ? 200 : status
                    this.readyState = this.DONE
                    this.responseText = JSON.stringify(rows)
                    this.onreadystatechange()
                } }
        }
        // The directory queries and the station checks, both answered here.
        const page = createTemporaryObject(c, tc.Window.window.contentItem, {
            width: tc.width, height: tc.height, makeRequest: request, makeCheckRequest: request
        })
        verify(page)
        return page
    }
    function station(id, name, codec, bitrate) {
        return {stationuuid: id, name: name, codec: codec, bitrate: bitrate,
                url_resolved: "https://example.org/" + id}
    }
    function test_search_keeps_uncertain_streams_and_skips_missing_mounts() {
        const codes = {ok: 200, removed: 410, missing: 404, blocked: 403, busy: 503, limited: 429}
        const statuses = {}, rows = []
        for (const key in codes) {
            const item = station(key, key, "AAC", 128)
            statuses[item.url_resolved] = codes[key]
            rows.push(item)
        }
        const fallback = station("changed", "moved", "AAC", 128)
        fallback.url = "https://example.org/current"
        statuses[fallback.url_resolved] = 404
        statuses[fallback.url] = 200
        rows.push(fallback)
        const page = openPage(statuses)
        page.getStations("byname", "Mount")
        requests[requests.length - 1].answer(rows)
        tryCompare(page.view, "count", 5)
        const shown = []
        for (let i = 0; i < page.view.count; ++i) shown.push(page.view.model.get(i).name)
        compare(shown, ["ok", "blocked", "busy", "limited", "moved"])
        compare(page.view.model.get(4).url_resolved, fallback.url)
    }
    function test_extra_directory_pages_keep_the_query_and_save_the_stream() {
        const page = openPage(), calls = []
        page.requestDirectory = function(spec, offset, limit, receive) {
            calls.push({spec: spec, offset: offset, limit: limit, receive: receive})
        }
        page.limit = 2
        page.getStations("bycountry", "Soome 128 kb/s", true)
        compare(calls.length, 1, "The selected catalogue must receive the search")
        compare(calls[0].spec.country, "FI")
        compare(calls[0].spec.audio.min, 128)
        const one = {name: "HitMix", url: "https://example.org/hitmix", bitrate: 128}
        const two = {name: "Kadi", url: "https://example.org/kadi", bitrate: 128}
        calls[0].receive({rows: [one, one], more: true, error: false, partial: true})
        compare(page.view.count, 1, "Two network addresses for the same stream must appear once")
        page.loadMore()
        compare(calls.length, 2)
        compare(calls[1].offset, 2, "Count raw directory rows when paging")
        calls[1].receive({rows: [two], more: false, error: false, partial: false})
        compare(page.view.count, 2)
        page.view.currentIndex = 1
        compare(findChild(page, "stationCheckStatus").text, "", "The catalogue supplied no health check")
        tryVerify(() => page.view.itemAtIndex(1) !== null)
        findChild(page.view.itemAtIndex(1), "addStationButton").clicked()
        page.saveConfig()
        const saved = JSON.parse(plasmoid.configuration.servers)[0]
        compare(saved.hostname, two.url)
        verify(!saved.uuid)
        page.getStations("byname", "Elmari")
        requests[requests.length - 1].answer([station("elmar", "Elmar", "AAC", 128)])
        calls[1].receive({rows: [one], more: true, error: false, partial: false})
        compare(page.view.count, 1)
        compare(page.view.model.get(0).name, "Elmar")
    }
    function test_name_and_country_find_the_station_after_an_empty_literal_search() {
        const page = openPage()
        page.getStations("byname", "HitMix Suomi")
        const literal = requests[requests.length - 1]
        verify(literal.url.includes("/byname/HitMix%20Suomi"), literal.url)
        literal.answer([])
        tryVerify(() => requests[requests.length - 1] !== literal, 1000)
        const scoped = requests[requests.length - 1]
        verify(scoped.url.includes("/stations/search?") && scoped.url.includes("&countrycode=FI")
               && scoped.url.includes("&name=HitMix"), scoped.url)
        scoped.answer([station("fi", "HitMix", "AAC", 256)])
        compare(page.view.count, 1)
        compare(page.view.model.get(0).name, "HitMix")
    }

    function test_a_missing_name_is_tried_only_once_inside_its_country() {
        const page = openPage()
        page.getStations("byname", "Missing in Finland")
        const literal = requests[requests.length - 1]
        literal.answer([])
        tryVerify(() => requests[requests.length - 1] !== literal, 1000)
        const scoped = requests[requests.length - 1]
        scoped.answer([])
        wait(20)
        compare(requests[requests.length - 1], scoped)
        compare(page.view.count, 0)
    }

    function test_country_in_a_station_name_keeps_the_literal_hit() {
        const page = openPage()
        page.getStations("byname", "Radio Finland")
        const literal = requests[requests.length - 1]
        literal.answer([station("named", "Radio Finland", "MP3", 128)])
        wait(20)
        compare(requests[requests.length - 1], literal)
        compare(page.view.model.get(0).name, "Radio Finland")
    }

    function test_a_named_finnish_rendition_supplies_the_rate_and_codec() {
        const page = openPage()
        page.getStations("byname", "HitMix Suomi AAC 256 kb/s")
        const literal = requests[requests.length - 1]
        literal.answer([])
        tryVerify(() => requests[requests.length - 1] !== literal)
        const scoped = requests[requests.length - 1]
        verify(scoped.url.includes("&name=HitMix") && scoped.url.includes("&countrycode=FI"), scoped.url)
        verify(!scoped.url.includes("bitrateMin=") && !scoped.url.includes("codec="), scoped.url)
        const fi = station("fi", "HitMix", "UNKNOWN", 0)
        fi.url_resolved = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        scoped.answer([station("foreign", "HitMix", "UNKNOWN", 0), fi])
        compare(page.view.count, 1)
        compare(page.view.model.get(0).url_resolved, fi.url_resolved)
        compare(page.view.model.get(0).codec, "AAC")
        compare(page.view.model.get(0).bitrate, 256)
    }

    function test_a_global_name_can_find_an_unlabelled_fixed_encoder() {
        const page = openPage()
        page.getStations("byname", "HitMix AAC 256 kb/s")
        const query = requests[requests.length - 1]
        verify(query.url.includes("&name=HitMix") && !query.url.includes("countrycode="), query.url)
        verify(!query.url.includes("bitrateMin=") && !query.url.includes("codec="), query.url)
        const fi = station("fi", "HitMix", "UNKNOWN", 0)
        fi.url_resolved = "https://aud-stream-hitmix.nm-elemental.nelonenmedia.fi/playlist-256000.m3u8"
        query.answer([station("ee", "Hitmix Estonia", "MP3", 320), station("unknown", "HitMix", "", 0), fi])
        compare(page.view.count, 1)
        compare(page.view.model.get(0).url_resolved, fi.url_resolved)
    }

    function test_a_new_search_cancels_the_country_retry() {
        const page = openPage()
        page.getStations("byname", "HitMix Suomi")
        requests[requests.length - 1].answer([])
        page.getStations("byname", "Kadi")
        const kadi = requests[requests.length - 1]
        kadi.answer([station("kadi", "Raadio Kadi", "MP3", 128)])
        wait(20)
        compare(requests[requests.length - 1], kadi)
        compare(page.view.model.get(0).name, "Raadio Kadi")
    }

    function test_country_retry_keeps_the_directory_rate_and_page() {
        const page = openPage(), calls = []
        page.requestDirectory = function(spec, offset, limit, receive) {
            calls.push({spec: spec, offset: offset, receive: receive})
        }
        page.getStations("byname", "HitMix Suomi >=128 kb/s", true)
        calls[0].receive({rows: [], more: false, error: false, partial: false})
        tryVerify(() => calls.length === 2, 1000)
        compare(calls[1].spec.query, "HitMix")
        compare(calls[1].spec.country, "FI")
        compare(calls[1].spec.audio.min, 128)
        calls[1].receive({rows: [station("fi", "HitMix", "AAC", 256)], more: true, error: false, partial: false})
        compare(page.view.count, 1)
        page.loadMore()
        compare(calls[2].offset, 1)
        compare(calls[2].spec.country, "FI")
        compare(calls[2].spec.query, "HitMix")
    }

    function test_an_unavailable_directory_cannot_rule_out_the_full_name() {
        const page = openPage(), calls = []
        page.requestDirectory = function(spec, offset, limit, receive) { calls.push(receive) }
        page.getStations("byname", "HitMix Suomi", true)
        calls[0]({rows: [], more: false, error: false, partial: true})
        wait(20)
        compare(calls.length, 1)
        verify(page.directoryPartial)
    }

    function test_directory_picker_offers_only_searchable_fields() {
        const page = openPage()
        const source = findChild(page, "searchDirectory"), by = findChild(page, "stationSearchBy")
        compare(source.currentText, "Radio Browser")
        compare(by.indexOfValue("bylanguage"), 2)
        by.currentIndex = by.indexOfValue("bylanguage")
        source.currentIndex = 1
        source.activated(1)
        compare(by.currentValue, "byname")
        compare(by.indexOfValue("bylanguage"), -1)
        verify(by.indexOfValue("bycountry") >= 0 && by.indexOfValue("bytag") >= 0)
        source.currentIndex = 0
        source.activated(0)
        verify(by.indexOfValue("bylanguage") >= 0)
    }
    function test_retry_a_failed_extra_directory() {
        const page = openPage(), calls = []
        page.requestDirectory = function(spec, offset, limit, receive, retry) {
            calls.push({receive: receive, retry: retry})
        }
        page.getStations("byname", "Kadi", true)
        calls[0].receive({rows: [], more: false, error: true, partial: true})
        const again = findChild(page, "moreAudioResults")
        compare(again.text, "Try again")
        again.clicked()
        compare(calls.length, 2)
        verify(calls[1].retry)
        calls[1].receive({rows: [station("", "Kadi", "MP3", 128)], more: true, error: false, partial: false})
        compare(page.view.count, 1)
        compare(again.text, "Show more results")
        again.clicked()
        verify(!calls[2].retry, "An ordinary page must use the cache")
    }
    function test_hiding_an_active_directory_repeats_the_query_in_radio_browser() {
        const page = openPage(), calls = []
        const picker = findChild(page, "searchDirectory")
        page.requestDirectory = function(spec, offset, limit, receive) { calls.push(receive) }
        picker.currentIndex = 1
        page.getStations("bycountry", "Soome 128 kb/s", true)
        compare(calls.length, 1)
        plasmoid.configuration.showExtraDirectories = false
        compare(picker.currentIndex, 0, "Hiding the source must return to Radio Browser")
        const rb = requests[requests.length - 1]
        verify(rb.url.includes("countrycode=FI") && rb.url.includes("bitrateMin=128"))
        rb.answer([station("elmar", "Elmar", "AAC", 128)])
        calls[0]({rows: [station("", "Late", "MP3", 128)], more: false, error: false, partial: false})
        compare(page.view.model.get(0).name, "Elmar")
        page.getStations("byname", "Klassika", true)
        compare(calls.length, 1, "A hidden source cannot start a new search")
        plasmoid.configuration.showExtraDirectories = true
        compare(calls.length, 1, "Enabling the choice does not fetch a catalogue")
        page.getStations("byname", "Klassika", true)
        compare(calls.length, 2)
    }
    // A Chip as Frameworks drew it before 6.16: a button with a close
    // mark, and no "interactive" to switch off.
    Component {
        id: olderChip
        T.AbstractButton { property bool closable: true }
    }
    function chipsOf(row) {
        const chips = [], stack = [row]
        while (stack.length) {
            const child = stack.pop()
            if (child instanceof Kirigami.Chip) {
                if (child.visible) chips.push(child)
            } else {
                stack.push(...Array.from(child.children))
            }
        }
        return chips
    }
    function test_a_row_chip_is_a_label_on_every_frameworks() {
        const page = openPage()
        page._appendRow(station("one", "Club 80", "OGG", 6144))
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        const chips = chipsOf(page.view.itemAtIndex(0))
        compare(chips.map(chip => chip.text).sort(), ["6144 kBit/s", "OGG"])
        for (const chip of chips) {
            verify(chip.enabled, chip.text + " is greyed out where it need not be")
            verify(!chip.checkable, chip.text + " can be switched on")
            mouseClick(chip)
            verify(!chip.checked, chip.text + " took the click")
        }
        const older = createTemporaryObject(olderChip, tc)
        verify(!("interactive" in older))
        page._stillChip(older)
        verify(!older.enabled, "a chip without the property stays a button")
    }
    // IPRD, Icecast and laut.fm send no health check with a row. Radio
    // Browser does, and only its "failed" takes the preview away.
    function test_a_row_nobody_has_failed_can_be_previewed_data() {
        return [
            {tag: "the extra directory's row first", extraFirst: true},
            {tag: "Radio Browser's rows first", extraFirst: false}
        ]
    }
    function test_a_row_nobody_has_failed_can_be_previewed(data) {
        const page = openPage()
        const extra = {name: "Kadi", url: "https://example.org/kadi", bitrate: 128}
        const answers = station("answers", "Elmar", "AAC", 128), failed = station("failed", "Silent", "MP3", 128)
        const told = station("told", "Told as text", "MP3", 128)
        answers.lastcheckok = 1
        failed.lastcheckok = 0
        told.lastcheckok = "0"
        const rows = data.extraFirst ? [extra, answers, failed, told] : [answers, failed, told, extra]
        // Row by row, each on screen before the next arrives: the list's
        // rows learn their fields from the first row they draw.
        for (let n = 0; n < 4; ++n) {
            page._appendRow(rows[n])
            tryVerify(() => page.view.itemAtIndex(n) !== null)
        }
        const shown = []
        for (let i = 0; i < 4; ++i) {
            const row = page.view.model.get(i)
            shown.push(row.name + (findChild(page.view.itemAtIndex(i), "previewStationButton").enabled
                                   ? " plays, " : " is greyed, ") + typeof row.lastcheckok)
        }
        compare(shown.sort(), ["Elmar plays, number", "Kadi plays, number",
                               "Silent is greyed, number", "Told as text is greyed, number"])
        page.view.currentIndex = data.extraFirst ? 0 : 3
        compare(findChild(page, "stationCheckStatus").text, "", "a row without a check has no check to report")
    }
    function test_the_badge_and_added_station_share_kilobits_data() {
        return [
            {tag: "catalogue bits per second", raw: 320000, expected: 320},
            {tag: "high resolution", raw: 6144, expected: 6144},
            {tag: "unknown", raw: 0, expected: 0}
        ]
    }
    function test_the_badge_and_added_station_share_kilobits(data) {
        const page = openPage()
        page._appendRow(station("one", "Club 80", "OGG", data.raw))
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        const row = page.view.itemAtIndex(0), chips = [], stack = [row]
        while (stack.length) {
            const child = stack.pop()
            if (child instanceof Kirigami.Chip) {
                if (child.visible && child.text.includes("kBit/s")) chips.push(child.text)
            } else {
                stack.push(...Array.from(child.children))
            }
        }
        compare(chips.join(""), data.expected ? data.expected + " kBit/s" : "")
        findChild(row, "addStationButton").clicked()
        page.saveConfig()
        compare(JSON.parse(plasmoid.configuration.servers)[0].bitrate, data.expected)
    }
    function test_an_audition_is_never_heard_over_the_widget() {
        const page = openPage()
        const row = station("one", "Club 80", "MP3", 128)
        // A closed port on this machine: nothing sounds and no station is asked.
        row.url_resolved = "http://127.0.0.1:9/one"
        row.lastcheckok = 1
        page._appendRow(row)
        tryVerify(() => page.view.itemAtIndex(0) !== null)
        widget.sounding = false
        widget.heard = []
        widget.player = findChild(page, "auditionPlayer")
        verify(widget.player !== null)
        findChild(page.view.itemAtIndex(0), "previewStationButton").clicked()
        compare(widget.heard, [MediaPlayer.StoppedState], "the widget is asked first, before the audition plays")
        compare(String(widget.player.source), "http://127.0.0.1:9/one")
        // Play in the widget while the audition runs ends the audition.
        widget.sounding = true
        compare(String(widget.player.source), "")
        compare(widget.player.playbackState, MediaPlayer.StoppedState)
    }
    // Two results behind a closed port of this machine, or the first of them a sound of the
    // widget's own, muted. The first is on trial.
    readonly property string tone: String(Qt.resolvedUrl("../../package/contents/sounds/alarm-fallback.ogg"))
    function auditioning(sound) {
        const page = openPage()
        for (const id of ["one", "two"]) {
            const row = station(id, id, "MP3", 128)
            row.url_resolved = "http://127.0.0.1:9/" + id
            row.lastcheckok = 1
            page._appendRow(row)
        }
        tryVerify(() => page.view.itemAtIndex(1) !== null)
        if (sound) page.view.model.setProperty(0, "url_resolved", sound)
        widget.sounding = false
        widget.player = findChild(page, "auditionPlayer")
        widget.player.audioOutput.muted = true
        findChild(page.view.itemAtIndex(0), "previewStationButton").clicked()
        compare(String(widget.player.source), sound || "http://127.0.0.1:9/one")
        return page
    }
    function within(item, fits) {
        const stack = [item]
        while (stack.length) {
            const child = stack.pop()
            if (fits(child)) return child
            stack.push(...Array.from(child.children))
        }
        return null
    }
    // Ends the audition of the first row in the way named, and says what the player was handed.
    function endAudition(page, way) {
        const given = [], player = widget.player, second = page.view.itemAtIndex(1)
        const field = within(findChild(page, "stationSearchBy").parent, item => item instanceof Kirigami.SearchField)
        page.isNoSearch = false
        page._directorySpec = {by: "byname", typed: "Mount"}
        player.sourceChanged.connect(() => given.push(String(player.source) || "nothing"))
        switch (way) {
        case "another search": field.text = "Mount"; field.accepted(); break
        case "an empty search": field.text = ""; field.accepted(); break
        case "Clear Results": within(page, item => item.text === "Clear Results").clicked(); break
        case "another row's details": within(second, item => item.icon?.name === "documentinfo").clicked(); break
        case "another row added": findChild(second, "addStationButton").clicked(); break
        case "the directory switched off": plasmoid.configuration.showExtraDirectories = false; break
        case "the page closed": page.destroy(); wait(0); break
        case "Play once more": findChild(page.view.itemAtIndex(0), "previewStationButton").clicked(); break
        }
        return given
    }
    readonly property var ends: ["another search", "an empty search", "Clear Results", "another row's details",
                                 "another row added", "the directory switched off"]
    // A station that has gone silent holds a player that was only stopped, and the settings
    // window and Plasma with it: whatever ends an audition takes the address too.
    function test_an_audition_is_let_go_where_it_ends_data() {
        return [...ends, "the page closed"].map(way => ({tag: way}))
    }
    function test_an_audition_is_let_go_where_it_ends(data) {
        const page = auditioning(tone)
        tryCompare(widget.player, "playbackState", MediaPlayer.PlayingState)
        compare(endAudition(page, data.tag), ["nothing"], "the audition was stopped and still holds its connection")
    }
    // A player still opening a station does not wait when it is stopped. Handed another address, or
    // none, it waits for the name lookup it cuts short, and the settings window and Plasma with it.
    function test_an_audition_still_opening_is_only_stopped_data() {
        return [...ends, "Play once more"].map(way => ({tag: way}))
    }
    function test_an_audition_still_opening_is_only_stopped(data) {
        const page = auditioning()
        compare(widget.player.mediaStatus, MediaPlayer.LoadingMedia)
        compare(endAudition(page, data.tag), [], "the window waits for the name lookup that was cut short")
    }
    SignalSpy { id: refusals; signalName: "errorOccurred" }
    function test_play_on_the_same_result_opens_it_again() {
        // The address the player holds already is no change to it: after a failure the
        // button of that row did nothing at all.
        const page = auditioning()
        refusals.target = findChild(page, "auditionPlayer")
        refusals.clear()
        tryCompare(refusals, "count", 1)
        findChild(page.view.itemAtIndex(0), "previewStationButton").clicked()
        tryCompare(refusals, "count", 2, 5000, "the second press asked nobody")
        refusals.target = null
    }
    function test_audio_search_applies_to_every_page_then_clears() {
        const page = openPage()
        page.limit = 2
        page.getStations("byname", "Club 80 6000+ kb/s")
        const first = requests[requests.length - 1]
        verify(first.url.includes("/stations/search?"), first.url)
        verify(first.url.includes("name=Club%2080"), first.url)
        verify(first.url.includes("bitrateMin=6000"), first.url)
        first.answer([station("s", "Club 80 low", "MP4", 320000),
                      station("tv", "Club 80 TV", "AAC,H.264", 6324)])
        compare(page.view.count, 0)
        const more = findChild(page, "moreAudioResults")
        verify(more && more.visible && more.enabled, "A rejected first page must leave a way to page two")
        more.clicked()
        const second = requests[requests.length - 1]
        verify(second.url.includes("offset=2") && second.url.includes("bitrateMin=6000"), second.url)
        second.answer([station("hi", "Radio Club 80 FLAC", "OGG", 6144)])
        compare(page.view.count, 1)
        compare(page.view.model.get(0).bitrate, 6144)
        verify(!more.visible)
        page.getStations("bycountry", "Finland")
        const country = requests[requests.length - 1]
        verify(country.url.includes("/bycountrycodeexact/FI"), country.url)
        verify(!country.url.includes("bitrateMin"), country.url)
        country.answer([station("hitmix", "HitMix", "UNKNOWN", 0)])
        compare(page.view.count, 1)
        compare(page.view.model.get(0).name, "HitMix")
    }

    function test_audio_search_respects_the_selected_field_data() {
        return [
            {tag: "country", by: "bycountry", query: "Soome 128 kb/s", facet: "countrycode=FI"},
            {tag: "country as the whole name", by: "byname", query: "Soome 128 kb/s", facet: "countrycode=FI"},
            {tag: "language", by: "bylanguage", query: "finnish 128 kb/s", facet: "language=finnish"},
            {tag: "genre", by: "bytag", query: "jazz <=128 kb/s", facet: "tag=jazz"},
            {tag: "name containing country", by: "byname", query: "Radio Finland 128 kb/s", facet: "name=Radio%20Finland"}
        ]
    }
    function test_audio_search_respects_the_selected_field(data) {
        const page = openPage()
        page.getStations(data.by, data.query)
        const req = requests[requests.length - 1]
        verify(req.url.includes("/stations/search?") && req.url.includes("&" + data.facet), req.url)
        verify(req.url.includes("bitrateMin=") && req.url.includes("bitrateMax="), req.url)
        req.answer([station("lo", "128 kb/s", "MP3", 128), station("hi", "320 kb/s", "MP3", 320000)])
        compare(page.view.count, 1)
        compare(page.view.model.get(0).bitrate, 128)
    }

    function test_flac_pages_continue_at_the_start_of_the_ogg_list() {
        const page = openPage()
        page.limit = 2
        page.getStations("byname", "FLAC")
        let req = requests[requests.length - 1]
        const studio = station("studio", "Studio", "FLAC", 0)
        verify(req.url.includes("&codec=FLAC"))
        req.answer([studio, station("live", "Live", "FLAC", 1200)])
        page.loadMore()
        req = requests[requests.length - 1]
        verify(req.url.includes("&codec=FLAC") && req.url.includes("offset=2"), req.url)
        req.answer([])
        tryVerify(() => requests[requests.length - 1].url.includes("codec=OGG"))
        req = requests[requests.length - 1]
        verify(req.url.includes("name=FLAC") && req.url.includes("offset=0"), req.url)
        req.answer([studio, station("trance", "Club 80 FLAC", "OGG", 6144)])
        compare(page.view.count, 3)
        compare(page.view.model.get(2).bitrate, 6144)
        page.loadMore()
        req = requests[requests.length - 1]
        verify(req.url.includes("codec=OGG") && req.url.includes("offset=2"), req.url)
        req.answer([station("wrong", "FLAC radio", "MP3", 128)])
        compare(page.view.count, 3)
        verify(!findChild(page, "moreAudioResults").visible)
    }

    function test_empty_flac_list_and_failed_ogg_page_leave_a_retry() {
        const page = openPage()
        page.getStations("byname", "FLAC")
        requests[requests.length - 1].answer([])
        tryVerify(() => requests[requests.length - 1].url.includes("codec=OGG"))
        // The last automatic retry fails. The same page must remain reachable.
        page._pageFailures = 3
        requests[requests.length - 1].answer(null, 503)
        const notice = findChild(page, "audioPageError")
        verify(notice.visible && notice.text.includes("Error"))
        const more = findChild(page, "moreAudioResults")
        verify(more.visible && more.enabled)
        more.clicked()
        const req = requests[requests.length - 1]
        verify(req.url.includes("offset=0") && req.url.includes("codec=OGG"), req.url)
        req.answer([station("one", "One FLAC", "OGG", 1200)])
        compare(page.view.count, 1)
        verify(!notice.visible)
    }

    function test_replaced_flac_query_cannot_start_its_ogg_page() {
        const page = openPage()
        page.getStations("byname", "FLAC")
        requests[requests.length - 1].answer([])
        page.getStations("byname", "HitMix")
        const n = requests.length
        requests[n - 1].answer([station("hit", "HitMix", "AAC", 0)])
        wait(60)
        compare(requests.length, n)
        compare(page.view.model.get(0).name, "HitMix")
    }

    readonly property string invitation: "Search radio stations from around the world by name, country, language or tags."
    function labelled(item, text) {
        if (item.text === text) return item
        for (const child of item.children || []) {
            const hit = labelled(child, text)
            if (hit) return hit
        }
        return null
    }
    function invited(page) {
        const line = labelled(page.view, invitation)
        return !!line && line.visible
    }

    // The page was blank until the server list arrived.
    function test_an_empty_page_says_what_can_be_found_until_stations_come() {
        const page = openPage()
        verify(invited(page), "the page has nothing on it")
        const line = labelled(page.view, invitation)
        wait(50)
        const middle = line.mapToItem(page.view, line.width / 2, line.height / 2)
        verify(Math.abs(middle.x - page.view.width / 2) < 2, "off centre across: " + middle.x)
        verify(Math.abs(middle.y - page.view.height / 2) < 2, "off centre down: " + middle.y)
        verify(line.width <= page.view.width)
        requests[0].answer({}, 500)
        requests[requests.length - 1].answer([station("top", "Top", "AAC", 128)])
        tryCompare(page.view, "count", 1)
        verify(!invited(page), "it stayed over the stations")
    }

    function test_an_error_is_all_the_empty_page_says() {
        const page = openPage()
        requests[0].answer({}, 500)
        for (let tries = 0; tries < 3; tries++) {
            const asked = requests.length
            requests[asked - 1].answer({}, 500)
            wait(50)
        }
        verify(labelled(page.view, "Error: Could not connect to API servers").visible)
        verify(!invited(page), "the invitation stood under the error")
    }

    function test_the_invitation_goes_when_a_search_starts() {
        const page = openPage()
        verify(invited(page))
        page.getStations("byname", "Jazz")
        verify(!invited(page), "it stayed while the search ran")
        requests[requests.length - 1].answer([])
        verify(!invited(page), "it came back over an empty result")
    }
}

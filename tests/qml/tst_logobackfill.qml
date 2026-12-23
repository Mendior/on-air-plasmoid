// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// The popup's logo lookups against a stand-in directory, stand-in station
// servers and a clock the test turns: which station is asked when, how many
// at once, and when a find reaches the saved list. Nothing goes to a network.
import QtQuick
import QtTest
import "../../package/contents/ui"
import "../../package/contents/ui/DoorLogic.js" as DoorLogic

TestCase {
    id: tc
    name: "LogoBackfill"

    Component { id: backfillComp; LogoBackfill {} }
    Component { id: huntComp; LogoHunt {} }
    Component { id: cfgComp; QtObject { property string servers: "[]" } }

    // ── the clock ────────────────────────────────────────────────────────
    property int now: 0
    property var events: []

    function later(ms, run) {
        const event = { at: now + ms, run: run, off: false }
        events.push(event)
        return event
    }
    // What the event loop owes: callLater chains and pictures being read.
    function settle() {
        for (let i = 0; i < 5; ++i) {
            wait(1)
            const ruler = backfill ? findChild(backfill, "logoRuler") : null
            if (ruler) tryVerify(() => ruler.status !== Image.Loading, 5000)
        }
    }
    function advance(ms) {
        const end = now + ms
        settle()
        for (;;) {
            let next = -1
            for (let i = 0; i < events.length; ++i)
                if (events[i].at <= end && (next < 0 || events[i].at < events[next].at)) next = i
            if (next < 0) break
            const event = events.splice(next, 1)[0]
            if (event.off) continue
            now = event.at
            event.run()
            settle()
        }
        now = end
    }
    // The component's own timers tick on this clock instead of the real one.
    function drive(timer) {
        if (!timer) return
        const ms = timer.interval
        let due = null
        timer.interval = 3600000
        timer.runningChanged.connect(function() {
            if (due) due.off = true
            due = timer.running ? tc.later(ms, function() { timer.stop(); timer.triggered() }) : null
        })
    }

    // ── the directory and the stations' servers ──────────────────────────
    property var records: ({})     // uuid -> directory record
    property var pages: ({})       // url -> {status, text, bytes}; anything else is a 404
    property var hosts: ({})       // host -> "silent" | "no such name"
    property var asked: []         // {at, uuid} for every directory question
    property var opened: []        // {at, url} for every request to a station's server
    property var stored: []        // {at} for every write to the saved list
    property int busy: 0           // requests out
    property int peak: 0
    property int syncs: 0
    property int latency: 1000     // the directory's
    property var listings: ({})    // station name -> directory search answer
    property var cache: ({})       // logo address -> what is on disk for it
    property var cfg: null
    property var hunt: null
    property var backfill: null

    function began() { busy++; peak = Math.max(peak, busy) }

    function fakeRequest() {
        const x = {
            readyState: 0, status: 0, responseText: "", response: null, responseURL: "",
            responseType: "", LOADING: 3, DONE: 4, url: "", onreadystatechange: null,
            open: function(method, url) { x.url = url; x.readyState = 1 },
            setRequestHeader: function() {},
            send: function() {
                tc.opened.push({ at: tc.now, url: x.url })
                tc.began()
                const mode = tc.hosts[x.url.split("/")[2]]
                if (mode === "silent") return
                const reply = mode ? null : (tc.pages[x.url] || { status: 404, text: "Not Found" })
                tc.later(mode ? 100 : 1000, function() { x.finish(reply) })
            },
            abort: function() { x.finish(null) },
            // null: nobody answered.
            finish: function(reply) {
                if (x.readyState === 4) return
                tc.busy--
                x.readyState = 4
                x.status = reply ? reply.status : 0
                x.responseText = reply && reply.text || ""
                x.response = reply && reply.bytes ? new Uint8Array(reply.bytes).buffer : null
                x.responseURL = reply ? x.url : ""
                if (x.onreadystatechange) x.onreadystatechange()
            }
        }
        return x
    }

    // As main.qml's: a find lands only on the row as it was when asked, and
    // the write reaches the lookups the way the saved list's handler does.
    function store(found) {
        const rows = JSON.parse(cfg.servers)
        let changed = false
        for (const row of rows) {
            const result = found[DoorLogic.logoKey(row)]
            if (!result || (row.favicon || "") !== result.before || row.favicon === result.url) continue
            row.favicon = result.url
            changed = true
        }
        if (!changed) return
        stored.push({ at: now })
        cfg.servers = JSON.stringify(rows)
        if (!backfill.storing) syncs++
        backfill.listChanged()
    }

    function fakeApp() {
        return {
            _rbFetch: function(path, ms, done) {
                const uuid = decodeURIComponent(path.split("/").pop())
                tc.asked.push({ at: tc.now, uuid: uuid })
                tc.began()
                const search = /search\?name=([^&]*)/.exec(path)
                const found = search ? tc.listings[decodeURIComponent(search[1])] || []
                                     : (tc.records[uuid] ? [tc.records[uuid]] : [])
                tc.later(tc.latency, function() {
                    tc.busy--
                    done({ status: 200, responseText: JSON.stringify(found) })
                })
            },
            _faviconStore: function(found) { tc.store(found) },
            syncFavicons: function() { tc.syncs++ },
            _armXhrTimeout: function(xhr, ms) { return tc.later(ms, function() { xhr.abort() }) },
            _clearXhrTimeout: function(guard) { if (guard) guard.off = true }
        }
    }

    function init() {
        now = 0; events = []; records = ({}); pages = ({}); hosts = ({}); listings = ({}); cache = ({})
        backfill = null
        asked = []; opened = []; stored = []; busy = 0; peak = 0; syncs = 0; latency = 1000
        cfg = createTemporaryObject(cfgComp, tc)
        const app = fakeApp()
        hunt = createTemporaryObject(huntComp, tc, { app: app, makeRequest: fakeRequest })
        backfill = createTemporaryObject(backfillComp, tc,
            { app: app, cfg: cfg, hunt: hunt, connected: true, metered: false })
        verify(backfill)
        drive(findChild(backfill, "logoSettle"))
        drive(findChild(backfill, "logoGather"))
    }

    // ── fixtures ─────────────────────────────────────────────────────────
    function be32(n) { return [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255] }
    function png(w, h) {
        return [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]
            .concat(be32(w), be32(h), [8, 6, 0, 0, 0, 0, 0, 0, 0])
    }
    function home(n) { return "https://station" + n + ".example/" }
    // Station n: a saved row with no logo, and its directory record.
    //   "listed"  the directory has the logo
    //   "page"    only the homepage does
    //   "silent"  the homepage's server says nothing
    //   "gone"    the homepage's name does not exist
    function station(n, kind) {
        const record = { stationuuid: "u" + n, favicon: "", homepage: home(n) }
        if (kind === "listed") record.favicon = home(n) + "listed.png"
        if (kind === "silent") hosts["station" + n + ".example"] = "silent"
        if (kind === "gone") hosts["station" + n + ".example"] = "no such name"
        if (kind === "page") {
            pages[home(n)] = { status: 200, text: '<link rel="icon" href="/logo.png">' }
            pages[home(n) + "logo.png"] = { status: 200, bytes: png(180, 180) }
        }
        records["u" + n] = record
        return { name: "Station " + n, hostname: "https://stream.example/" + n, uuid: "u" + n,
                 favicon: "", active: true }
    }
    function list(rows) { cfg.servers = JSON.stringify(rows) }
    function rows() { return JSON.parse(cfg.servers) }
    function logo(n) { return rows().find(row => row.uuid === "u" + n).favicon }

    // ── a find reaches the list ──────────────────────────────────────────
    function test_a_find_is_saved_while_another_station_is_still_asked() {
        list([station(1, "listed"), station(2, "silent")])
        backfill.settle()
        advance(12000 + 1000)     // the settle beat, then the directory's answer
        advance(2000)
        compare(logo(1), home(1) + "listed.png", "found, and two seconds later not on the list")
    }

    function test_finds_within_a_second_are_one_write() {
        latency = 100
        list([station(1, "listed"), station(2, "listed"), station(3, "listed")])
        backfill.settle()
        advance(60000)
        compare(rows().map(row => row.favicon),
                [1, 2, 3].map(n => home(n) + "listed.png"))
        compare(stored.length, 1, "the list was rewritten once for every station")
    }

    // The cache downloads every logo not yet on disk: asked for after each
    // write it would start them all again.
    function test_the_cache_is_filled_once_when_the_lookups_are_through() {
        list([station(1, "listed"), station(2, "silent")])
        backfill.settle()
        advance(15000)
        compare(logo(1), home(1) + "listed.png")
        compare(syncs, 0, "a sync in the middle of the run")
        advance(120000)
        compare(syncs, 1)
    }

    // ── dead pages hold nothing up ───────────────────────────────────────
    // Twenty stations without a logo, five of whose homepages answer nobody,
    // and every answer that does come takes a second. Counted from the start
    // of the looking, after the 12 s the list is left to settle.
    function test_twenty_stations_with_five_dead_pages_data() {
        const data = []
        for (const dead of ["silent", "gone"])
            for (const order of [{ tag: "first", at: [1, 2, 3, 4, 5] },
                                 { tag: "spread", at: [2, 6, 10, 14, 18] },
                                 { tag: "last", at: [16, 17, 18, 19, 20] }])
                data.push({ tag: dead + " " + order.tag, dead: dead, at: order.at })
        return data
    }
    function test_twenty_stations_with_five_dead_pages(data) {
        const all = []
        for (let n = 1; n <= 20; ++n)
            all.push(station(n, data.at.indexOf(n) >= 0 ? data.dead : "page"))
        list(all)
        backfill.settle()
        advance(12000 + 40000)
        const missing = []
        for (let n = 1; n <= 20; ++n)
            if (data.at.indexOf(n) < 0 && logo(n) !== home(n) + "logo.png") missing.push(n)
        compare(missing, [], "not on the list 40 s after the looking began")
        verify(peak <= 3, peak + " requests were out at once")
        for (const n of data.at)
            compare(opened.filter(o => o.url.indexOf(home(n)) === 0).map(o => o.url), [home(n)],
                    "a server that answered nobody was asked again")
    }

    function test_three_stations_are_looked_up_at_a_time() {
        const all = []
        for (let n = 1; n <= 9; ++n) all.push(station(n, "silent"))
        list(all)
        backfill.settle()
        advance(12000 + 500)
        compare(asked.length, 3, "asked at once: " + asked.length)
        advance(120000)
        compare(asked.length, 9)
        compare(peak, 3)
    }

    // ── the station the listener adds ────────────────────────────────────
    function add(n, kind) {
        const all = rows()
        all.push(station(n, kind))
        list(all)
        backfill.listChanged()
    }
    function silentStations(count) {
        const all = []
        for (let n = 1; n <= count; ++n) all.push(station(n, "silent"))
        list(all)
    }

    function test_a_station_just_added_is_looked_up_at_once_data() {
        return [
            { tag: "while the list settles", after: 3000 },
            { tag: "while three dead pages are waited for", after: 12000 + 2000 }
        ]
    }
    function test_a_station_just_added_is_looked_up_at_once(data) {
        silentStations(9)
        backfill.settle()
        advance(data.after)
        add(10, "listed")
        advance(1000)
        verify(asked.some(q => q.uuid === "u10"), "not asked a second after being added")
        advance(2000)
        compare(logo(10), home(10) + "listed.png")
    }

    // Stations added together keep to the three, ahead of the list.
    function test_stations_added_together_go_first_and_three_at_a_time() {
        silentStations(6)
        backfill.settle()
        advance(2000)
        const all = rows()
        for (let n = 7; n <= 12; ++n) all.push(station(n, "listed"))
        list(all)
        backfill.listChanged()
        advance(999)              // before the first answers
        compare(asked.map(q => q.uuid), ["u7", "u8", "u9"])
        advance(2001)
        compare(asked.map(q => q.uuid), ["u7", "u8", "u9", "u10", "u11", "u12"])
        compare(peak, 3)
    }

    function test_startup_and_a_returning_network_wait_twelve_seconds() {
        list([station(1, "listed")])
        backfill.settle()
        advance(11999)
        compare(asked.length, 0)
        advance(2001)
        compare(asked.length, 1)
        // Added while the network is away: it waits for the network and the beat.
        backfill.connected = false
        add(2, "listed")
        advance(30000)
        compare(asked.length, 1)
        backfill.connected = true
        backfill.settle()
        advance(11999)
        compare(asked.length, 1)
        advance(2001)
        compare(asked.map(q => q.uuid), ["u1", "u2"])
    }

    // ── a poor logo gets a better one ────────────────────────────────────
    // Real pictures, as the cache holds them: grey PNGs of each size.
    readonly property var pictures: ({
        "32x32": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAAAAABWESUoAAAAFklEQVR42mNoIAAYRhWMKhhVMFIVAABCAAAfN5c2AAAAAABJRU5ErkJggg==",
        "125x36": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAH0AAAAkCAAAAACBamrGAAAAKklEQVR42u3NMQEAAAwCIKMb3QS790AB0k+x2+12u91ut9vtdrvdbrcfBjn2ynl8cKRZAAAAAElFTkSuQmCC",
        "300x100": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAASwAAABkCAAAAAAZalIcAAAAnUlEQVR42u3QMQEAAAwCIKMb3Qr79kAEUs6iQJYsWbJkyVIgS5YsWbJkKZAlS5YsWbIUyJIlS5YsWQpkyZIlS5YsBbJkyZIlS5YCWbJkyZIlS4EsWbJkyZKlQJYsWbJkyVIgS5YsWbJkKZAlS5YsWbIUyJIlS5YsWQpkyZIlS5YsBbJkyZIlS5YCWbJkyZIlS4EsWbJkyZKlQJasbwNHfptnSKjBVQAAAABJRU5ErkJggg==",
        "64x64": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAAAAACPAi4CAAAAKUlEQVR42u3MQREAAAwCIKMb3RD77SAA6VEEAoFAIBAIBAKBQCAQfA8G320AeXC6efoAAAAASUVORK5CYII=",
        "128x64": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAIAAAABACAAAAAD3vSCjAAAAOUlEQVR42u3OIQEAAAACIKc73RkWWEB6FgEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAYF3YD8hAPGXywdFAAAAAElFTkSuQmCC",
        "180x180": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAALQAAAC0CAAAAAAYplnuAAAAmElEQVR42u3OAQ0AAAwCIKMb3Rr/BglIH4q0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS09EUDDpRLsrKkZqMAAAAASUVORK5CYII="
    })

    // Station n showing the logo its directory record lists, `size` on disk,
    // while its homepage names a 180 px square.
    function poorStation(n, size) {
        const row = station(n, "page")
        row.favicon = records["u" + n].favicon = home(n) + "small.png"
        cache[row.favicon] = pictures[size]
        return row
    }
    function start(all) {
        list(all)
        backfill.cached = cache
        backfill.settle()
        advance(12000)
    }

    function test_a_poor_logo_gets_the_homepages_square_icon_data() {
        return [
            { tag: "32x32", size: "32x32", better: true },
            { tag: "a strip", size: "125x36", better: true },
            { tag: "wider than two to one", size: "300x100", better: true },
            { tag: "64 px is enough", size: "64x64", better: false },
            { tag: "two to one is not over", size: "128x64", better: false },
            { tag: "a large square", size: "180x180", better: false }
        ]
    }
    function test_a_poor_logo_gets_the_homepages_square_icon(data) {
        start([poorStation(1, data.size)])
        advance(10000)
        compare(logo(1), home(1) + (data.better ? "logo.png" : "small.png"))
        compare(asked.length, data.better ? 1 : 0, "a good logo needs no question")
        compare(opened.length > 0, data.better)
    }

    function test_a_logo_the_listener_typed_in_is_never_replaced() {
        const row = poorStation(1, "32x32")
        row.favicon = "https://mine.example/me.png"
        cache[row.favicon] = pictures["32x32"]
        start([row])
        advance(60000)
        compare(logo(1), "https://mine.example/me.png")
        compare(opened.length, 0, "the homepage was asked anyway")
    }

    function test_the_old_logo_stays_when_nothing_better_is_there_data() {
        return [
            { tag: "96 px", w: 96, h: 96 },
            { tag: "a banner", w: 1200, h: 630 },
            { tag: "not there", w: 0, h: 0 }
        ]
    }
    function test_the_old_logo_stays_when_nothing_better_is_there(data) {
        const row = poorStation(1, "32x32")
        if (data.w) pages[home(1) + "logo.png"] = { status: 200, bytes: png(data.w, data.h) }
        else delete pages[home(1) + "logo.png"]
        start([row])
        advance(60000)
        compare(logo(1), home(1) + "small.png")
        verify(opened.length > 0, "the homepage was not asked at all")
        const questions = opened.length
        backfill.settle()
        advance(60000)
        compare(opened.length, questions, "asked again in the same session")
        compare(asked.length, 1)
    }

    function test_a_homepage_nobody_answers_leaves_the_logo() {
        const row = poorStation(1, "32x32")
        hosts["station1.example"] = "silent"
        start([row])
        advance(60000)
        compare(logo(1), home(1) + "small.png")
        compare(opened.map(o => o.url), [home(1)])
    }

    function test_a_metered_link_looks_for_no_better_logo() {
        backfill.metered = true
        start([poorStation(1, "32x32")])
        advance(60000)
        compare(asked.length, 0)
        compare(opened.length, 0)
    }

    // The cache is filled by a sync, after the lookups have had their beat.
    function test_a_logo_that_reaches_the_cache_later_is_judged_then() {
        list([poorStation(1, "32x32")])
        backfill.settle()
        advance(20000)
        compare(asked.length, 0)
        backfill.cached = cache
        advance(10000)
        compare(logo(1), home(1) + "logo.png")
    }

    function test_a_row_without_a_directory_id_is_judged_by_its_name() {
        const row = poorStation(1, "32x32")
        row.uuid = ""
        listings[row.name] = [{ name: row.name, url: row.hostname, favicon: row.favicon, homepage: home(1) }]
        start([row])
        advance(10000)
        compare(rows()[0].favicon, home(1) + "logo.png")
    }

    // One question per station: the second look reuses the first's answer.
    function test_a_logo_just_found_is_bettered_without_asking_again() {
        const row = poorStation(1, "32x32")
        row.favicon = ""
        start([row])
        advance(8000)
        compare(logo(1), home(1) + "small.png")
        backfill.cached = cache
        advance(20000)
        compare(logo(1), home(1) + "logo.png")
        compare(asked.length, 1, "the directory was asked about the same station twice")
    }

    function test_what_the_listener_did_before_the_write_stays() {
        list([station(1, "listed"), station(2, "listed"), station(3, "listed")])
        backfill.settle()
        advance(12000 + 1000)     // answers in, the write still to come
        const edited = rows()
        edited[0].favicon = "https://mine.example/me.png"
        edited.splice(1, 1)
        list(edited)
        backfill.listChanged()
        advance(60000)
        compare(rows().map(row => row.favicon),
                ["https://mine.example/me.png", home(3) + "listed.png"])
    }
}

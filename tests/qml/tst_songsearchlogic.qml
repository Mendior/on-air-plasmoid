// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import QtQuick.Controls
import QtTest
import "../../package/contents/ui" as UI
import "../../package/contents/ui/SongSearchLogic.js" as SongSearchLogic

TestCase {
    id: test
    name: "LiveSongs"
    width: 640; height: 480
    visible: true
    when: windowShown
    readonly property string baseId: "c2464ff0-5841-43be-9a1d-00000000000"
    property var observed: []
    property var requests: []
    property var captures: []
    // Most of the thirteen languages need more room than English does.
    property bool longer: false
    function i18n(value, arg) {
        const text = longer ? value + " " + value : value
        return arg === undefined ? text : text.replace("%1", String(arg))
    }
    function track(n, name, artist, title, rate, age) {
        return { station: {id: baseId + n, name: name, stream_url: "https://radio.example.org/" + n,
                bitrate: rate, codec: "MP3", country: "FI", recordability: "recordable"},
            classification: "song", artist: artist, title: title,
            confirmed_at: new Date(Date.now() - age * 1000).toISOString() }
    }
    UI.LiveSongSearch {
        id: dialog
        parent: test
        onListen: (station, artist, title) => { test.observed.push([station, artist, title]) }
        function startCapture(station, query, artist, title) { test.captures.push([station.stationuuid, query, artist, title]) }
        function makeRequest() {
            var fake = {status: 200, readyState: 0, responseText: "", responseURL: "",
                onreadystatechange: null, open: function(method, url) { this.responseURL = url },
                send: function() { test.requests.push(this) }, abort: function() {},
                getResponseHeader: function(key) { return "10" }}
            return fake
        }
    }
    function init() { observed = []; requests = []; captures = []; dialog.open(); tryCompare(dialog,"opened",true) }
    function cleanup() { dialog.close(); tryCompare(dialog,"visible",false); longer = false; width = 640 }
    function finish(req, body, status) {
        req.status = status; req.responseText = JSON.stringify(body); req.readyState = 4
        if (req.onreadystatechange) req.onreadystatechange()
    }
    function test_dialog_composites_its_backdrop_only_while_visible() {
        // A station icon can repaint while results expire. Keep the themed
        // backdrop as one surface throughout the lifetime of the open popup.
        compare(dialog.background.layer.enabled, true)
        dialog.close()
        tryCompare(dialog, "visible", false)
        compare(dialog.background.layer.enabled, false)
        dialog.open()
        tryCompare(dialog, "opened", true)
        compare(dialog.background.layer.enabled, true)
    }
    function test_search_only_song_fields_and_order_real_artist_by_bitrate() {
        const a = track(1,"Queen FM","Sting","Fragile",320,1)
        const b = track(2,"Zen","Queen","Innuendo",128,4)
        const c = track(3,"Zen Two","Queen","Radio Ga Ga",320,7)
        const d = track(4,"Zen Three","Queen","Breakthru",null,10)
        const e = track(5,"Zen Four","ABBA","Dancing Queen",320,2)
        const f = track(6,"Expired","Queen","Radio Ga Ga",320,200)
        const g = track(7,"Unsafe","Queen","Radio Ga Ga",320,1)
        g.station.stream_url = "http://127.0.0.1:55/"
        const h = track(8,"Ad","Queen","Sale",320,1); h.classification = "ad_break"
        const results = SongSearchLogic.results({data:[a,b,c,d,e,f,g,h]}, "queen", Date.now())
        compare(results.map(x=>x.station.name).join("|"), "Zen Two|Zen|Zen Three|Zen Four")
        compare(results[2].station.bitrate, 0)
        compare(SongSearchLogic.results({data:[c]}, "queen ga ga", Date.now()).length, 1)
        compare(SongSearchLogic.results({data:[c]}, "queenzzz", Date.now()).length, 0)
    }
    function test_the_recent_broadcast_wins_over_a_higher_bitrate() {
        const now = Date.now()
        const late = track(1, "Late", "Modern Talking", "Cheri Cheri Lady", 320, 104)
        const fresh = track(2, "Fresh", "Modern Talking", "Atlantis Is Calling", 128, 4)
        const blocked = track(3, "Unavailable", "Modern Talking", "Brother Louie", 320, 2)
        blocked.station.recordability = "stream_only"
        const songs = [late, blocked, fresh]
        const found = () => SongSearchLogic.results({data: songs}, "modern talking", now)
        compare(found().map(x => x.station.name), ["Fresh", "Late", "Unavailable"])
        late.confirmed_at = fresh.confirmed_at
        late.started_at = new Date(now - 204000).toISOString()
        fresh.started_at = new Date(now - 17000).toISOString()
        compare(found()[0].station.name, "Fresh", "a newer song still has time to play")
        fresh.started_at = late.started_at
        compare(found()[0].station.name, "Late", "otherwise prefer better sound")
    }
    function test_same_stream_uses_the_latest_report_before_filtering_the_artist() {
        const older = track(1, "Old", "Modern Talking", "Jet Airliner", 320, 116)
        const newer = track(2, "New", "Modern Talking", "Brother Louie", 128, 3)
        newer.station.stream_url = older.station.stream_url
        const found = () => SongSearchLogic.results({data:[older, newer]}, "Modern Talking", Date.now())
        compare(found().map(x => x.title), ["Brother Louie"])
        older.confirmed_at = newer.confirmed_at
        older.station.recordability = "stream_only"
        compare(found()[0].station.name, "New")
        older.confirmed_at = new Date(Date.now() - 115000).toISOString()
        older.station.recordability = "recordable"
        newer.artist = "Another band"
        compare(found().length, 0)
    }
    function test_older_confirmation_does_not_start_or_record_a_station() {
        const song = track(1, "Disco", "Modern Talking", "Brother Louie", 192, 2)
        song.station.is_hls = false
        for (const record of [false, true]) {
            dialog.search("modern talking")
            finish(requests[requests.length - 1], {data:[song]}, 200)
            dialog.selectMatch(dialog.matches[0], record)
            const cached = track(1, "Disco", "Modern Talking", "Brother Louie", 192, 87)
            cached.station.is_hls = false
            finish(requests[requests.length - 1], cached, 200)
            compare(observed.length, 0)
            compare(captures.length, 0)
            compare(dialog.matches.length, 0)
        }
    }
    function test_station_country_and_confirmation_are_visible() {
        const row = track(1, "Disco", "Modern Talking", "You're My Heart, You're My Soul", 192, 31)
        dialog.search("Modern Talking")
        finish(requests[0], {data:[row]}, 200)
        const list = findChild(dialog.contentItem, "liveSongList")
        tryVerify(() => list.itemAtIndex(0) !== null)
        const item = list.itemAtIndex(0)
        const details = findChild(item, "liveSongDetails")
        verify(details !== null, "Missing station details")
        verify(details.text.includes("FI") && details.text.includes("MP3") && details.text.includes("192"))
        const age = findChild(item, "liveSongAge")
        verify(age.visible && /Confirmed 3[0-9] s ago/.test(age.text), age.text)
    }
    function test_the_scrollbar_does_not_cover_the_broadcast_time() {
        const rows = []
        for (let i = 1; i < 10; ++i)
            rows.push(track(i, "Disco " + i, "Modern Talking", "Cheri Cheri Lady", 128, i))
        dialog.search("Modern Talking")
        finish(requests[0], {data:rows}, 200)
        const list = findChild(dialog.contentItem, "liveSongList")
        tryVerify(() => list.contentHeight > list.height && list.itemAtIndex(0) !== null)
        const row = list.itemAtIndex(0)
        const age = findChild(row, "liveSongAge")
        const bar = list.ScrollBar.vertical
        verify(row.width <= bar.x, "row overlaps scrollbar")
        verify(age.mapToItem(list, age.width, 0).x <= bar.x, "age overlaps scrollbar")
    }
    function test_punctuation_in_a_broadcast_title_does_not_hide_the_song_data() {
        return [
            {tag: "a full stop", query: "mr brightside", artist: "The Killers", title: "Mr. Brightside"},
            {tag: "commas and an ampersand", query: "earth wind fire", artist: "Earth, Wind & Fire", title: "September"},
            {tag: "a slash", query: "ac dc", artist: "AC/DC", title: "Thunderstruck"},
            {tag: "an exclamation mark", query: "beatles help", artist: "The Beatles", title: "Help!"},
            {tag: "a hyphen", query: "blink 182", artist: "blink-182", title: "All the Small Things"},
            {tag: "brackets", query: "i can't get no satisfaction", artist: "The Rolling Stones",
             title: "(I Can't Get No) Satisfaction"},
            {tag: "an apostrophe left out", query: "dont stop me now", artist: "Queen", title: "Don't Stop Me Now"},
            {tag: "an apostrophe typed", query: "don't stop me now", artist: "Queen", title: "Dont Stop Me Now"},
            {tag: "a typographic apostrophe", query: "don't stop me now", artist: "Queen", title: "Don\u2019t Stop Me Now"},
            {tag: "an acute accent", query: "you\u00b4re my heart", artist: "Modern Talking", title: "You’re My Heart"},
            {tag: "a reversed quote", query: "you're my heart", artist: "Modern Talking", title: "You‘re My Heart"}
        ]
    }
    function test_punctuation_in_a_broadcast_title_does_not_hide_the_song(data) {
        const row = track(1, "Rock FM", data.artist, data.title, 192, 1)
        const found = SongSearchLogic.results({data: [row]}, data.query, Date.now())
        compare(found.map(x => x.title), [data.title])
    }
    function test_a_word_still_has_to_be_whole_data() {
        return [
            {tag: "half a word", query: "mr bright", found: 0},
            {tag: "the start of a word", query: "bright", found: 0},
            {tag: "two words run together", query: "mrbrightside", found: 0},
            {tag: "the whole word", query: "brightside", found: 1},
            {tag: "another artist", query: "brightside queen", found: 0}
        ]
    }
    function test_a_word_still_has_to_be_whole(data) {
        const row = track(1, "Rock FM", "The Killers", "Mr. Brightside", 192, 1)
        compare(SongSearchLogic.results({data: [row]}, data.query, Date.now()).length, data.found)
    }
    function test_other_scripts_accents_and_typed_punctuation_are_found_as_before() {
        const now = Date.now()
        function found(query, artist, title) {
            return SongSearchLogic.results({data: [track(1, "FM", artist, title, 192, 1)]}, query, now).length
        }
        compare(found("\u043a\u0438\u043d\u043e \u043a\u0440\u043e\u0432\u0438",
                      "\u041a\u0438\u043d\u043e", "\u0413\u0440\u0443\u043f\u043f\u0430 \u043a\u0440\u043e\u0432\u0438"), 1)
        compare(found("beyonce halo", "Beyonc\u00e9", "Halo"), 1)
        compare(found("AC/DC", "AC/DC", "Back in Black"), 1)
        compare(found("!!", "!!!", "Slyd"), 0, "punctuation alone asks for nothing")
    }
    function test_the_artist_asked_for_leads_whatever_its_punctuation() {
        const cover = track(1, "Tribute FM", "Various", "AC DC Medley", 320, 1)
        const band = track(2, "Rock FM", "AC/DC", "Thunderstruck", 128, 1)
        const found = SongSearchLogic.results({data: [cover, band]}, "ac dc", Date.now())
        compare(found.map(x => x.station.name), ["Rock FM", "Tribute FM"])
    }
    function test_a_song_is_the_same_song_under_either_apostrophe() {
        const r = track(1, "Rock FM", "Queen", "Don't Stop Me Now", 192, 1)
        dialog.search("dont stop me now"); finish(requests[0], {data: [r]}, 200)
        compare(dialog.matches.length, 1)
        dialog.selectMatch(dialog.matches[0])
        finish(requests[1], track(1, "Rock FM", "Queen", "Don\u2019t Stop Me Now!", 192, 1), 200)
        compare(observed.length, 1, dialog.message)
        compare(observed[0][2], "Don\u2019t Stop Me Now!")
    }
    function test_no_background_query_and_old_answers_cannot_replace_current_song() {
        compare(requests.length, 0)
        dialog.search("Queen"); compare(requests.length,1)
        const old = requests[0]
        dialog.search("Sting"); compare(requests.length,2)
        finish(old,{data:[track(1,"Old","Queen","Radio Ga Ga",320,1)]},200)
        finish(requests[1],{data:[track(2,"Now","Sting","Fragile",128,1)]},200)
        compare(dialog.matches.length,1); compare(dialog.matches[0].artist,"Sting")
        dialog.selectMatch(dialog.matches[0]); compare(requests.length,3)
        finish(requests[2],track(2,"Now","Sting","Desert Rose",128,1),200)
        compare(observed.length,0)
        compare(dialog.matches.length,0)
    }
    // The list hands a row over as a copy of the one the search stored.
    function test_a_station_that_moved_on_leaves_the_list_data() {
        return [
            {tag: "its row clicked", click: true},
            {tag: "its row handed over as a copy", click: false}
        ]
    }
    function test_a_station_that_moved_on_leaves_the_list(data) {
        const first = track(1, "First FM", "Queen", "Innuendo", 320, 1)
        const second = track(2, "Second FM", "Queen", "Breakthru", 128, 1)
        dialog.search("Queen"); finish(requests[0], {data: [first, second]}, 200)
        compare(dialog.matches.map(row => row.station.name), ["First FM", "Second FM"])
        if (data.click) {
            const list = findChild(dialog.contentItem, "liveSongList")
            tryVerify(() => list.itemAtIndex(0) !== null)
            mouseClick(list.itemAtIndex(0))
        } else {
            dialog.selectMatch(JSON.parse(JSON.stringify(dialog.matches[0])))
        }
        compare(requests.length, 2)
        verify(requests[1].responseURL.indexOf(first.station.id) > 0, requests[1].responseURL)
        finish(requests[1], track(1, "First FM", "Sting", "Fragile", 320, 1), 200)
        compare(observed.length, 0)
        compare(dialog.matches.map(row => row.station.name), ["Second FM"])
    }
    function test_confirm_again_before_tuning_and_refuse_a_denied_capture() {
        const r=track(1,"Working radio","Queen","Innuendo",192,10)
        dialog.search("Queen"); compare(requests.length,1); finish(requests[0],{data:[r]},200)
        compare(dialog.matches.length,1);dialog.selectMatch(dialog.matches[0])
        compare(requests.length,2);const denied=track(1,"Working radio","Queen","Innuendo",192,2)
        denied.station.recordability="stream_only"; finish(requests[1],denied,200)
        compare(observed.length,0)
        dialog.search("Queen"); finish(requests[2],{data:[r]},200);dialog.selectMatch(dialog.matches[0])
        finish(requests[3],r,200);compare(observed.length,1);compare(observed[0][0].bitrate,192)
        compare(observed[0][2],"Innuendo")
    }
    // The directory's own quota window is a day at most. A longer wait is
    // a mistake at its end, and it used to hold until the next login.
    readonly property double noon: Date.UTC(2026, 10, 30, 12, 0, 0)
    function test_a_retry_after_is_honoured_up_to_a_day_data() {
        const minute = 60000, day = 86400000
        return [
            {tag: "seconds", header: "10", wait: 10000},
            {tag: "no wait", header: "0", wait: 0},
            {tag: "a whole day of seconds", header: "86400", wait: day},
            {tag: "a second past a day", header: "86401", wait: day},
            {tag: "an absurd number", header: "999999999", wait: day},
            {tag: "more digits than a number holds", header: "9".repeat(400), wait: day},
            {tag: "a date half an hour ahead", header: new Date(noon + 30 * minute).toUTCString(), wait: 30 * minute},
            {tag: "a date years ahead", header: "Wed, 01 Jan 2031 00:00:00 GMT", wait: day},
            {tag: "a date in the past", header: "Wed, 01 Jan 2020 00:00:00 GMT", wait: minute},
            {tag: "no header", header: null, wait: minute},
            {tag: "nonsense", header: "soon", wait: minute}
        ]
    }
    function test_a_retry_after_is_honoured_up_to_a_day(data) {
        compare(SongSearchLogic.retryTime(data.header, noon) - noon, data.wait)
    }
    function test_zz_retry_after_throttles_even_after_reopening() {
        dialog.search("Queen"); compare(requests.length,1);finish(requests[0],{},429)
        dialog.close();tryCompare(dialog,"visible",false);dialog.open();tryCompare(dialog,"opened",true)
        dialog.search("Sting");compare(requests.length,1);verify(dialog.message.length>0)
    }
    function test_multiword_query_and_redirect_to_another_endpoint() {
        const r = track(1, "Beatles radio", "The Beatles", "Help!", 192, 1)
        dialog.search("The Beatles")
        const req = requests[0]
        verify(req.responseURL.indexOf("The%20Beatles") > 0)
        req.responseURL = req.responseURL.replace("The%20Beatles", "The Beatles")
        finish(req, {data: [r]}, 200)
        compare(dialog.matches.length, 1)
        dialog.search("The Beatles")
        requests[1].responseURL = "https://other.example.org/v1/now-playing/search?q=The Beatles"
        finish(requests[1], {data: [r]}, 200)
        compare(dialog.matches.length, 0)
    }
    // The popup opens 378 px wide and can be drawn down to 288. Whatever
    // the dialog shows has to stay inside it, and a row is for its title.
    function pastTheEdge(item, content, depth) {
        const out = []
        for (let i = 0; i < item.children.length; ++i) {
            const child = item.children[i]
            if (!child.visible || child.width <= 0) continue
            const at = child.mapToItem(content, 0, 0)
            const drawn = typeof child.paintedWidth === "number" ? Math.max(child.width, child.paintedWidth) : child.width
            if (at.x < -0.5 || at.x + drawn > content.width + 0.5)
                out.push(String(child).split("(")[0] + " " + Math.round(at.x) + ".." + Math.round(at.x + drawn))
            // What a clipping item holds cannot be drawn outside it.
            if (depth > 0 && !child.clip) out.push(...pastTheEdge(child, content, depth - 1))
        }
        return out
    }
    function test_the_dialog_keeps_inside_its_width_data() {
        return [
            {tag: "378 px", width: 378, longer: false},
            {tag: "288 px", width: 288, longer: false},
            {tag: "378 px in a longer language", width: 378, longer: true},
            {tag: "288 px in a longer language", width: 288, longer: true}
        ]
    }
    function test_the_dialog_keeps_inside_its_width(data) {
        dialog.close(); tryCompare(dialog, "visible", false)
        longer = data.longer
        width = data.width
        dialog.open(); tryCompare(dialog, "opened", true)
        compare(dialog.width, data.width)
        const r = track(1, "FM Club", "Queen", "One Vision", 192, 3)
        r.station.is_hls = false
        dialog.search("Queen"); finish(requests[0], {data: [r]}, 200)
        const content = dialog.contentItem, list = findChild(content, "liveSongList")
        tryVerify(() => list.itemAtIndex(0) !== null)
        const row = list.itemAtIndex(0), record = findChild(row, "recordNextMatch")
        verify(record.visible, "a direct MP3 station offers the recording")
        compare(record.Accessible.name, i18n("Record next match"), "the button no longer says what it does")
        compare(record.ToolTip.text, i18n("Record next match"))
        waitForRendering(content)
        verify(content.width <= dialog.availableWidth + 0.5, "content " + content.width + " of " + dialog.availableWidth)
        compare(pastTheEdge(content, content, 3), [])
        const title = findChild(row, "liveSongTitle")
        verify(title.width >= row.width * 0.6, "the title has " + Math.round(title.width) + " px of a " + Math.round(row.width) + " px row")
    }
    function test_next_match_requires_a_confirmed_direct_mp3_without_tuning() {
        const r=track(1,"FM Club","Queen","One Vision",192,3)
        r.station.is_hls=false
        dialog.search("Queen"); finish(requests[0],{data:[r]},200)
        compare(dialog.matches.length,1)
        dialog.selectMatch(dialog.matches[0],true)
        compare(requests.length,2)
        r.station.is_hls=true
        finish(requests[1],r,200);compare(captures.length,0);compare(observed.length,0)
        r.station.is_hls=false
        dialog.search("Queen");finish(requests[2],{data:[r]},200)
        dialog.selectMatch(dialog.matches[0],true);finish(requests[3],r,200)
        compare(captures.length,1);compare(captures[0].slice(1).join("|"),"Queen|Queen|One Vision");compare(observed.length,0)
    }
}

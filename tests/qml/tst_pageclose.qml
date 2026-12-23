// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
// A settings page closed while the directory is still answering. The request
// timers die with the page but an XMLHttpRequest goes on, and its handler then
// ran where the page's functions were gone: leaving the Search page quickly
// logged "_clearXhrTimeout is not defined". A closing page gives up every
// request it has out, and an answer that comes anyway does nothing.
// tests/test_page_close.py does the same with a real XMLHttpRequest.
import QtQuick
import QtTest

TestCase {
    id: tc
    name: "PageClose"
    when: windowShown
    width: 800
    height: 600
    visible: true

    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: "[]"
            property real speedfactor: 1
            function writeConfig() {}
        }
    }
    function i18n(s) {
        var out = s
        for (var i = 1; i < arguments.length; i++) out = out.replace("%" + i, arguments[i])
        return out
    }
    function i18np(one, many, n) { return (n === 1 ? one : many).replace("%1", n) }

    // Every request a page sends, kept to look at after it is gone.
    property var sent: []
    function recorder() {
        return {
            HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4,
            readyState: 0, status: 0, responseText: "", responseURL: "", response: null,
            aborted: false, url: "", onreadystatechange: null,
            open: function(method, url) { this.url = String(url); this.readyState = 1 },
            setRequestHeader: function() {},
            getResponseHeader: function() { return "" },
            send: function() { tc.sent.push(this) },
            abort: function() {
                this.aborted = true
                this.readyState = 4
                if (this.onreadystatechange) this.onreadystatechange()
            }
        }
    }
    // The answer turning up after all.
    function answerLate(x) {
        x.readyState = 4
        x.status = 200
        x.responseText = "[{\"name\": \"de1.api.radio-browser.info\"}]"
        if (x.onreadystatechange) x.onreadystatechange()
    }

    function load(file, props) {
        var c = Qt.createComponent(Qt.resolvedUrl("../../package/contents/ui/config/" + file))
        compare(c.status, Component.Ready, c.errorString())
        var page = c.createObject(tc, props)
        verify(page !== null)
        return page
    }
    function close(page) {
        var gone = false
        page.Component.destruction.connect(function() { gone = true })
        page.destroy()
        tryVerify(function() { return gone })
        wait(0)
    }
    function closeAndAnswer(page, count) {
        compare(sent.length, count)
        var out = sent.slice()
        close(page)
        for (var i = 0; i < out.length; i++) verify(out[i].aborted, "still out: " + out[i].url)
        out.forEach(answerLate)
        wait(50)
        compare(sent.length, count, "an answer after the page was gone asked for more")
    }

    function init() {
        sent = []
        failOnWarning(/ReferenceError|TypeError|is not defined/)
    }

    function test_closing_the_search_page_gives_up_its_requests() {
        var page = load("configSearch.qml", { makeRequest: recorder, makeCheckRequest: recorder })
        page.getStations("name", "jazz")
        closeAndAnswer(page, 2)
    }

    function test_closing_the_stations_page_gives_up_its_requests() {
        plasmoid.configuration.servers = JSON.stringify([
            { name: "Alpha", hostname: "http://a.invalid/s", favicon: "", active: true }])
        var page = load("configGeneral.qml", { makeRequest: recorder })
        verify(page.hasOwnProperty("makeRequest"), "no stand-in for the directory")
        // Should a request slip past the stand-in, it goes nowhere.
        page._apiServers = ["nobody@127.0.0.1:9/#"]
        var hunt = Array.from(page.contentData).find(o => o && o.readPage !== undefined)
        verify(hunt, "the page has no logo hunt")
        hunt.headers = null
        hunt.makeRequest = recorder
        page.fetchMissingLogos()
        hunt.readPage("https://radio.invalid/", function() { fail("an answer came through") }, false)
        tryVerify(function() { return sent.length === 2 })
        closeAndAnswer(page, 2)
    }

    // What an answer says is handed over a turn after it came, and the page can
    // be gone by then: "Cannot read property 'headers' of null", from every
    // station the logo search was asking about.
    function test_an_answer_handed_over_after_the_page_closed_is_dropped_data() {
        return [
            { tag: "a picture", ask: function(hunt, onDone) {
                hunt.probe([{ url: "https://a.invalid/1.png", kind: "page" },
                            { url: "https://a.invalid/2.png", kind: "page" }], onDone, false)
            } },
            { tag: "a homepage", ask: function(hunt, onDone) { hunt.readPage("https://a.invalid/", onDone, false) } }
        ]
    }
    function test_an_answer_handed_over_after_the_page_closed_is_dropped(data) {
        var page = load("configGeneral.qml", { makeRequest: recorder })
        var hunt = Array.from(page.contentData).find(o => o && o.readPage !== undefined)
        verify(hunt, "the page has no logo hunt")
        hunt.headers = null
        hunt.makeRequest = recorder
        var told = 0
        data.ask(hunt, function() { told++ })
        data.ask(hunt, function() { told++ })
        tryVerify(function() { return sent.length === 2 })
        // The second answer lands while the page is giving the first one up.
        sent[0].abort = function() { answerLate(sent[1]) }
        close(page)
        wait(50)
        verify(sent[1].aborted)
        compare(sent.length, 2, "the search went on without its page")
        compare(told, 0, "a page that is gone was told")
    }
}

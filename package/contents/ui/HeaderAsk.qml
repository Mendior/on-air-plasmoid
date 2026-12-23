/*
 *  SPDX-FileCopyrightText: 2026 Egon Greenberg
 *
 *  SPDX-License-Identifier: LGPL-2.0-or-later
 */
import QtQuick

import "HeaderLogic.js" as HeaderLogic

// What an address answers, up to the end of its headers. XMLHttpRequest
// cannot be used on an answer without an end: abort() and destruction cut
// the reply off from the network thread before deleting it, so the thread is
// never told and reads until the server hangs up (Qt 6.12.1,
// QQmlXMLHttpRequest::destroyNetwork). Six such replies also fill every
// connection Qt opens to one server, and the next question to it is never
// sent. curl closes the connection when the headers end, and disconnecting
// its source kills it. What is read for its body goes through bounded(),
// which stops at a limit and lets go there.
CommandRunner {
    id: asker

    // The last curl run could not be trusted to ask: missing, broken or older
    // than 8.4. Recovery writes no address then.
    property bool unfit: false

    // Two widgets, and their settings pages, ask in one process.
    readonly property string _tag: Math.random().toString(36).slice(2, 10)
    property int _asked: 0
    property var _waiting: ({})

    Component.onCompleted: connectSource(HeaderLogic.fitCommand(_tag))

    onNewData: (cmd, data) => {
        if (cmd.indexOf(": HEADER_ASK") !== 0) return
        var exitCode = data["exit code"]
        var waiting = asker._waiting[cmd]
        var out = String(data["stdout"] || "")
        var said = waiting && waiting.limit
            ? HeaderLogic.bodyReply(exitCode, data["exit status"], out, data["stderr"], waiting.limit)
            : HeaderLogic.reply(exitCode, data["exit status"], out)
        asker.unfit = said.unfit
        delete asker._waiting[cmd]
        asker.disconnectSource(cmd)
        if (waiting) waiting.next(said)
    }

    // One question, its redirects included, within ms. onDone(said) is called
    // once, never before this returns; _drop(job) ends the question unheard.
    // read asks for the body too: { headers, limit, bytes }.
    function _ask(address, agent, ms, onDone, read) {
        var job = {cmd: "", over: false}
        var end = Date.now() + ms
        var hops = 0
        var done = function(said) {
            if (job.over) return
            job.over = true
            onDone(said)
        }
        var hop = function(url, jar) {
            var left = end - Date.now()
            var tag = asker._tag + "." + (++asker._asked)
            var cmd = left <= 0 ? "" : read
                ? HeaderLogic.bodyCommand(tag, url, read.headers, left, jar, read.limit, read.bytes)
                : HeaderLogic.command(tag, url, agent, left, jar)
            if (cmd === "") {
                Qt.callLater(function() { done(HeaderLogic.unasked(url, left)) })
                return
            }
            job.cmd = cmd
            asker._waiting[cmd] = {limit: read ? read.limit : 0, next: function(said) {
                var next = HeaderLogic.step(said, address, hops++)
                if (next.next !== "") hop(next.next, said.jar)
                else done(next.answer)
            }}
            asker.connectSource(cmd)
        }
        hop(address, "")
        return job
    }

    function _drop(job) {
        job.over = true
        delete asker._waiting[job.cmd]
        asker.disconnectSource(job.cmd)
    }

    // The members of an XMLHttpRequest the search checks and the recovery
    // use: both states they wait for, and abort(), which completes an open
    // question with status 0.
    function request() {
        var job = null, address = "", agent = "", type = ""
        var ask = {HEADERS_RECEIVED: 2, DONE: 4, readyState: 0, status: 0, responseURL: "",
                   timeout: 6000, onreadystatechange: null}
        var tell = function(state) {
            ask.readyState = state
            if (ask.onreadystatechange) ask.onreadystatechange()
        }
        var complete = function(said) {
            ask.status = said.status
            ask.responseURL = said.url
            type = said.type
            try { if (said.status !== 0) tell(ask.HEADERS_RECEIVED) }
            finally { tell(ask.DONE) }
        }
        ask.open = function(method, url) { address = String(url); ask.readyState = 1 }
        ask.setRequestHeader = function(name, value) { if (name === "User-Agent") agent = value }
        ask.getResponseHeader = function(name) { return String(name).toLowerCase() === "content-type" ? type : "" }
        ask.send = function() { job = asker._ask(address, agent, ask.timeout, complete) }
        ask.abort = function() {
            if (job === null || job.over) return
            asker._drop(job)
            complete(HeaderLogic.unanswered(0))
        }
        return ask
    }

    // A GET of at most limit bytes and ms, in the shape of the XMLHttpRequest
    // the playlist unwrap, the logo hunt and the Playing page's picture use.
    // curl and head hold both limits themselves and close the connection
    // there; abort() only stops listening. Over the limit it completes as an
    // aborted request does, unless keepHead asks for the part that fitted.
    // Where curl cannot ask or reach the server, the same request goes out as
    // a plain XMLHttpRequest, so nothing that was read before goes unread now.
    function bounded(limit, keepHead, ms) {
        var job = null, plain = null, address = "", headers = {}, told = {}
        var ask = {HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4, readyState: 0, status: 0, responseURL: "",
                   responseType: "", responseText: "", response: null, timeout: ms, onreadystatechange: null}
        var tell = function(state, status, url, text, bytes) {
            ask.readyState = state
            ask.status = status
            ask.responseURL = url
            ask.responseText = text
            ask.response = bytes
            if (ask.onreadystatechange) ask.onreadystatechange()
        }
        var readPlainly = function() {
            var raw = ask.responseType === "arraybuffer"
            plain = new XMLHttpRequest()
            plain.open("GET", address)
            for (var name in headers) plain.setRequestHeader(name, headers[name])
            plain.responseType = ask.responseType
            plain.onreadystatechange = function() {
                if (plain.readyState >= plain.HEADERS_RECEIVED)
                    tell(plain.readyState, plain.status, String(plain.responseURL || ""),
                         raw ? "" : plain.responseText, raw ? plain.response : null)
            }
            plain.send()
        }
        var complete = function(said) {
            if (said.status < 0 || said.unreached) { readPlainly(); return }
            if (said.status === 0 || said.failed || (said.cut && !keepHead)) {
                tell(ask.DONE, 0, "", "", null)
                return
            }
            var raw = ask.responseType === "arraybuffer"
            told = {"content-type": said.type, "content-length": said.length < 0 ? "" : String(said.length)}
            tell(ask.DONE, said.status, said.url, raw ? "" : said.body,
                 raw ? HeaderLogic.bytesOf(said.body).buffer : null)
        }
        ask.open = function(method, url) { address = String(url); ask.readyState = 1 }
        ask.setRequestHeader = function(name, value) { headers[name] = value }
        ask.getResponseHeader = function(name) {
            return plain ? plain.getResponseHeader(name) : told[String(name).toLowerCase()] || ""
        }
        ask.send = function() {
            job = asker._ask(address, "", ask.timeout, complete,
                             {headers: headers, limit: limit, bytes: ask.responseType === "arraybuffer"})
        }
        ask.abort = function() {
            if (plain) { plain.abort(); return }
            if (job === null || job.over) return
            asker._drop(job)
            tell(ask.DONE, 0, "", "", null)
        }
        return ask
    }

    // Whether address is something to read whole (HeaderLogic.worthReading),
    // and whether nobody answered there at all.
    function look(address, agent, ms, onDone) {
        asker._ask(address, agent, ms, function(said) {
            onDone(HeaderLogic.worthReading(said), said.status === 0)
        })
    }
}

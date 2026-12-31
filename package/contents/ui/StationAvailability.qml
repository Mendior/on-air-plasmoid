// SPDX-FileCopyrightText: 2026 Egon Greenberg
// SPDX-License-Identifier: LGPL-2.0-or-later
import QtQuick
import "HostGuard.js" as HostGuard
import "SearchLogic.js" as SearchLogic
import "TableLogic.js" as TableLogic

// Check only public directory results. Neither view passes its saved stations.
QtObject {
    id: checker
    required property var model
    required property var timerOwner
    required property var makeRequest
    required property string addressRole
    required property string fallbackRole
    property bool active: true
    property int first: 0
    property int limit: 300
    property var verdicts: ({})
    property var pending: ({})
    readonly property int ttl: 15 * 60 * 1000
    property bool closing: false
    signal emptied()
    onActiveChanged: if (active) Qt.callLater(reopen)

    function reopen() {
        if (!active || closing || !model) return
        const now = Date.now()
        // Rows outside the viewport can still carry a mark from the last visit.
        // Forget expired marks here. check() only contacts the visible range.
        for (let i = 0; i < model.count; ++i) {
            const row = model.get(i)
            if (row.alive !== 1) continue
            const hit = verdicts[row[addressRole]]
            if (!hit || hit.v !== 1 || now - hit.t >= ttl) model.setProperty(i, "alive", -1)
        }
        check()
    }

    // Apply by address: the listener can start another search during a GET.
    function check() {
        if (!active || closing || !model) return
        const rows = []
        const from = Math.max(0, first), end = Math.min(model.count, from + limit)
        for (let i = from; i < end; ++i) {
            const row = model.get(i)
            rows.push({url: row[addressRole], alive: row.alive === 1 ? 1 : -1})
        }
        const pass = SearchLogic.probePass(rows, {verdicts: verdicts, inFlight: pending,
            active: Object.keys(pending).length, now: Date.now(), ttl: ttl, slots: 6})
        if (pass.known.length) {
            const known = Object.create(null)
            for (const item of pass.known) known[item.url] = item.v
            // The next pass is asked for only when this one changed a row.
            // A row that keeps its mark comes back as known every time, and
            // asked for regardless, the passes followed one another for as
            // long as the list was shown.
            let changed = false
            for (let i = end - 1; i >= from; --i) {
                const row = model.get(i), url = row[addressRole]
                // A row marked 0 is one the listener's own preview gave up
                // on. Headers that answer do not make it play, so that mark
                // stands; a mount the check finds missing still goes.
                if (known[url] === 1 && row.alive !== 0 && row.alive !== 1) {
                    model.setProperty(i, "alive", 1)
                    changed = true
                }
                if (known[url] !== 0) continue
                changed = true
                const fallback = row[fallbackRole]
                if (fallback && fallback !== url && /^https?:\/\//i.test(fallback) && SearchLogic.isProbeSafeHost(fallback)) {
                    model.setProperty(i, addressRole, fallback)
                    // The mark was about the address that is gone.
                    model.setProperty(i, "alive", -1)
                } else {
                    model.remove(i)
                }
            }
            if (model.count === 0) emptied()
            if (changed) Qt.callLater(check)
        }
        for (const url of pass.knock) probe(url)
    }

    // The verdicts still young enough, in a new table: an aged one is left
    // out, not deleted. A finished question leaves `pending` the same way
    // (TableLogic.js says why).
    function freshVerdicts(now) {
        const kept = {}
        for (const url in verdicts)
            if (now - verdicts[url].t < ttl) kept[url] = verdicts[url]
        return kept
    }

    // The status is read at the headers, and the views' question ends there
    // (HeaderAsk): XMLHttpRequest's abort() ends only our side of a stream,
    // which goes on downloading. The abort is deferred because from inside
    // the handler it takes the shell down.
    function probe(url) {
        const xhr = makeRequest()
        pending[url] = xhr
        let guard = null, header = null
        xhr.onreadystatechange = function() {
            if (closing || !pending[url]) return
            if (xhr.readyState === xhr.HEADERS_RECEIVED) {
                header = SearchLogic.probeVerdict(xhr.status, xhr.getResponseHeader("Content-Type"))
                Qt.callLater(function() { try { xhr.abort() } catch (e) {} })
            } else if (xhr.readyState === xhr.DONE) {
                timerOwner._clearXhrTimeout(guard)
                pending = TableLogic.without(pending, url)
                var now = Date.now()
                verdicts = freshVerdicts(now)
                // Qt fills responseURL after HEADERS_RECEIVED. A redirect
                // into the listener's own network may not supply a verdict.
                var verdict = HostGuard.answerFromPublicHost(xhr)
                    ? (header === null ? SearchLogic.probeVerdict(xhr.status, xhr.status ? xhr.getResponseHeader("Content-Type") : "") : header) : -1
                verdicts[url] = {v: verdict, t: now}
                Qt.callLater(check)
            }
        }
        xhr.open("GET", url)
        xhr.setRequestHeader("User-Agent", "OnAir/2026.48")
        guard = timerOwner._armXhrTimeout(xhr, 6000)
        xhr.send()
    }

    Component.onDestruction: {
        closing = true
        for (const url in pending) {
            try { pending[url].abort() } catch (e) {}
        }
    }
}
